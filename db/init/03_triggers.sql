-- =====================================================================
-- File 03: Triggers
-- =====================================================================

-- ---------------------------------------------------------------------
-- 1) Every prediction gets its risk level automatically.
--    BEFORE INSERT/UPDATE -> we can change NEW before it is saved.
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION trg_fn_set_risk_level()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    NEW.risk_level := fn_risk_level(NEW.churn_probability);
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_pred_set_risk
BEFORE INSERT OR UPDATE OF churn_probability ON churn_predictions
FOR EACH ROW
EXECUTE FUNCTION trg_fn_set_risk_level();

-- ---------------------------------------------------------------------
-- 2) Only the newest model run is "active". The dashboard shows the
--    active run. AFTER INSERT -> the new row already exists.
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION trg_fn_activate_latest_run()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    UPDATE model_runs
       SET is_active = FALSE
     WHERE run_id <> NEW.run_id
       AND is_active = TRUE;
    RETURN NULL;     -- return value is ignored for AFTER triggers
END;
$$;

CREATE TRIGGER trg_model_run_activate
AFTER INSERT ON model_runs
FOR EACH ROW
EXECUTE FUNCTION trg_fn_activate_latest_run();

-- ---------------------------------------------------------------------
-- 3) Protect ground truth: a customer's churn label cannot be changed
--    from TRUE back to FALSE (a customer who left cannot "un-leave").
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION trg_fn_protect_churn_label()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    IF OLD.churned = TRUE AND NEW.churned = FALSE THEN
        RAISE EXCEPTION 'Customer % already churned; label cannot be reverted', OLD.customer_id;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_accounts_protect_churn
BEFORE UPDATE OF churned ON accounts
FOR EACH ROW
EXECUTE FUNCTION trg_fn_protect_churn_label();
