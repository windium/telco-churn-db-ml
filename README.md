# Telco Customer Churn: PostgreSQL + Machine Learning

CMP307 Database Management Systems: project "Database and Machine Learning Integration".

Article on Medium: [Your Database Should Be Your Model's Input and Output](https://medium.com/@230408041/your-database-should-be-your-models-input-and-output-81584568c276) · Demo video: [YouTube](https://youtu.be/yv-FrO0uSW8) · Report: [PDF](docs/report/230408041_Selim_Yazicioglu.pdf)

The project predicts which telecom customers will leave (churn), using a **two-way data flow** between PostgreSQL and a machine learning model:

```
CSV --(COPY, once)--> staging --CALL sp_load_from_staging()--> 3NF tables
                                                               |
                                    SELECT * FROM v_customer_features  (JOIN + GROUP BY)
                                                               v
                              Python: clean -> encode/scale -> train/test (LR, RF, kNN)
                                                               |
           CALL sp_register_model_run(...) / CALL sp_save_prediction(...)   <- write-back
                                                               v
     model_runs, churn_predictions  (trigger sets LOW/MEDIUM/HIGH risk automatically)
                                                               |
                 CALL sp_create_retention_campaign(run, 'HIGH') -> retention_actions
                                                               v
                       Flask dashboard reads the views and shows everything again
```

After the first import, no CSV file is used. The model reads directly from the database and writes its results back to it.

![Architecture](docs/img/architecture.png)

## Results (test set: 1,409 customers)

| Model | Accuracy | Precision | Recall | F1 | ROC-AUC |
|---|---|---|---|---|---|
| Logistic Regression | 74.0% | 50.7% | 78.6% | 61.6% | 0.843 |
| **Random Forest** (active) | 75.9% | 53.2% | 76.7% | **62.9%** | **0.846** |
| k-Nearest Neighbors | 77.6% | 58.9% | 52.4% | 55.5% | 0.810 |

- 21,129 predictions written back (3 runs × 7,043 customers), and 476 retention actions created.
- Data-structure experiment: feature fetch takes 59.5 ms from 3NF tables with JOIN/GROUP BY, 0.8 ms from a flat materialized view, and 183 ms end-to-end with JSONB documents. A composite index makes the top-50 query 34× faster.

## Quick start

Requirements: Docker with Docker Compose (Docker Desktop on Windows/macOS works too).

```bash
git clone https://github.com/windium/telco-churn-db-ml.git
cd telco-churn-db-ml
cp .env.example .env            # optional
docker compose up -d --build    # creates DB, imports data, trains models, starts dashboard
docker compose logs -f ml       # training + benchmark output
```

Open **http://localhost:8080**.

If Docker runs on another machine, open `http://<that-machine>:8080` instead.

Useful commands:

```bash
docker exec -it telco_db psql -U telco -d telco      # SQL shell
docker compose run --rm ml                           # train again (adds new model runs)
docker compose --profile tools up -d pgadmin         # pgAdmin on :5050 (admin@example.com / admin)
docker compose down -v                               # delete everything (next "up" rebuilds from zero)
```

Example queries:

```sql
SELECT * FROM v_churn_by_contract;
SELECT run_id, algorithm, f1_score, is_active FROM model_runs;
SELECT risk_level, COUNT(*) FROM v_latest_predictions GROUP BY risk_level;
SELECT * FROM v_latest_predictions WHERE risk_level = 'HIGH' AND NOT actually_churned
ORDER BY churn_probability DESC LIMIT 10;
CALL sp_create_retention_campaign(3, 'MEDIUM', NULL);
```

## Project structure

```
docker-compose.yml            db (PostgreSQL 16.4), ml (Python job), web (Flask), pgadmin (optional)
data/Telco-Customer-Churn.csv dataset (IBM sample data, same as Kaggle "Telco Customer Churn")
db/init/01_schema.sql         tables, keys, constraints, indexes (3NF)
db/init/02_functions_procedures.sql   fn_risk_level, sp_load_from_staging, sp_register_model_run,
                                      sp_save_prediction, sp_create_retention_campaign
db/init/03_triggers.sql       trg_pred_set_risk, trg_model_run_activate, trg_accounts_protect_churn
db/init/04_views.sql          v_customer_features (model input), dashboard views, materialized view
db/init/05_load_data.sql      COPY + CALL sp_load_from_staging()
app/ml/train.py               read -> preprocess -> train/test -> write back -> campaign
app/ml/benchmark.py           3NF vs flat vs JSONB, index on/off (EXPLAIN ANALYZE)
app/web/app.py                dashboard + /customer + /api/predictions
docs/report/                  project report (HTML source + PDF)
docs/diagrams/                ER diagram (Chen notation) + architecture diagram (SVG, generator script)
docs/medium_article.md        Medium version of the report
```

## Database design

![ER diagram](docs/img/er_diagram.png)

The flat 21-column file (key `customerID`) is already in 1NF and 2NF. It was redesigned so that the database can grow without redundancy, and every table stays in 3NF:

- The 8 yes/no service columns (the same fact spread over columns) became rows in `customer_services` (M:N with `services`).
- Contract, payment method and internet type moved to lookup tables. Their own facts (`length_months`, `is_automatic`) live there instead of creating transitive dependencies in the customer row.
- Demographics (`customers`) and contract/billing (`accounts`) are split 1:1.

## Dataset

Telco Customer Churn, IBM sample dataset ([GitHub](https://github.com/IBM/telco-customer-churn-on-icp4d), also on [Kaggle](https://www.kaggle.com/datasets/blastchar/telco-customer-churn)): 7,043 customers, 26.5% churned.
