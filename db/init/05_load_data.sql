-- =====================================================================
-- File 05: Initial data import (runs once, when the volume is empty)
-- The CSV is used ONLY here, to import the dataset into the database.
-- Everything after this point (ML training, dashboard) reads from SQL.
-- =====================================================================

COPY staging_telco_raw
FROM '/data/Telco-Customer-Churn.csv'
WITH (FORMAT csv, HEADER true);

CALL sp_load_from_staging();

REFRESH MATERIALIZED VIEW mv_customer_features_flat;

ANALYZE;
