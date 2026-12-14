-- =====================================================================
-- CMP307 Database Management Systems - Project
-- Database & Machine Learning Integration: Telco Customer Churn
-- File 01: Schema (DDL)  -- normalized to 3NF
-- =====================================================================
-- The original Kaggle/IBM file is ONE flat table with 21 columns and the
-- key customerID. It is already in 1NF (one value per cell, has a key) and
-- 2NF (single-attribute key). Design problems we fix, keeping every table in 3NF:
--   * 8 yes/no "service" columns = the same fact spread over columns
--     -> SERVICES + CUSTOMER_SERVICES (M:N, one row per service a customer has)
--   * contract / payment method / internet type repeated as text; we also
--     store facts ABOUT them (length_months, is_automatic). Keeping those in
--     the customer row would be a transitive dependency (breaks 3NF)
--     -> lookup tables CONTRACT_TYPES, PAYMENT_METHODS, INTERNET_SERVICE_TYPES
--   * demographics vs. contract/billing -> CUSTOMERS 1:1 ACCOUNTS
-- =====================================================================

SET client_min_messages = warning;

-- ---------------------------------------------------------------------
-- STAGING: raw CSV is loaded here once (only place where a CSV is used)
-- ---------------------------------------------------------------------
CREATE TABLE staging_telco_raw (
    customer_id        TEXT,
    gender             TEXT,
    senior_citizen     TEXT,
    partner            TEXT,
    dependents         TEXT,
    tenure             TEXT,
    phone_service      TEXT,
    multiple_lines     TEXT,
    internet_service   TEXT,
    online_security    TEXT,
    online_backup      TEXT,
    device_protection  TEXT,
    tech_support       TEXT,
    streaming_tv       TEXT,
    streaming_movies   TEXT,
    contract           TEXT,
    paperless_billing  TEXT,
    payment_method     TEXT,
    monthly_charges    TEXT,
    total_charges      TEXT,
    churn              TEXT
);

-- ---------------------------------------------------------------------
-- LOOKUP TABLES (3NF)
-- ---------------------------------------------------------------------
CREATE TABLE contract_types (
    contract_type_id  SMALLSERIAL PRIMARY KEY,
    name              VARCHAR(30) NOT NULL UNIQUE,
    length_months     SMALLINT    NOT NULL CHECK (length_months IN (1, 12, 24))
);

CREATE TABLE payment_methods (
    payment_method_id SMALLSERIAL PRIMARY KEY,
    name              VARCHAR(40) NOT NULL UNIQUE,
    is_automatic      BOOLEAN     NOT NULL
);

CREATE TABLE internet_service_types (
    internet_type_id  SMALLSERIAL PRIMARY KEY,
    name              VARCHAR(20) NOT NULL UNIQUE      -- DSL, Fiber optic, None
);

CREATE TABLE services (
    service_id        SMALLSERIAL PRIMARY KEY,
    code              VARCHAR(30) NOT NULL UNIQUE,     -- e.g. TECH_SUPPORT
    name              VARCHAR(50) NOT NULL,
    needs_internet    BOOLEAN     NOT NULL
);

-- ---------------------------------------------------------------------
-- CORE ENTITIES
-- ---------------------------------------------------------------------
CREATE TABLE customers (
    customer_id       VARCHAR(12) PRIMARY KEY,         -- e.g. 7590-VHVEG
    gender            VARCHAR(6)  NOT NULL CHECK (gender IN ('Male', 'Female')),
    senior_citizen    BOOLEAN     NOT NULL,
    has_partner       BOOLEAN     NOT NULL,
    has_dependents    BOOLEAN     NOT NULL
);

-- One account per customer (1:1). Kept apart from CUSTOMERS because
-- demographics and billing/contract data change for different reasons.
CREATE TABLE accounts (
    customer_id       VARCHAR(12)   PRIMARY KEY
                      REFERENCES customers(customer_id) ON DELETE CASCADE,
    contract_type_id  SMALLINT      NOT NULL REFERENCES contract_types(contract_type_id),
    payment_method_id SMALLINT      NOT NULL REFERENCES payment_methods(payment_method_id),
    internet_type_id  SMALLINT      NOT NULL REFERENCES internet_service_types(internet_type_id),
    tenure_months     SMALLINT      NOT NULL CHECK (tenure_months >= 0),
    paperless_billing BOOLEAN       NOT NULL,
    monthly_charges   NUMERIC(8,2)  NOT NULL CHECK (monthly_charges >= 0),
    total_charges     NUMERIC(10,2)          CHECK (total_charges >= 0),  -- NULL for brand-new customers
    churned           BOOLEAN       NOT NULL                              -- ground-truth label
);

-- M:N  customers <-> services  (replaces 8 repeating yes/no columns)
CREATE TABLE customer_services (
    customer_id       VARCHAR(12) NOT NULL REFERENCES customers(customer_id) ON DELETE CASCADE,
    service_id        SMALLINT    NOT NULL REFERENCES services(service_id),
    PRIMARY KEY (customer_id, service_id)
);

-- ---------------------------------------------------------------------
-- MACHINE LEARNING TABLES (model output is written back here)
-- ---------------------------------------------------------------------
CREATE TABLE model_runs (
    run_id            SERIAL        PRIMARY KEY,
    algorithm         VARCHAR(60)   NOT NULL,
    hyperparameters   JSONB         NOT NULL DEFAULT '{}'::jsonb,
    feature_source    VARCHAR(60)   NOT NULL,              -- which view/table fed the model
    train_rows        INT           NOT NULL,
    test_rows         INT           NOT NULL,
    accuracy          NUMERIC(6,4),
    precision_score   NUMERIC(6,4),
    recall_score      NUMERIC(6,4),
    f1_score          NUMERIC(6,4),
    roc_auc           NUMERIC(6,4),
    confusion_matrix  JSONB,                               -- {"tn":..,"fp":..,"fn":..,"tp":..}
    fetch_ms          NUMERIC(10,2),                       -- time to pull features from DB
    train_ms          NUMERIC(10,2),
    is_active         BOOLEAN       NOT NULL DEFAULT TRUE, -- only newest run is active (trigger)
    trained_at        TIMESTAMPTZ   NOT NULL DEFAULT now()
);

CREATE TABLE churn_predictions (
    prediction_id     BIGSERIAL     PRIMARY KEY,
    run_id            INT           NOT NULL REFERENCES model_runs(run_id) ON DELETE CASCADE,
    customer_id       VARCHAR(12)   NOT NULL REFERENCES customers(customer_id) ON DELETE CASCADE,
    churn_probability NUMERIC(5,4)  NOT NULL CHECK (churn_probability BETWEEN 0 AND 1),
    predicted_churn   BOOLEAN       NOT NULL,
    risk_level        VARCHAR(6)    NOT NULL DEFAULT 'LOW'
                      CHECK (risk_level IN ('LOW', 'MEDIUM', 'HIGH')),   -- set by trigger
    in_test_set       BOOLEAN       NOT NULL,              -- was this row unseen during training?
    predicted_at      TIMESTAMPTZ   NOT NULL DEFAULT now(),
    UNIQUE (run_id, customer_id)
);

CREATE TABLE retention_actions (
    action_id         BIGSERIAL     PRIMARY KEY,
    run_id            INT           NOT NULL REFERENCES model_runs(run_id) ON DELETE CASCADE,
    customer_id       VARCHAR(12)   NOT NULL REFERENCES customers(customer_id) ON DELETE CASCADE,
    action            VARCHAR(80)   NOT NULL,
    created_at        TIMESTAMPTZ   NOT NULL DEFAULT now(),
    UNIQUE (run_id, customer_id)
);

-- Results of the data-structure / index experiment (benchmark.py)
CREATE TABLE benchmarks (
    benchmark_id      SERIAL        PRIMARY KEY,
    name              VARCHAR(80)   NOT NULL,
    variant           VARCHAR(80)   NOT NULL,
    value             NUMERIC(12,3) NOT NULL,
    unit              VARCHAR(10)   NOT NULL CHECK (unit IN ('ms', 'KB')),
    repeats           INT           NOT NULL,
    measured_at       TIMESTAMPTZ   NOT NULL DEFAULT now()
);

-- Design "C" of the experiment: the same customer data stored as one
-- JSON document per customer (the way a document database such as
-- MongoDB would keep it). Filled by benchmark.py.
CREATE TABLE customer_documents (
    customer_id       VARCHAR(12)   PRIMARY KEY REFERENCES customers(customer_id) ON DELETE CASCADE,
    doc               JSONB         NOT NULL
);

-- ---------------------------------------------------------------------
-- INDEXES
-- PKs and UNIQUE constraints already create B-tree indexes.
-- Extra indexes support the joins on foreign keys and the dashboard filters.
-- ---------------------------------------------------------------------
CREATE INDEX idx_accounts_contract      ON accounts (contract_type_id);
CREATE INDEX idx_accounts_payment       ON accounts (payment_method_id);
CREATE INDEX idx_accounts_internet      ON accounts (internet_type_id);
CREATE INDEX idx_custsvc_service        ON customer_services (service_id);
CREATE INDEX idx_pred_run_risk_prob     ON churn_predictions (run_id, risk_level, churn_probability DESC);
CREATE INDEX idx_pred_customer          ON churn_predictions (customer_id);
