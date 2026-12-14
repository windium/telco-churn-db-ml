-- =====================================================================
-- File 02: Functions and Stored Procedures (PL/pgSQL)
-- Naming (as in Lab 12): sp_ = procedure, fn_ = function,
--                        p_  = parameter, v_ = variable
-- =====================================================================

-- ---------------------------------------------------------------------
-- fn_yes(text) -> boolean    helper: 'Yes' / '1' -> TRUE
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_yes(p_value TEXT)
RETURNS BOOLEAN
LANGUAGE plpgsql IMMUTABLE
AS $$
BEGIN
    RETURN trim(p_value) IN ('Yes', '1');
END;
$$;

-- ---------------------------------------------------------------------
-- fn_risk_level(probability) -> 'LOW' | 'MEDIUM' | 'HIGH'
-- Used by the trigger on CHURN_PREDICTIONS.
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_risk_level(p_probability NUMERIC)
RETURNS VARCHAR
LANGUAGE plpgsql IMMUTABLE
AS $$
BEGIN
    IF p_probability >= 0.70 THEN
        RETURN 'HIGH';
    ELSIF p_probability >= 0.40 THEN
        RETURN 'MEDIUM';
    ELSE
        RETURN 'LOW';
    END IF;
END;
$$;

-- ---------------------------------------------------------------------
-- sp_load_from_staging()
-- Moves the raw CSV rows from STAGING_TELCO_RAW into the normalized
-- tables. Runs as ONE transaction: if anything fails, nothing is saved.
-- ---------------------------------------------------------------------
CREATE OR REPLACE PROCEDURE sp_load_from_staging()
LANGUAGE plpgsql
AS $$
DECLARE
    v_raw_count       INT;
    v_customer_count  INT;
    v_service_rows    INT;
BEGIN
    SELECT COUNT(*) INTO v_raw_count FROM staging_telco_raw;
    IF v_raw_count = 0 THEN
        RAISE EXCEPTION 'Staging table is empty - load the CSV first';
    END IF;

    -- 1) lookup tables ------------------------------------------------
    INSERT INTO contract_types (name, length_months)
    SELECT DISTINCT trim(contract),
           CASE trim(contract) WHEN 'Month-to-month' THEN 1
                               WHEN 'One year'       THEN 12
                               ELSE 24 END
    FROM staging_telco_raw
    ON CONFLICT (name) DO NOTHING;

    INSERT INTO payment_methods (name, is_automatic)
    SELECT DISTINCT trim(payment_method),
           trim(payment_method) LIKE '%(automatic)%'
    FROM staging_telco_raw
    ON CONFLICT (name) DO NOTHING;

    INSERT INTO internet_service_types (name)
    SELECT DISTINCT CASE trim(internet_service) WHEN 'No' THEN 'None'
                                                ELSE trim(internet_service) END
    FROM staging_telco_raw
    ON CONFLICT (name) DO NOTHING;

    INSERT INTO services (code, name, needs_internet) VALUES
        ('PHONE',             'Phone service',      FALSE),
        ('MULTIPLE_LINES',    'Multiple lines',     FALSE),
        ('ONLINE_SECURITY',   'Online security',    TRUE),
        ('ONLINE_BACKUP',     'Online backup',      TRUE),
        ('DEVICE_PROTECTION', 'Device protection',  TRUE),
        ('TECH_SUPPORT',      'Tech support',       TRUE),
        ('STREAMING_TV',      'Streaming TV',       TRUE),
        ('STREAMING_MOVIES',  'Streaming movies',   TRUE)
    ON CONFLICT (code) DO NOTHING;

    -- 2) customers ----------------------------------------------------
    INSERT INTO customers (customer_id, gender, senior_citizen, has_partner, has_dependents)
    SELECT trim(customer_id), trim(gender), fn_yes(senior_citizen),
           fn_yes(partner), fn_yes(dependents)
    FROM staging_telco_raw
    ON CONFLICT (customer_id) DO NOTHING;

    -- 3) accounts (joins staging to the lookup tables to get the ids) --
    INSERT INTO accounts (customer_id, contract_type_id, payment_method_id, internet_type_id,
                          tenure_months, paperless_billing, monthly_charges, total_charges, churned)
    SELECT trim(s.customer_id),
           ct.contract_type_id,
           pm.payment_method_id,
           it.internet_type_id,
           trim(s.tenure)::SMALLINT,
           fn_yes(s.paperless_billing),
           trim(s.monthly_charges)::NUMERIC,
           NULLIF(trim(s.total_charges), '')::NUMERIC,      -- 11 new customers have a blank value
           fn_yes(s.churn)
    FROM staging_telco_raw s
    JOIN contract_types ct          ON ct.name = trim(s.contract)
    JOIN payment_methods pm         ON pm.name = trim(s.payment_method)
    JOIN internet_service_types it  ON it.name = CASE trim(s.internet_service)
                                                 WHEN 'No' THEN 'None'
                                                 ELSE trim(s.internet_service) END
    ON CONFLICT (customer_id) DO NOTHING;

    -- 4) customer_services: one row per service the customer HAS (1NF) --
    INSERT INTO customer_services (customer_id, service_id)
    SELECT x.customer_id, sv.service_id
    FROM (
        SELECT trim(customer_id) AS customer_id, 'PHONE' AS code, phone_service AS val FROM staging_telco_raw
        UNION ALL SELECT trim(customer_id), 'MULTIPLE_LINES',    multiple_lines    FROM staging_telco_raw
        UNION ALL SELECT trim(customer_id), 'ONLINE_SECURITY',   online_security   FROM staging_telco_raw
        UNION ALL SELECT trim(customer_id), 'ONLINE_BACKUP',     online_backup     FROM staging_telco_raw
        UNION ALL SELECT trim(customer_id), 'DEVICE_PROTECTION', device_protection FROM staging_telco_raw
        UNION ALL SELECT trim(customer_id), 'TECH_SUPPORT',      tech_support      FROM staging_telco_raw
        UNION ALL SELECT trim(customer_id), 'STREAMING_TV',      streaming_tv      FROM staging_telco_raw
        UNION ALL SELECT trim(customer_id), 'STREAMING_MOVIES',  streaming_movies  FROM staging_telco_raw
    ) x
    JOIN services sv ON sv.code = x.code
    WHERE fn_yes(x.val)
    ON CONFLICT DO NOTHING;

    SELECT COUNT(*) INTO v_customer_count FROM customers;
    SELECT COUNT(*) INTO v_service_rows   FROM customer_services;

    IF v_customer_count <> v_raw_count THEN
        RAISE EXCEPTION 'Row count mismatch: staging %, customers %', v_raw_count, v_customer_count;
    END IF;

    RAISE NOTICE 'Loaded % customers and % customer-service rows', v_customer_count, v_service_rows;
END;
$$;

-- ---------------------------------------------------------------------
-- sp_register_model_run(...)  -> returns the new run_id (INOUT)
-- Called by the Python ML job after training.
-- ---------------------------------------------------------------------
CREATE OR REPLACE PROCEDURE sp_register_model_run(
    p_algorithm       VARCHAR,
    p_hyperparameters JSONB,
    p_feature_source  VARCHAR,
    p_train_rows      INT,
    p_test_rows       INT,
    p_accuracy        NUMERIC,
    p_precision       NUMERIC,
    p_recall          NUMERIC,
    p_f1              NUMERIC,
    p_roc_auc         NUMERIC,
    p_confusion       JSONB,
    p_fetch_ms        NUMERIC,
    p_train_ms        NUMERIC,
    INOUT p_run_id    INT DEFAULT NULL
)
LANGUAGE plpgsql
AS $$
BEGIN
    INSERT INTO model_runs (algorithm, hyperparameters, feature_source, train_rows, test_rows,
                            accuracy, precision_score, recall_score, f1_score, roc_auc,
                            confusion_matrix, fetch_ms, train_ms)
    VALUES (p_algorithm, p_hyperparameters, p_feature_source, p_train_rows, p_test_rows,
            p_accuracy, p_precision, p_recall, p_f1, p_roc_auc,
            p_confusion, p_fetch_ms, p_train_ms)
    RETURNING run_id INTO p_run_id;

    RAISE NOTICE 'Model run % registered (% , F1 = %)', p_run_id, p_algorithm, p_f1;
END;
$$;

-- ---------------------------------------------------------------------
-- sp_save_prediction(...)  writes ONE model output back to the database.
-- The trigger trg_pred_set_risk fills risk_level automatically.
-- ---------------------------------------------------------------------
CREATE OR REPLACE PROCEDURE sp_save_prediction(
    p_run_id       INT,
    p_customer_id  VARCHAR,
    p_probability  NUMERIC,
    p_in_test_set  BOOLEAN,
    p_threshold    NUMERIC DEFAULT 0.5
)
LANGUAGE plpgsql
AS $$
BEGIN
    INSERT INTO churn_predictions (run_id, customer_id, churn_probability, predicted_churn, in_test_set)
    VALUES (p_run_id, p_customer_id, round(p_probability, 4), p_probability >= p_threshold, p_in_test_set)
    ON CONFLICT (run_id, customer_id) DO UPDATE
        SET churn_probability = EXCLUDED.churn_probability,
            predicted_churn   = EXCLUDED.predicted_churn,
            in_test_set       = EXCLUDED.in_test_set,
            predicted_at      = now();
END;
$$;

-- ---------------------------------------------------------------------
-- sp_create_retention_campaign(run_id, min_risk)
-- Decision support: for every ACTIVE (not yet churned) customer whose
-- predicted risk is at least p_min_risk, choose a retention action.
-- Uses a FOR loop over rows and IF/ELSIF, like in Lab 12.
-- ---------------------------------------------------------------------
CREATE OR REPLACE PROCEDURE sp_create_retention_campaign(
    p_run_id        INT,
    p_min_risk      VARCHAR DEFAULT 'HIGH',
    INOUT p_created INT DEFAULT 0
)
LANGUAGE plpgsql
AS $$
DECLARE
    r        RECORD;
    v_action VARCHAR(80);
BEGIN
    IF p_min_risk NOT IN ('MEDIUM', 'HIGH') THEN
        RAISE EXCEPTION 'p_min_risk must be MEDIUM or HIGH, got %', p_min_risk;
    END IF;

    PERFORM 1 FROM model_runs WHERE run_id = p_run_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Model run % does not exist', p_run_id;
    END IF;

    DELETE FROM retention_actions WHERE run_id = p_run_id;   -- re-runnable
    p_created := 0;

    FOR r IN
        SELECT p.customer_id, ct.name AS contract, pm.is_automatic,
               EXISTS (SELECT 1 FROM customer_services cs
                       JOIN services s ON s.service_id = cs.service_id
                       WHERE cs.customer_id = p.customer_id AND s.code = 'TECH_SUPPORT') AS has_support,
               a.internet_type_id, it.name AS internet
        FROM churn_predictions p
        JOIN accounts a                ON a.customer_id = p.customer_id
        JOIN contract_types ct         ON ct.contract_type_id = a.contract_type_id
        JOIN payment_methods pm        ON pm.payment_method_id = a.payment_method_id
        JOIN internet_service_types it ON it.internet_type_id = a.internet_type_id
        WHERE p.run_id = p_run_id
          AND a.churned = FALSE
          AND (p.risk_level = 'HIGH' OR (p_min_risk = 'MEDIUM' AND p.risk_level = 'MEDIUM'))
    LOOP
        IF r.contract = 'Month-to-month' AND NOT r.has_support AND r.internet <> 'None' THEN
            v_action := '1-year contract discount + 3 months free Tech Support';
        ELSIF r.contract = 'Month-to-month' AND NOT r.is_automatic THEN
            v_action := '1-year contract discount + auto-payment bonus';
        ELSIF r.contract = 'Month-to-month' THEN
            v_action := 'Offer 20% discount for switching to a 1-year contract';
        ELSIF NOT r.has_support AND r.internet <> 'None' THEN
            v_action := 'Offer 3 months of free Tech Support';
        ELSIF NOT r.is_automatic THEN
            v_action := 'Give a bonus for switching to automatic payment';
        ELSE
            v_action := 'Personal call from the customer success team';
        END IF;

        INSERT INTO retention_actions (run_id, customer_id, action)
        VALUES (p_run_id, r.customer_id, v_action);
        p_created := p_created + 1;
    END LOOP;

    RAISE NOTICE 'Retention campaign for run %: % actions created', p_run_id, p_created;
END;
$$;
