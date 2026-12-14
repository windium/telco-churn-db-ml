"""
Data-structure experiment: how does the way we STORE the data affect the
time it takes to get it into the model?

Same 7,043 customers, three storage designs:
  A) normalized relational tables (3NF)  -> view with JOIN + GROUP BY at query time
  B) one flat, denormalized table         -> materialized view (pre-joined)
  C) one JSONB document per customer      -> like a MongoDB collection

Plus an index experiment on churn_predictions.
Results are printed and saved into the BENCHMARKS table.
"""
import json
import statistics
import time

import pandas as pd

from common.db import connect

REPEATS = 20


def server_ms(cur, sql, params=None):
    """Execution time measured by PostgreSQL itself (EXPLAIN ANALYZE)."""
    cur.execute("EXPLAIN (ANALYZE, FORMAT JSON) " + sql, params)
    return float(cur.fetchone()[0][0]["Execution Time"])


def client_ms(cur, sql, params=None, to_frame=None):
    """End-to-end time: run query + transfer rows + build a DataFrame."""
    t0 = time.perf_counter()
    cur.execute(sql, params)
    rows = cur.fetchall()
    if to_frame:
        to_frame(rows)
    else:
        pd.DataFrame(rows)
    return (time.perf_counter() - t0) * 1000


def measure(fn, *args, **kwargs):
    fn(*args, **kwargs)  # warm-up (fills caches)
    return statistics.mean(fn(*args, **kwargs) for _ in range(REPEATS))


def main():
    conn = connect()
    conn.autocommit = False
    cur = conn.cursor()
    results = []

    # prepare design C: JSONB documents built from the same data
    cur.execute("TRUNCATE customer_documents")
    cur.execute("""
        INSERT INTO customer_documents (customer_id, doc)
        SELECT f.customer_id, to_jsonb(f) - 'customer_id' FROM v_customer_features f""")
    cur.execute("REFRESH MATERIALIZED VIEW mv_customer_features_flat")
    cur.execute("ANALYZE customer_documents; ANALYZE mv_customer_features_flat")
    conn.commit()

    designs = {
        "A) 3NF tables + JOIN/GROUP BY view": "SELECT * FROM v_customer_features",
        "B) flat denormalized table (materialized view)": "SELECT * FROM mv_customer_features_flat",
        "C) JSONB document per customer": "SELECT customer_id, doc FROM customer_documents",
    }

    def docs_to_frame(rows):
        pd.DataFrame([{"customer_id": cid, **doc} for cid, doc in rows])

    for variant, sql in designs.items():
        s = measure(server_ms, cur, sql)
        c = measure(client_ms, cur, sql, to_frame=docs_to_frame if variant.startswith("C") else None)
        results += [("feature fetch (server execution)", variant, s),
                    ("feature fetch (query + transfer + DataFrame)", variant, c)]

    # storage size of each design
    cur.execute("""
        SELECT pg_total_relation_size('customers') + pg_total_relation_size('accounts')
             + pg_total_relation_size('customer_services') + pg_total_relation_size('services')
             + pg_total_relation_size('contract_types') + pg_total_relation_size('payment_methods')
             + pg_total_relation_size('internet_service_types'),
               pg_total_relation_size('mv_customer_features_flat'),
               pg_total_relation_size('customer_documents')""")
    sizes = cur.fetchone()

    # index experiment: top-50 HIGH risk customers of the active run
    cur.execute("SELECT run_id FROM model_runs WHERE is_active")
    row = cur.fetchone()
    if row:
        q = ("SELECT customer_id, churn_probability FROM churn_predictions "
             "WHERE run_id = %s AND risk_level = 'HIGH' ORDER BY churn_probability DESC LIMIT 50")
        with_idx = measure(server_ms, cur, q, (row[0],))
        cur.execute("DROP INDEX idx_pred_run_risk_prob")        # only inside this transaction
        without_idx = measure(server_ms, cur, q, (row[0],))
        conn.rollback()                                          # index comes back
        results += [("top-50 HIGH risk query", "with composite index", with_idx),
                    ("top-50 HIGH risk query", "without composite index (bitmap scan + filter + sort)", without_idx)]

    size_labels = ["A) 3NF tables (all 7 tables + indexes)", "B) flat denormalized table",
                   "C) JSONB documents"]
    cur.execute("DELETE FROM benchmarks")
    cur.executemany("INSERT INTO benchmarks (name, variant, value, unit, repeats) VALUES (%s, %s, %s, 'ms', %s)",
                    [(n, v, round(ms, 3), REPEATS) for n, v, ms in results])
    cur.executemany("INSERT INTO benchmarks (name, variant, value, unit, repeats) VALUES (%s, %s, %s, 'KB', 1)",
                    [("storage size", label, round(size / 1024, 1)) for label, size in zip(size_labels, sizes)])
    conn.commit()

    print(f"Benchmark ({REPEATS} repeats each, average ms):")
    for n, v, ms in results:
        print(f"  {n:<46} {v:<50} {ms:8.2f} ms")
    for label, size in zip(size_labels, sizes):
        print(f"  {'storage size':<46} {label:<50} {size/1024:8.1f} KB")
    print(json.dumps({"saved_rows": len(results) + len(sizes)}))
    conn.close()


if __name__ == "__main__":
    main()
