"""
Dashboard: re-displays the model outputs that were saved in PostgreSQL.
Every number on these pages comes from a SQL query (views / tables).
"""
from flask import Flask, flash, jsonify, redirect, render_template, request, url_for

from common.db import connect

app = Flask(__name__)
app.secret_key = "cmp307-demo"   # only used for flash messages


def fetch_all(sql, params=None):
    with connect(retries=5) as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        cols = [c.name for c in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]


def fetch_one(sql, params=None):
    rows = fetch_all(sql, params)
    return rows[0] if rows else None


@app.route("/")
def dashboard():
    active = fetch_one("SELECT * FROM model_runs WHERE is_active")
    runs = fetch_all("SELECT run_id, algorithm, accuracy, precision_score, recall_score, f1_score, "
                     "roc_auc, train_ms, is_active, trained_at FROM model_runs ORDER BY run_id DESC")
    risk = fetch_all("SELECT risk_level, COUNT(*) AS customers, "
                     "SUM(CASE WHEN actually_churned THEN 1 ELSE 0 END) AS churned, "
                     "SUM(CASE WHEN in_test_set THEN 1 ELSE 0 END) AS test_customers, "
                     "SUM(CASE WHEN in_test_set AND actually_churned THEN 1 ELSE 0 END) AS test_churned "
                     "FROM v_latest_predictions GROUP BY risk_level "
                     "ORDER BY CASE risk_level WHEN 'HIGH' THEN 1 WHEN 'MEDIUM' THEN 2 ELSE 3 END")
    by_contract = fetch_all("SELECT * FROM v_churn_by_contract")
    risk_by_contract = fetch_all("SELECT * FROM v_risk_summary ORDER BY contract_type, risk_level")
    at_risk = fetch_all("SELECT customer_id, churn_probability, contract_type, internet_type, "
                        "payment_method, tenure_months, monthly_charges, retention_action "
                        "FROM v_latest_predictions WHERE risk_level = 'HIGH' AND NOT actually_churned "
                        "ORDER BY churn_probability DESC LIMIT 25")
    actions = fetch_all("SELECT action, COUNT(*) AS customers FROM retention_actions ra "
                        "JOIN model_runs m ON m.run_id = ra.run_id AND m.is_active "
                        "GROUP BY action ORDER BY customers DESC")
    bench = fetch_all("SELECT name, variant, value, unit FROM benchmarks ORDER BY benchmark_id")
    total = sum(r["customers"] for r in risk) or 1
    return render_template("dashboard.html", active=active, runs=runs, risk=risk, total=total,
                           by_contract=by_contract, risk_by_contract=risk_by_contract,
                           at_risk=at_risk, actions=actions, bench=bench)


@app.route("/customer")
def customer():
    cid = request.args.get("id", "").strip()
    features = fetch_one("SELECT * FROM v_customer_features WHERE customer_id = %s", (cid,)) if cid else None
    history = fetch_all("SELECT p.run_id, m.algorithm, p.churn_probability, p.predicted_churn, "
                        "p.risk_level, p.in_test_set, m.is_active, ra.action "
                        "FROM churn_predictions p JOIN model_runs m ON m.run_id = p.run_id "
                        "LEFT JOIN retention_actions ra ON ra.run_id = p.run_id AND ra.customer_id = p.customer_id "
                        "WHERE p.customer_id = %s ORDER BY p.run_id DESC", (cid,)) if cid else []
    return render_template("customer.html", cid=cid, features=features, history=history)


@app.post("/campaign")
def campaign():
    """Calls the stored procedure from the application."""
    min_risk = request.form.get("min_risk", "HIGH")
    with connect(retries=5) as conn, conn.cursor() as cur:
        cur.execute("SELECT run_id FROM model_runs WHERE is_active")
        run = cur.fetchone()
        if run:
            cur.execute("CALL sp_create_retention_campaign(%s::int, %s::varchar, NULL)", (run[0], min_risk))
            created = cur.fetchone()[0]
            conn.commit()
            flash(f"CALL sp_create_retention_campaign({run[0]}, '{min_risk}') created {created} actions")
    return redirect(url_for("dashboard"))


@app.route("/api/predictions")
def api_predictions():
    risk = request.args.get("risk", "HIGH")
    rows = fetch_all("SELECT customer_id, churn_probability, risk_level, retention_action "
                     "FROM v_latest_predictions WHERE risk_level = %s "
                     "ORDER BY churn_probability DESC LIMIT 100", (risk,))
    return jsonify(rows)


@app.template_filter("pct")
def pct(value):
    return "-" if value is None else f"{float(value) * 100:.1f}%"


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080, debug=True)
