# Demo video script (about 4 minutes)

Record the screen (macOS: Cmd+Shift+5, then "Record Entire Screen"). Upload to YouTube as **Unlisted**, and put the link in `docs/report/links.json`.

Before recording, open two windows:
- A terminal with the SSH tunnel: `ssh -L 8080:10.10.0.132:8080 root@<proxmox-host>` (use the SSH key or password you normally use for the Proxmox host)
- A second terminal on the server: `ssh root@<proxmox-host>`, then `pct enter 132`, then `cd /opt/telco-churn-db-ml`

| Time | Show | Say |
|---|---|---|
| 0:00 | README / architecture diagram | "This project predicts customer churn. PostgreSQL is both the input and the output of the ML model. Everything runs in Docker on a Proxmox container." |
| 0:20 | `docker compose ps` | "Three containers: PostgreSQL 16, the Python ML job, and a Flask dashboard." |
| 0:35 | `db/init/01_schema.sql` + ER diagram | "The Kaggle CSV was normalized to 3NF: the service columns became a separate table, and contract/payment/internet became lookup tables." |
| 1:00 | `docker exec -it telco_db psql -U telco -d telco` → `\dt` and `SELECT * FROM v_churn_by_contract;` | "These are the tables. Month-to-month customers churn 42.7%, two-year only 2.8%." |
| 1:20 | `docker compose run --rm ml` (let it run) | "The model reads from the view v_customer_features with SQL, not from a CSV. It trains three algorithms and writes metrics and 7,043 predictions back with CALL sp_save_prediction." |
| 2:00 | psql: `SELECT run_id, algorithm, f1_score, is_active FROM model_runs;` | "Each run is stored. A trigger keeps only the newest best run active." |
| 2:15 | psql: `SELECT risk_level, COUNT(*) FROM v_latest_predictions GROUP BY 1;` | "A trigger set the risk level of every prediction automatically." |
| 2:30 | psql: `UPDATE accounts SET churned=false WHERE customer_id='3668-QPYBK';` | "This trigger protects the labels: a churned customer can't be changed back." |
| 2:45 | Browser http://localhost:8080 | "The dashboard reads the results back from PostgreSQL: metrics, confusion matrix, risk levels and the customers at risk with their retention offer." |
| 3:15 | Choose MEDIUM → click **CALL procedure** | "This button calls the stored procedure sp_create_retention_campaign from the application." |
| 3:30 | Click a customer ID | "For each customer we can see every prediction from every model run." |
| 3:45 | Benchmark table at the bottom | "Finally, the experiment: the normalized view needs about 60 ms, a flat materialized view under 1 ms, and JSON documents are slowest end-to-end. The index made the top-50 query 34 times faster." |
| 4:00 | — | "Thank you." |
