"""
Churn model training job.

Two-way data flow with PostgreSQL:
  1. READ   features with SQL from the view  v_customer_features
  2. CLEAN  / encode / scale the data (preprocessing)
  3. TRAIN  and TEST three algorithms (Logistic Regression, Random Forest, kNN)
  4. WRITE  each model's metrics back with   CALL sp_register_model_run(...)
  5. WRITE  every customer's prediction back CALL sp_save_prediction(...)
            (trigger trg_pred_set_risk sets LOW / MEDIUM / HIGH)
  6. CALL   sp_create_retention_campaign(...) for the best model

No CSV file is read here: the data comes directly from the database.
"""
import json
import time

import numpy as np
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, confusion_matrix, f1_score,
                             precision_score, recall_score, roc_auc_score)
from sklearn.model_selection import train_test_split
from sklearn.neighbors import KNeighborsClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from common.db import connect, query_df

FEATURE_SOURCE = "v_customer_features"

# 1) the SQL query that feeds the model ------------------------------------
FEATURE_QUERY = f"""
SELECT customer_id, gender, senior_citizen, has_partner, has_dependents,
       tenure_months, contract_type, contract_months, payment_method, auto_payment,
       internet_type, paperless_billing, monthly_charges, total_charges,
       num_services, has_phone, has_multiple_lines, has_online_security,
       has_online_backup, has_device_protection, has_tech_support,
       has_streaming_tv, has_streaming_movies, churned
FROM {FEATURE_SOURCE}
ORDER BY customer_id
"""

CATEGORICAL = ["gender", "contract_type", "payment_method", "internet_type"]
NUMERIC = ["tenure_months", "contract_months", "monthly_charges", "total_charges", "num_services"]
BOOLEAN = ["senior_citizen", "has_partner", "has_dependents", "auto_payment", "paperless_billing",
           "has_phone", "has_multiple_lines", "has_online_security", "has_online_backup",
           "has_device_protection", "has_tech_support", "has_streaming_tv", "has_streaming_movies"]
TARGET = "churned"
RANDOM_STATE = 42


def preprocess(df):
    """Data cleaning: fix types and missing values. Returns (X, y)."""
    df = df.copy()
    # NUMERIC columns come from PostgreSQL as Decimal -> float
    for col in NUMERIC:
        df[col] = df[col].astype(float)
    # 11 brand-new customers (tenure = 0) have NULL total_charges -> they paid nothing yet
    missing = df["total_charges"].isna().sum()
    df["total_charges"] = df["total_charges"].fillna(0.0)
    for col in BOOLEAN + [TARGET]:
        df[col] = df[col].astype(int)
    print(f"  cleaning: filled {missing} NULL total_charges with 0, "
          f"{len(df)} rows, {df[TARGET].mean():.1%} churn rate")
    return df[CATEGORICAL + NUMERIC + BOOLEAN], df[TARGET]


def build_models():
    """Encoding + normalization (ColumnTransformer) in front of each algorithm."""
    def pipeline(estimator):
        prep = ColumnTransformer([
            ("cat", OneHotEncoder(handle_unknown="ignore"), CATEGORICAL),
            ("num", StandardScaler(), NUMERIC),          # normalization (z-score)
            ("bool", "passthrough", BOOLEAN),
        ])
        return Pipeline([("prep", prep), ("model", estimator)])

    return {
        "Logistic Regression": (pipeline(LogisticRegression(max_iter=2000, class_weight="balanced")),
                                {"max_iter": 2000, "class_weight": "balanced"}),
        "Random Forest": (pipeline(RandomForestClassifier(n_estimators=300, max_depth=8,
                                                          min_samples_leaf=5, class_weight="balanced",
                                                          random_state=RANDOM_STATE, n_jobs=-1)),
                          {"n_estimators": 300, "max_depth": 8, "min_samples_leaf": 5,
                           "class_weight": "balanced"}),
        "k-Nearest Neighbors": (pipeline(KNeighborsClassifier(n_neighbors=25, weights="distance")),
                                {"n_neighbors": 25, "weights": "distance"}),
    }


def top_features(pipe, n=8):
    """Which inputs mattered most (for the report / dashboard)."""
    names = pipe.named_steps["prep"].get_feature_names_out()
    model = pipe.named_steps["model"]
    if hasattr(model, "feature_importances_"):
        scores = model.feature_importances_
    elif hasattr(model, "coef_"):
        scores = np.abs(model.coef_[0])
    else:
        return []
    order = np.argsort(scores)[::-1][:n]
    return [{"feature": names[i].split("__", 1)[-1], "score": round(float(scores[i]), 4)} for i in order]


def main():
    conn = connect()
    print("[1] Reading features from PostgreSQL view", FEATURE_SOURCE)
    t0 = time.perf_counter()
    df = query_df(conn, FEATURE_QUERY)
    fetch_ms = (time.perf_counter() - t0) * 1000
    print(f"  fetched {len(df)} rows in {fetch_ms:.1f} ms")

    print("[2] Preprocessing")
    X, y = preprocess(df)
    ids = df["customer_id"].to_numpy()
    X_train, X_test, y_train, y_test, id_train, id_test = train_test_split(
        X, y, ids, test_size=0.20, stratify=y, random_state=RANDOM_STATE)
    test_ids = set(id_test)
    print(f"  train = {len(X_train)} rows, test = {len(X_test)} rows (stratified 80/20)")

    print("[3] Training and testing")
    results = []
    for name, (pipe, params) in build_models().items():
        t1 = time.perf_counter()
        pipe.fit(X_train, y_train)
        train_ms = (time.perf_counter() - t1) * 1000
        proba_test = pipe.predict_proba(X_test)[:, 1]
        pred_test = (proba_test >= 0.5).astype(int)
        tn, fp, fn, tp = confusion_matrix(y_test, pred_test).ravel()
        metrics = {
            "accuracy": accuracy_score(y_test, pred_test),
            "precision": precision_score(y_test, pred_test),
            "recall": recall_score(y_test, pred_test),
            "f1": f1_score(y_test, pred_test),
            "roc_auc": roc_auc_score(y_test, proba_test),
        }
        cm = {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)}
        print(f"  {name:<20} acc={metrics['accuracy']:.3f} prec={metrics['precision']:.3f} "
              f"rec={metrics['recall']:.3f} f1={metrics['f1']:.3f} auc={metrics['roc_auc']:.3f} "
              f"({train_ms:.0f} ms)")
        results.append({"name": name, "pipe": pipe, "params": params, "metrics": metrics,
                        "cm": cm, "train_ms": train_ms})

    # register the best model LAST -> trigger trg_model_run_activate makes it the active run
    results.sort(key=lambda r: r["metrics"]["f1"])
    best = results[-1]

    print("[4] Writing model runs and predictions back to PostgreSQL")
    with conn.cursor() as cur:
        for r in results:
            m = r["metrics"]
            hyper = {"params": r["params"], "threshold": 0.5, "test_size": 0.2,
                     "random_state": RANDOM_STATE, "top_features": top_features(r["pipe"])}
            cur.execute(
                "CALL sp_register_model_run(%s::varchar, %s::jsonb, %s::varchar, %s::int, %s::int, "
                "%s::numeric, %s::numeric, %s::numeric, %s::numeric, %s::numeric, %s::jsonb, "
                "%s::numeric, %s::numeric, NULL)",
                (r["name"], json.dumps(hyper), FEATURE_SOURCE, len(X_train), len(X_test),
                 round(m["accuracy"], 4), round(m["precision"], 4), round(m["recall"], 4),
                 round(m["f1"], 4), round(m["roc_auc"], 4), json.dumps(r["cm"]),
                 round(fetch_ms, 2), round(r["train_ms"], 2)))
            run_id = cur.fetchone()[0]

            proba_all = r["pipe"].predict_proba(X)[:, 1]
            rows = [(run_id, cid, float(p), cid in test_ids) for cid, p in zip(ids, proba_all)]
            cur.executemany("CALL sp_save_prediction(%s::int, %s::varchar, %s::numeric, %s::boolean)", rows)
            r["run_id"] = run_id
            print(f"  run {run_id}: {r['name']} -> {len(rows)} predictions saved")

        print("[5] Decision support: retention campaign for the best model")
        cur.execute("CALL sp_create_retention_campaign(%s::int, 'HIGH'::varchar, NULL)", (best["run_id"],))
        created = cur.fetchone()[0]
    conn.commit()

    print(f"  best model = {best['name']} (run {best['run_id']}, F1 = {best['metrics']['f1']:.3f}), "
          f"{created} retention actions created")
    conn.close()


if __name__ == "__main__":
    main()
