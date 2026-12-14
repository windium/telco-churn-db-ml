"""Generates the ER diagram (Chen notation) and the architecture diagram as SVG.
Run:  python3 docs/diagrams/make_diagrams.py
"""
from pathlib import Path
from xml.sax.saxutils import escape

OUT = Path(__file__).parent
FONT = "font-family='Helvetica, Arial, sans-serif'"


# ---------------------------------------------------------------- ER (Chen)
class Chen:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.lines, self.shapes = [], []

    def line(self, a, b, total=False):
        (x1, y1), (x2, y2) = a, b
        if total:   # total participation = double line
            self.lines.append(f"<line x1='{x1}' y1='{y1}' x2='{x2}' y2='{y2}' stroke='#222' stroke-width='6'/>"
                              f"<line x1='{x1}' y1='{y1}' x2='{x2}' y2='{y2}' stroke='#fff' stroke-width='2'/>")
        else:
            self.lines.append(f"<line x1='{x1}' y1='{y1}' x2='{x2}' y2='{y2}' stroke='#222' stroke-width='1.5'/>")

    def card(self, x, y, text):
        self.shapes.append(f"<text x='{x}' y='{y}' {FONT} font-size='15' font-weight='bold' fill='#b42318' "
                           f"text-anchor='middle'>{text}</text>")

    def entity(self, x, y, name, weak=False, w=150, h=50):
        s = f"<rect x='{x-w/2}' y='{y-h/2}' width='{w}' height='{h}' fill='#eaf1fb' stroke='#1f3b73' stroke-width='2'/>"
        if weak:
            s += f"<rect x='{x-w/2+5}' y='{y-h/2+5}' width='{w-10}' height='{h-10}' fill='none' stroke='#1f3b73' stroke-width='1.5'/>"
        s += f"<text x='{x}' y='{y+5}' {FONT} font-size='14' font-weight='bold' text-anchor='middle'>{name}</text>"
        self.shapes.append(s)
        return (x, y)

    def rel(self, x, y, name, identifying=False, w=130, h=64):
        pts = f"{x},{y-h/2} {x+w/2},{y} {x},{y+h/2} {x-w/2},{y}"
        s = f"<polygon points='{pts}' fill='#fff4e5' stroke='#9a4b00' stroke-width='2'/>"
        if identifying:
            pts2 = f"{x},{y-h/2+7} {x+w/2-12},{y} {x},{y+h/2-7} {x-w/2+12},{y}"
            s += f"<polygon points='{pts2}' fill='none' stroke='#9a4b00' stroke-width='1.5'/>"
        s += f"<text x='{x}' y='{y+4}' {FONT} font-size='12' font-weight='bold' text-anchor='middle'>{name}</text>"
        self.shapes.append(s)
        return (x, y)

    def attr(self, x, y, name, owner, key=False, derived=False, partial_key=False, rx=66):
        self.line((x, y), owner)
        dash = " stroke-dasharray='5,4'" if derived else ""
        deco = ""
        if key:
            deco = " text-decoration='underline'"
        elif partial_key:
            deco = " text-decoration='underline' style='text-decoration-style:dashed'"
        self.shapes.append(f"<ellipse cx='{x}' cy='{y}' rx='{rx}' ry='19' fill='#fff' stroke='#444' stroke-width='1.3'{dash}/>"
                           f"<text x='{x}' y='{y+4}' {FONT} font-size='11.5' text-anchor='middle'{deco}>{name}</text>")

    def svg(self, title):
        body = "\n".join(self.lines + self.shapes)
        return (f"<svg xmlns='http://www.w3.org/2000/svg' width='{self.w}' height='{self.h}' viewBox='0 0 {self.w} {self.h}'>"
                f"<rect width='100%' height='100%' fill='#fff'/>"
                f"<text x='20' y='30' {FONT} font-size='18' font-weight='bold'>{title}</text>\n{body}</svg>")


def er_diagram():
    d = Chen(1500, 1000)
    ACC = (420, 450); CUS = (900, 450); SRV = (1340, 450); RUN = (900, 840)
    CT = (150, 170); PM = (430, 170); IT = (690, 170)

    # relationships + connecting lines (drawn before shapes)
    HAS = (660, 450); UNDER = (285, 310); PAYS = (430, 310); USES = (560, 310)
    SUB = (1120, 450); PRED = (770, 650); TARG = (1030, 650)
    d.line(CUS, HAS, total=True); d.line(HAS, ACC, total=True)
    d.line(ACC, UNDER, total=True); d.line(UNDER, CT)
    d.line(ACC, PAYS, total=True); d.line(PAYS, PM)
    d.line(ACC, USES, total=True); d.line(USES, IT)
    d.line(CUS, SUB); d.line(SUB, SRV)
    d.line(CUS, PRED); d.line(PRED, RUN, total=True)
    d.line(CUS, TARG); d.line(TARG, RUN)

    # attributes
    d.attr(300, 70, "contract_type_id", CT, key=True, rx=72); d.attr(150, 70, "name", CT, rx=45)
    d.attr(60, 250, "length_months", CT, rx=62)
    d.attr(545, 70, "payment_method_id", PM, key=True, rx=78); d.attr(420, 70, "name", PM, rx=45); d.attr(340, 250, "is_automatic", PM, rx=58)
    d.attr(705, 70, "internet_type_id", IT, key=True, rx=70); d.attr(840, 120, "name", IT, rx=45)
    for i, (nm, k) in enumerate([("tenure_months", 0), ("paperless_billing", 0), ("monthly_charges", 0),
                                 ("total_charges", 0), ("churned (label)", 0)]):
        d.attr(110, 400 + i * 52, nm, ACC, rx=72)
    for (x, y, nm, k) in [(760, 330, "customer_id", True), (840, 280, "gender", False),
                          (960, 265, "senior_citizen", False), (1060, 300, "has_partner", False),
                          (1090, 365, "has_dependents", False)]:
        d.attr(x, y, nm, CUS, key=k)
    for (x, y, nm, k) in [(1260, 330, "service_id", True), (1420, 330, "code", False),
                          (1260, 570, "name", False), (1420, 570, "needs_internet", False)]:
        d.attr(x, y, nm, SRV, key=k, rx=60)
    for i, nm in enumerate(["churn_probability", "predicted_churn", "risk_level", "in_test_set", "predicted_at"]):
        d.attr(560, 580 + i * 50, nm, PRED, derived=(nm == "risk_level"), rx=70)
    for i, nm in enumerate(["action", "created_at"]):
        d.attr(1210, 620 + i * 55, nm, TARG, rx=55)
    for (x, y, nm, k) in [(700, 930, "run_id", True), (830, 960, "algorithm", False), (980, 960, "f1_score ...", False),
                          (1120, 925, "hyperparameters", False), (1150, 850, "is_active", False)]:
        d.attr(x, y, nm, RUN, key=k)

    # entity / relationship shapes
    d.entity(*CT, "CONTRACT_TYPE", w=160); d.entity(*PM, "PAYMENT_METHOD", w=170); d.entity(*IT, "INTERNET_TYPE", w=160)
    d.entity(*ACC, "ACCOUNT", weak=True); d.entity(*CUS, "CUSTOMER"); d.entity(*SRV, "SERVICE")
    d.entity(*RUN, "MODEL_RUN")
    d.rel(*HAS, "HAS", identifying=True); d.rel(*UNDER, "UNDER", w=110); d.rel(*PAYS, "PAYS_WITH", w=120)
    d.rel(*USES, "USES", w=100); d.rel(*SUB, "SUBSCRIBES", w=140); d.rel(*PRED, "PREDICTS", w=130)
    d.rel(*TARG, "TARGETS", w=120)

    # cardinalities
    d.card(780, 440, "1"); d.card(540, 440, "1")
    d.card(360, 385, "N"); d.card(215, 245, "1")
    d.card(445, 395, "N"); d.card(445, 225, "1")
    d.card(500, 380, "N"); d.card(630, 230, "1")
    d.card(1010, 440, "M"); d.card(1240, 440, "N")
    d.card(820, 535, "M"); d.card(835, 755, "N")
    d.card(980, 535, "M"); d.card(975, 755, "N")

    # legend
    lg = 795
    d.shapes.append(
        f"<g {FONT} font-size='12'>"
        f"<rect x='20' y='{lg}' width='330' height='190' fill='#fafafa' stroke='#ccc'/>"
        f"<text x='32' y='{lg+22}' font-weight='bold'>Legend (Chen notation)</text>"
        f"<rect x='32' y='{lg+34}' width='40' height='18' fill='#eaf1fb' stroke='#1f3b73'/><text x='82' y='{lg+48}'>entity</text>"
        f"<rect x='170' y='{lg+34}' width='40' height='18' fill='#eaf1fb' stroke='#1f3b73'/><rect x='173' y='{lg+37}' width='34' height='12' fill='none' stroke='#1f3b73'/><text x='218' y='{lg+48}'>weak entity</text>"
        f"<polygon points='52,{lg+62} 72,{lg+74} 52,{lg+86} 32,{lg+74}' fill='#fff4e5' stroke='#9a4b00'/><text x='82' y='{lg+78}'>relationship</text>"
        f"<polygon points='190,{lg+62} 210,{lg+74} 190,{lg+86} 170,{lg+74}' fill='#fff4e5' stroke='#9a4b00'/><polygon points='190,{lg+66} 204,{lg+74} 190,{lg+82} 176,{lg+74}' fill='none' stroke='#9a4b00'/><text x='218' y='{lg+78}'>identifying rel.</text>"
        f"<ellipse cx='52' cy='{lg+104}' rx='20' ry='9' fill='#fff' stroke='#444'/><text x='82' y='{lg+108}' text-decoration='underline'>key</text><text x='112' y='{lg+108}'>attribute</text>"
        f"<ellipse cx='190' cy='{lg+104}' rx='20' ry='9' fill='#fff' stroke='#444' stroke-dasharray='4,3'/><text x='218' y='{lg+108}'>derived attribute</text>"
        f"<line x1='32' y1='{lg+130}' x2='72' y2='{lg+130}' stroke='#222' stroke-width='1.5'/><text x='82' y='{lg+134}'>partial participation</text>"
        f"<line x1='32' y1='{lg+152}' x2='72' y2='{lg+152}' stroke='#222' stroke-width='6'/><line x1='32' y1='{lg+152}' x2='72' y2='{lg+152}' stroke='#fff' stroke-width='2'/><text x='82' y='{lg+156}'>total participation</text>"
        f"<text x='32' y='{lg+178}' fill='#b42318' font-weight='bold'>1, N, M</text><text x='90' y='{lg+178}'>cardinality</text>"
        f"</g>")
    (OUT / "er_diagram.svg").write_text(d.svg("ER Diagram - Telco Churn Database (Chen notation)"))


# ------------------------------------------------------------ Architecture
def box(x, y, w, h, title, lines=(), fill="#fff", stroke="#1f3b73", title_size=14):
    s = (f"<rect x='{x}' y='{y}' width='{w}' height='{h}' rx='10' fill='{fill}' stroke='{stroke}' stroke-width='2'/>"
         f"<text x='{x+14}' y='{y+24}' {FONT} font-size='{title_size}' font-weight='bold' fill='#13233f'>{escape(title)}</text>")
    for i, ln in enumerate(lines):
        s += f"<text x='{x+14}' y='{y+46+i*18}' {FONT} font-size='12' fill='#344054'>{escape(ln)}</text>"
    return s


def arrow(x1, y1, x2, y2, label="", color="#1f5fbf", lx=None, ly=None, dashed=False):
    dash = " stroke-dasharray='7,5'" if dashed else ""
    s = f"<line x1='{x1}' y1='{y1}' x2='{x2}' y2='{y2}' stroke='{color}' stroke-width='2.5' marker-end='url(#ah)'{dash}/>"
    if label:
        lx = lx if lx is not None else (x1 + x2) / 2 + 6
        ly = ly if ly is not None else (y1 + y2) / 2 - 6
        s += f"<text x='{lx}' y='{ly}' {FONT} font-size='11.5' fill='{color}' font-weight='bold'>{escape(label)}</text>"
    return s


def architecture():
    W, H = 1500, 900
    p = [f"<svg xmlns='http://www.w3.org/2000/svg' width='{W}' height='{H}' viewBox='0 0 {W} {H}'>",
         "<defs><marker id='ah' markerWidth='10' markerHeight='8' refX='9' refY='4' orient='auto'>"
         "<polygon points='0 0, 10 4, 0 8' fill='context-stroke'/></marker></defs>",
         "<rect width='100%' height='100%' fill='#fff'/>",
         f"<text x='20' y='34' {FONT} font-size='20' font-weight='bold'>System Architecture - Database &amp; ML Integration</text>",
         f"<text x='20' y='56' {FONT} font-size='13' fill='#667085'>Single machine deployment: one Proxmox host -> one LXC container -> three Docker containers on one Docker network</text>"]

    # client
    p.append(box(20, 360, 200, 150, "Client (laptop)", ["Web browser", "http://localhost:8080", "", "SSH tunnel to the server"], fill="#f2f4f7", stroke="#475467"))
    # proxmox host
    p.append(f"<rect x='260' y='80' width='1220' height='800' rx='14' fill='#f9fafb' stroke='#98a2b3' stroke-width='2' stroke-dasharray='8,5'/>")
    p.append(f"<text x='280' y='106' {FONT} font-size='14' font-weight='bold' fill='#475467'>Proxmox VE 9.2 host - bridge vmbr0 10.10.0.0/24 with NAT</text>")
    p.append(f"<rect x='300' y='125' width='1160' height='735' rx='12' fill='#f4f8ff' stroke='#1f5fbf' stroke-width='2'/>")
    p.append(f"<text x='320' y='150' {FONT} font-size='14' font-weight='bold' fill='#1f3b73'>LXC container 132 'dbms-project' - Debian 12 - 10.10.0.132 - Docker Engine 29 + Compose</text>")
    p.append(f"<rect x='330' y='165' width='1110' height='675' rx='10' fill='#fff' stroke='#7a9cd6' stroke-width='1.5' stroke-dasharray='5,4'/>")
    p.append(f"<text x='345' y='186' {FONT} font-size='12.5' fill='#1f5fbf' font-weight='bold'>docker compose project 'telco-churn' (network: telco-churn_default)</text>")

    # db container
    p.append(box(820, 210, 600, 610, "db - PostgreSQL 16.4   (port 5432, volume pgdata)", [], fill="#eef4ff"))
    p.append(box(845, 255, 260, 120, "Import (runs once)", ["Telco-Customer-Churn.csv", "COPY -> staging_telco_raw", "CALL sp_load_from_staging()"], fill="#fff"))
    p.append(box(1135, 255, 260, 120, "3NF tables", ["customers, accounts", "customer_services, services", "contract_types, payment_methods,", "internet_service_types"], fill="#fff"))
    p.append(box(845, 400, 550, 100, "Views", ["v_customer_features  (JOIN + GROUP BY, the model's input)", "v_latest_predictions, v_risk_summary, v_churn_by_contract", "mv_customer_features_flat / customer_documents (experiment)"], fill="#fff"))
    p.append(box(845, 525, 550, 120, "Stored procedures & functions (PL/pgSQL)", ["sp_register_model_run(...)  sp_save_prediction(...)", "sp_create_retention_campaign(run, min_risk)", "fn_risk_level(probability)"], fill="#fff"))
    p.append(box(845, 670, 260, 125, "ML output tables", ["model_runs", "churn_predictions", "retention_actions", "benchmarks"], fill="#fff"))
    p.append(box(1135, 670, 260, 125, "Triggers", ["trg_pred_set_risk", "trg_model_run_activate", "trg_accounts_protect_churn"], fill="#fff"))
    p.append(arrow(1105, 315, 1133, 315))
    p.append(arrow(1265, 375, 1265, 398))
    p.append(arrow(1120, 645, 1000, 668))
    p.append(arrow(1135, 732, 1107, 732))

    # ml container
    p.append(box(360, 230, 380, 250, "ml - Python 3.12 job (runs and exits)", [
        "1  SELECT ... FROM v_customer_features", "2  clean / one-hot / StandardScaler", "3  train + test (80/20 stratified):",
        "    Logistic Regression, Random Forest, kNN", "4  CALL sp_register_model_run(...)", "5  CALL sp_save_prediction(...) x 7,043",
        "6  CALL sp_create_retention_campaign(...)", "7  benchmark.py: EXPLAIN ANALYZE tests"], fill="#ecfdf3", stroke="#067647"))
    p.append(box(360, 560, 380, 180, "web - Flask + gunicorn (port 8080)", [
        "Dashboard: metrics, risk levels, confusion", "matrix, top-risk customers, actions,", "benchmark results, customer lookup",
        "Button -> CALL sp_create_retention_campaign", "JSON API: /api/predictions"], fill="#fef6fb", stroke="#c11574"))

    # data flow arrows
    p.append(arrow(740, 290, 843, 440, "SQL SELECT (psycopg, TCP 5432)", color="#067647", lx=600, ly=205))
    p.append(arrow(740, 400, 843, 585, "CALL procedures (write-back)", color="#b54708", lx=640, ly=520))
    p.append(arrow(843, 460, 742, 620, "SELECT views", color="#c11574", lx=745, ly=545))
    p.append(arrow(220, 450, 358, 650, "HTTP", color="#475467", lx=250, ly=575))
    p.append(arrow(358, 680, 222, 480, "", color="#475467"))
    p.append(f"<text x='20' y='560' {FONT} font-size='11.5' fill='#475467'>ssh -L 8080:10.10.0.132:8080</text>")
    p.append(f"<text x='20' y='578' {FONT} font-size='11.5' fill='#475467'>user@&lt;proxmox-host&gt;</text>")
    p.append("</svg>")
    (OUT / "architecture.svg").write_text("\n".join(p))


if __name__ == "__main__":
    er_diagram()
    architecture()
    print("written:", sorted(x.name for x in OUT.glob("*.svg")))
