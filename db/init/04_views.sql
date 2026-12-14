-- =====================================================================
-- File 04: Views
-- =====================================================================

-- ---------------------------------------------------------------------
-- v_customer_features : THE query the ML model reads from.
-- Re-assembles one flat row per customer from the normalized tables
-- with JOINs (lookups) and GROUP BY + aggregates (services).
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW v_customer_features AS
SELECT
    c.customer_id,
    c.gender,
    c.senior_citizen,
    c.has_partner,
    c.has_dependents,
    a.tenure_months,
    ct.name                                   AS contract_type,
    ct.length_months                          AS contract_months,
    pm.name                                   AS payment_method,
    pm.is_automatic                           AS auto_payment,
    it.name                                   AS internet_type,
    a.paperless_billing,
    a.monthly_charges,
    a.total_charges,
    COUNT(cs.service_id)                                        AS num_services,
    COALESCE(BOOL_OR(s.code = 'PHONE'), FALSE)                  AS has_phone,
    COALESCE(BOOL_OR(s.code = 'MULTIPLE_LINES'), FALSE)         AS has_multiple_lines,
    COALESCE(BOOL_OR(s.code = 'ONLINE_SECURITY'), FALSE)        AS has_online_security,
    COALESCE(BOOL_OR(s.code = 'ONLINE_BACKUP'), FALSE)          AS has_online_backup,
    COALESCE(BOOL_OR(s.code = 'DEVICE_PROTECTION'), FALSE)      AS has_device_protection,
    COALESCE(BOOL_OR(s.code = 'TECH_SUPPORT'), FALSE)           AS has_tech_support,
    COALESCE(BOOL_OR(s.code = 'STREAMING_TV'), FALSE)           AS has_streaming_tv,
    COALESCE(BOOL_OR(s.code = 'STREAMING_MOVIES'), FALSE)       AS has_streaming_movies,
    a.churned
FROM customers c
JOIN accounts a                 ON a.customer_id       = c.customer_id
JOIN contract_types ct          ON ct.contract_type_id = a.contract_type_id
JOIN payment_methods pm         ON pm.payment_method_id = a.payment_method_id
JOIN internet_service_types it  ON it.internet_type_id = a.internet_type_id
LEFT JOIN customer_services cs  ON cs.customer_id      = c.customer_id
LEFT JOIN services s            ON s.service_id        = cs.service_id
GROUP BY c.customer_id, a.customer_id, ct.contract_type_id, pm.payment_method_id, it.internet_type_id;

-- ---------------------------------------------------------------------
-- mv_customer_features_flat : the SAME data stored denormalized
-- (one wide pre-computed table, like a document store would keep it).
-- Used only in the data-structure experiment (benchmark.py).
-- ---------------------------------------------------------------------
CREATE MATERIALIZED VIEW mv_customer_features_flat AS
SELECT * FROM v_customer_features
WITH NO DATA;

-- ---------------------------------------------------------------------
-- v_latest_predictions : predictions of the ACTIVE model run joined with
-- customer data -> used by the dashboard ("re-display model output").
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW v_latest_predictions AS
SELECT p.customer_id,
       p.churn_probability,
       p.predicted_churn,
       p.risk_level,
       p.in_test_set,
       a.churned                AS actually_churned,
       ct.name                  AS contract_type,
       it.name                  AS internet_type,
       pm.name                  AS payment_method,
       a.tenure_months,
       a.monthly_charges,
       ra.action                AS retention_action,
       m.run_id,
       m.algorithm
FROM churn_predictions p
JOIN model_runs m               ON m.run_id = p.run_id AND m.is_active
JOIN accounts a                 ON a.customer_id = p.customer_id
JOIN contract_types ct          ON ct.contract_type_id = a.contract_type_id
JOIN internet_service_types it  ON it.internet_type_id = a.internet_type_id
JOIN payment_methods pm         ON pm.payment_method_id = a.payment_method_id
LEFT JOIN retention_actions ra  ON ra.run_id = p.run_id AND ra.customer_id = p.customer_id;

-- ---------------------------------------------------------------------
-- v_risk_summary : how many customers in each risk level, per contract
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW v_risk_summary AS
SELECT contract_type,
       risk_level,
       COUNT(*)                                       AS customers,
       ROUND(AVG(churn_probability), 3)               AS avg_probability,
       SUM(CASE WHEN actually_churned THEN 1 ELSE 0 END) AS actually_churned
FROM v_latest_predictions
GROUP BY contract_type, risk_level;

-- ---------------------------------------------------------------------
-- v_churn_by_contract : descriptive statistics straight from the data
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW v_churn_by_contract AS
SELECT ct.name                                             AS contract_type,
       COUNT(*)                                            AS customers,
       SUM(CASE WHEN a.churned THEN 1 ELSE 0 END)          AS churned,
       ROUND(100.0 * AVG(CASE WHEN a.churned THEN 1 ELSE 0 END), 1) AS churn_rate_pct,
       ROUND(AVG(a.monthly_charges), 2)                    AS avg_monthly_charges
FROM accounts a
JOIN contract_types ct ON ct.contract_type_id = a.contract_type_id
GROUP BY ct.name, ct.length_months
ORDER BY ct.length_months;
