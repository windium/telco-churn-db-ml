# Study guide: how to explain this project in class

The teacher reviews projects in class. Read this once or twice; it covers what you will most likely be asked.

## 1. The project in 30 seconds

> "I built a churn prediction system where PostgreSQL is both the input and the output of the machine learning model. I imported the Kaggle Telco dataset once, normalized it to 3NF, and the Python model reads its features with one SQL view. It trains Logistic Regression, Random Forest and kNN, and writes the metrics and every customer's prediction back to the database with stored procedures. A trigger sets the risk level automatically, a procedure creates retention offers, and a Flask dashboard shows everything by querying the database again. Everything runs in Docker."

## 2. Likely questions and short answers

**Which database and why?**
PostgreSQL 16. We used it in all the SQL labs. It is ACID, supports procedures and triggers (PL/pgSQL), and has JSONB, so I could compare relational vs document storage in the same database.

**Where is the data stored? Show me the tables.**
`docker exec -it telco_db psql -U telco -d telco`, then `\dt`. Core tables: `customers`, `accounts`, `customer_services`, `services`, plus 3 lookup tables. ML tables: `model_runs`, `churn_predictions`, `retention_actions`.

**How did you normalize?** (Labs 8 and 9). Be careful, the teacher wrote these definitions:
- The original flat file is **already in 1NF** (one value per cell, key customerID) and **already in 2NF** (single-attribute key, so no partial dependency is possible). Say this honestly.
- But it is a bad design. 8 service columns store the same fact side by side: a new service needs ALTER TABLE, and "No internet service" repeats what InternetService already says. So I made `services` + `customer_services` (an M:N relationship from the ER diagram). Its key is (customer_id, service_id) with no other columns, so it's in 3NF.
- I wanted to store facts about contracts (length_months) and payment methods (is_automatic). Putting them in the customer row would create **transitive dependencies** (customer_id → contract → length_months), which breaks 3NF. So they are lookup tables with foreign keys.
- Result: all 7 core tables are in 3NF: every attribute depends on the key, the whole key, and nothing but the key.

**Explain the ER diagram.** (Lab 4, Chen notation)
- ACCOUNT is a *weak entity*: it can't exist without CUSTOMER. That's the identifying relationship HAS (double diamond, 1:1, total participation on both sides).
- ACCOUNT N:1 CONTRACT_TYPE / PAYMENT_METHOD / INTERNET_TYPE.
- CUSTOMER M:N SERVICE (SUBSCRIBES) becomes the table `customer_services`.
- CUSTOMER M:N MODEL_RUN (PREDICTS) becomes `churn_predictions`. `risk_level` is a *derived* attribute (dashed ellipse), because a trigger computes it from the probability.

**How does the model get the data? (no CSV!)**
`SELECT ... FROM v_customer_features`. The view reads 7 tables (6 JOINs) and uses `GROUP BY` with `COUNT` and `BOOL_OR` to rebuild one row per customer. The CSV is only used once, by `COPY` in `05_load_data.sql`.

**How are results written back?**
- `CALL sp_register_model_run(...)` inserts the metrics and returns the new run_id (INOUT parameter).
- `CALL sp_save_prediction(run, customer, probability, in_test)` runs once per customer.
- `CALL sp_create_retention_campaign(run, 'HIGH', NULL)` loops (`FOR r IN SELECT ... LOOP`) over active high-risk customers and uses `IF / ELSIF` to choose an offer.

**What do the triggers do?**
1. `trg_pred_set_risk` (BEFORE INSERT/UPDATE on churn_predictions) sets `NEW.risk_level := fn_risk_level(NEW.churn_probability)`: HIGH ≥ 0.70, MEDIUM ≥ 0.40, else LOW.
2. `trg_model_run_activate` (AFTER INSERT on model_runs) marks only the newest run as active.
3. `trg_accounts_protect_churn` (BEFORE UPDATE) raises an error if someone changes churned TRUE → FALSE.

Demo it: `UPDATE accounts SET churned=false WHERE customer_id='3668-QPYBK';` returns an error.

**Procedure vs function?**
A procedure is started with `CALL` and does a job (it can return INOUT values). A function returns a value and is used inside a query, e.g. `SELECT fn_risk_level(0.83);` returns 'HIGH'.

**Preprocessing?**
- 11 NULL `total_charges` (new customers, tenure 0) were set to 0.
- One-hot encoding for categories.
- StandardScaler (z-score normalization) for numeric columns.
- Stratified 80/20 split.
- `class_weight='balanced'` because only 26.5% churn.

**Why is Random Forest the best when kNN has higher accuracy?**
The data is imbalanced: a model that always says "stays" already gets 73.5% accuracy. kNN misses half of the leaving customers (recall 52%). Random Forest catches 77% (recall), and it has the best F1 (0.629) and ROC-AUC (0.846).

**Explain the confusion matrix (Random Forest).**
TN=783, FP=252, FN=87, TP=287.
- Precision = 287/(287+252) = 53%.
- Recall = 287/(287+87) = 77%.

**What were the most important features?**
Contract length / month-to-month contract, tenure, total charges, monthly charges, fiber optic internet, and electronic check payment. SQL confirms it: churn is 42.7% for month-to-month vs 2.8% for two-year contracts (`SELECT * FROM v_churn_by_contract;`).

**How did the data structure affect performance?**
Same data, three storage designs:
- 3NF + JOIN view: 59.5 ms on the server.
- Flat materialized view: 0.8 ms.
- JSONB documents: fast on the server but 183 ms end-to-end, because every JSON document must be parsed.

The index made the top-50 query about 34× faster. Accuracy is the same for all designs because the data is the same; only the speed changes.

**Single machine or distributed?**
Single machine: one Proxmox LXC container running 3 Docker containers (db, ml, web). Not distributed. To scale: read replicas, partitioning `churn_predictions` by run_id, a materialized feature view, and more stateless web/ml containers.

**Weaknesses?**
- Static snapshot (no time data).
- Precision only 53%.
- Thresholds not tuned.
- Hyper-parameters chosen by hand.
- Dashboard has no login.

## 3. Live demo order (5 minutes)

1. `docker compose ps`: three containers.
2. Dashboard: metrics, risk levels, confusion matrix, model runs, top customers + actions, benchmark.
3. Click a customer ID: all predictions for that customer from the DB.
4. Choose MEDIUM and click **CALL procedure**: the action count changes (a procedure called from the app).
5. psql:
   ```sql
   SELECT * FROM v_churn_by_contract;
   SELECT run_id, algorithm, f1_score, is_active FROM model_runs;
   SELECT fn_risk_level(0.83);
   UPDATE accounts SET churned=false WHERE customer_id='3668-QPYBK';   -- trigger error
   ```
6. `docker compose run --rm ml`: retrain live. Run ids 4–6 appear and the newest best run becomes active.

## 4. If the server was restarted

On the Proxmox host shell (web UI → node → Shell):
```bash
pct start 132                      # the project container does not start on boot by itself
pct enter 132
cd /opt/telco-churn-db-ml
docker compose up -d               # db and web come back; data is kept in the pgdata volume
docker compose ps
```
Then open the SSH tunnel again: `ssh -L 8080:10.10.0.132:8080 root@<proxmox-host>` and go to http://localhost:8080.

## 5. Files to know

| If asked about… | Open |
|---|---|
| tables / keys / indexes | `db/init/01_schema.sql` |
| procedures / functions | `db/init/02_functions_procedures.sql` |
| triggers | `db/init/03_triggers.sql` |
| views (model input) | `db/init/04_views.sql` |
| import | `db/init/05_load_data.sql` |
| ML code | `app/ml/train.py` |
| experiment | `app/ml/benchmark.py` |
| dashboard | `app/web/app.py` |
| containers | `docker-compose.yml` |
