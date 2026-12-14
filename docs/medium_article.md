# Your Database Should Be Your Model's Input and Output: Predicting Customer Churn with PostgreSQL and Machine Learning

*A CMP307 Database Management Systems project at Biruni University. Code: [GitHub](https://github.com/windium/telco-churn-db-ml) · Demo: [video](DEMO_VIDEO_URL)*

<!-- Medium tips: paste this text into a new story. Upload the images from docs/img/ where the
     [IMAGE: ...] markers are. Turn code blocks into Medium code blocks (``` on a new line). -->

Most machine learning tutorials start with `pd.read_csv("data.csv")` and end with `print(accuracy)`. The data leaves the database, and the result never comes back. In a real company that is a problem: the predictions can't be queried, can't be joined with customer data, and can't trigger any action.

In this project I built the opposite: a **two-way data flow** where PostgreSQL feeds the model, and the model writes its results back into PostgreSQL. There, stored procedures, triggers and a dashboard turn them into decisions. The use case is **customer churn**: predicting which telecom customers are about to cancel their contract.

[IMAGE: architecture.png, "System architecture: one Proxmox container, three Docker containers"]

## The problem

Keeping a customer is much cheaper than winning a new one. If a telecom company knows who is likely to leave, it can call those customers with a targeted offer first. This is a binary classification problem: given a customer's contract, services and billing, will they churn?

I used the public **Telco Customer Churn** dataset (IBM sample data, also on Kaggle): 7,043 customers, 21 columns, 26.5% of them churned.

## Why PostgreSQL?

- We used it in all the course labs, so the SQL, PL/pgSQL procedures and triggers look exactly like what we practiced.
- ACID transactions and constraints keep the training data correct.
- Business rules (what is "high risk", which offer a customer gets) can live inside the database, next to the data.
- It also has **JSONB**, so I could compare a relational design with a document design (like MongoDB) in the same engine.

## Step 1: From a flat CSV to a 3NF design

The Kaggle file is one wide table with the key `customerID`. Strictly speaking it is already in 1NF (one value per cell) and 2NF (single-column key). But it is a poor design for a database:

- **8 yes/no service columns** (phone, multiple lines, online security, backup, device protection, tech support, streaming TV, streaming movies) store the same kind of fact side by side. A new service needs `ALTER TABLE`, and values like "No internet service" repeat what another column already says. → They became rows in `customer_services` (one row per service a customer actually has: 23,685 rows), an M:N relationship with `services`.
- **Contract, payment method and internet type** are text repeated on every row, and I wanted facts *about* them (contract length, is the payment automatic?). Putting those in the customer row would create transitive dependencies and break 3NF. → Lookup tables, referenced by foreign keys.
- **Demographics and billing** are split into `customers` and `accounts` (1:1).

Every table of the final schema is in 3NF.

[IMAGE: er_diagram.png, "ER diagram in Chen notation"]

The CSV is used **only once**. A `COPY` loads it into a staging table, and a stored procedure moves it into the normalized tables in a single transaction. The procedure even checks its own row counts:

```sql
COPY staging_telco_raw FROM '/data/Telco-Customer-Churn.csv' WITH (FORMAT csv, HEADER true);
CALL sp_load_from_staging();   -- NOTICE: Loaded 7043 customers and 23685 customer-service rows
```

## Step 2: The model reads with SQL, not from a file

The model's input is a view that rebuilds one row per customer with JOINs and aggregates:

```sql
CREATE VIEW v_customer_features AS
SELECT c.customer_id, c.gender, c.senior_citizen, a.tenure_months,
       ct.name AS contract_type, pm.name AS payment_method, it.name AS internet_type,
       a.monthly_charges, a.total_charges,
       COUNT(cs.service_id) AS num_services,
       COALESCE(BOOL_OR(s.code = 'TECH_SUPPORT'), FALSE) AS has_tech_support,
       -- ... one BOOL_OR per service ...
       a.churned
FROM customers c
JOIN accounts a                ON a.customer_id = c.customer_id
JOIN contract_types ct         ON ct.contract_type_id = a.contract_type_id
JOIN payment_methods pm        ON pm.payment_method_id = a.payment_method_id
JOIN internet_service_types it ON it.internet_type_id = a.internet_type_id
LEFT JOIN customer_services cs ON cs.customer_id = c.customer_id
LEFT JOIN services s           ON s.service_id = cs.service_id
GROUP BY c.customer_id, a.customer_id, ct.contract_type_id, pm.payment_method_id, it.internet_type_id;
```

Python (psycopg 3) runs `SELECT ... FROM v_customer_features` and gets a DataFrame in about 130 ms.

## Step 3: Preprocessing, training and testing

- 11 new customers have a NULL `total_charges` (they haven't been billed yet). They are set to 0.
- Categorical columns are one-hot encoded, and numeric columns are standardized (z-score).
- Stratified 80/20 split; `class_weight="balanced"` because churners are the minority.
- Three algorithms: Logistic Regression, Random Forest and k-Nearest Neighbors.

| Model | Accuracy | Precision | Recall | F1 | ROC-AUC |
|---|---|---|---|---|---|
| Logistic Regression | 74.0% | 50.7% | 78.6% | 61.6% | 0.843 |
| **Random Forest** | 75.9% | 53.2% | 76.7% | **62.9%** | **0.846** |
| k-Nearest Neighbors | 77.6% | 58.9% | 52.4% | 55.5% | 0.810 |

Notice that **kNN has the best accuracy but is the worst model for this job**. It misses almost half of the customers who leave. Because only 26.5% churn, a model that always says "stays" already scores 73.5% accuracy. So I chose the model by F1-score: Random Forest catches 77% of churners.

The most important features were contract length, tenure and charges. SQL tells the same story: churn is 42.7% on month-to-month contracts and only 2.8% on two-year contracts.

## Step 4: Writing the results back

This is the part most tutorials skip. Every result goes back into PostgreSQL through stored procedures:

```python
cur.execute("CALL sp_register_model_run(..., NULL)", params)   # returns the new run_id (INOUT)
run_id = cur.fetchone()[0]
cur.executemany("CALL sp_save_prediction(%s, %s, %s, %s)", rows)  # 7,043 predictions
cur.execute("CALL sp_create_retention_campaign(%s, 'HIGH', NULL)", (run_id,))
```

The database then does the rest with **triggers**:

```sql
CREATE TRIGGER trg_pred_set_risk
BEFORE INSERT OR UPDATE OF churn_probability ON churn_predictions
FOR EACH ROW EXECUTE FUNCTION trg_fn_set_risk_level();   -- HIGH >= 0.70, MEDIUM >= 0.40
```

A second trigger keeps only the newest model run "active". A third one refuses to change a churned customer back to "not churned", which protects the ground truth.

The retention procedure loops over high-risk customers who are still active and picks an offer with `IF / ELSIF`. Examples: "1-year contract discount + 3 months free Tech Support" or "auto-payment bonus". It created 476 actions.

Does the stored risk level mean anything? Looking only at the test-set customers the model never saw: **61.8% of the HIGH-risk group really churned, against only 7.1% of the LOW group.**

## Step 5: Showing the results again

A small Flask dashboard reads everything back from the database views: metrics, confusion matrix, risk levels, the top customers at risk with their suggested action, and the benchmark. A button on the page calls the campaign procedure directly from the application.

[IMAGE: dashboard_top.png, "The dashboard only shows what is stored in PostgreSQL"]

## Does the data structure matter? An experiment

I stored the same 7,043 customers in three ways and read each one 20 times:

| Design | Server time | Query + transfer + DataFrame |
|---|---|---|
| 3NF tables + JOIN/GROUP BY view | 59.5 ms | 81.6 ms |
| Flat table (materialized view) | 0.8 ms | 39.9 ms |
| One JSONB document per customer | 1.0 ms | 183.0 ms |

- The **normalized** design pays for its joins at query time. Still, 60 ms is nothing next to about 1 s of Random Forest training, and in exchange every fact is stored exactly once.
- The **document** design is fast in the database but the slowest overall, because every JSON document has to be parsed in Python. Repeating the field names in every document also makes it the largest.
- The **materialized view** is the sweet spot: write and validate in 3NF, then refresh a pre-joined copy before training.
- A composite index `(run_id, risk_level, churn_probability DESC)` made the dashboard's "top 50 high-risk" query **34× faster** (1.48 ms → 0.044 ms).
- **Model accuracy was identical** in all three designs, because the data was identical. The storage design changes speed and safety, not what the model learns.

## How to run it

```bash
git clone https://github.com/windium/telco-churn-db-ml
cd telco-churn-db-ml
docker compose up -d --build     # DB + import + training + dashboard
# open http://localhost:8080
```

I deployed it in a Debian 12 LXC container on Proxmox VE with Docker. It works the same on any machine with Docker Desktop.

## What I would improve

- Tune the decision threshold with real costs (price of an offer vs. value of a saved customer).
- Use cross-validated hyper-parameter search.
- Collect data over time, so the model can learn *when* customers leave.
- Retrain on a schedule.
- Add a login to the dashboard, and give the ML job a database role that can only `EXECUTE` the procedures.

## Conclusion

A database is not just a place to dump a CSV from. With a clean 3NF schema, a single SQL view as the model's input, and stored procedures and triggers for the output, PostgreSQL becomes the single source of truth for the whole machine learning loop. Every prediction is stored, traceable to the model that made it, and immediately usable for decisions.

### References

1. E. F. Codd, "A relational model of data for large shared data banks," *Communications of the ACM*, 13(6), 1970.
2. P. P. Chen, "The entity-relationship model—toward a unified view of data," *ACM TODS*, 1(1), 1976.
3. PostgreSQL 16 Documentation: https://www.postgresql.org/docs/16/
4. F. Pedregosa et al., "Scikit-learn: Machine learning in Python," *JMLR* 12, 2011.
5. L. Breiman, "Random forests," *Machine Learning* 45(1), 2001.
6. IBM Telco Customer Churn dataset: https://www.kaggle.com/datasets/blastchar/telco-customer-churn
7. W. Verbeke et al., "New insights into churn prediction in the telecommunication sector," *European Journal of Operational Research* 218(1), 2012.
