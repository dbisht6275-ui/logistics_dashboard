from io import BytesIO

import streamlit as st
import pandas as pd

from html import escape as esc

from datetime import date, timedelta
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

# ============================================================
# DATA
# ============================================================

VENDOR_ROUTE_SQL = """
;WITH PAYMENT_DATA AS
(
    SELECT
        PD.LHCNO,
        SUM(CASE
            WHEN PH.MODE = 'J' AND PH.CRLEDCODE = '0000009606' AND PH.ADVANCE = 'Y'
            THEN IIF(PBR.COUNTRY = 'NEPAL', PD.PAIDAMOUNT / 1.60, PD.PAIDAMOUNT)
            ELSE 0
        END) AS IOCL_ADV,
        MAX(CASE
            WHEN PH.MODE = 'J' AND PH.CRLEDCODE = '0000009606' AND PH.ADVANCE = 'Y'
            THEN PH.ADVICEDATE
        END) AS IOCL_ADV_DT,
        SUM(CASE
            WHEN PH.MODE = 'E' AND PH.ADVANCE = 'Y'
            THEN IIF(PBR.COUNTRY = 'NEPAL', PD.PAIDAMOUNT / 1.60, PD.PAIDAMOUNT)
            ELSE 0
        END) AS HO_ADV,
        MAX(CASE
            WHEN PH.MODE = 'E' AND PH.ADVANCE = 'Y'
            THEN CN.PAYMENTDT
        END) AS HO_ADV_DT,
        SUM(CASE
            WHEN PH.MODE = 'C' AND PH.ADVANCE = 'Y'
            THEN IIF(PBR.COUNTRY = 'NEPAL', PD.PAIDAMOUNT / 1.60, PD.PAIDAMOUNT)
            ELSE 0
        END) AS CASH_ADV,
        MAX(CASE
            WHEN PH.MODE = 'C' AND PH.ADVANCE = 'Y'
            THEN CN.PAYMENTDT
        END) AS CASH_ADV_DT,
        SUM(CASE
            WHEN PH.MODE = 'J' AND PH.CRLEDCODE NOT IN ('0000009606') AND PH.ADVANCE = 'Y'
            THEN IIF(PBR.COUNTRY = 'NEPAL', PD.PAIDAMOUNT / 1.60, PD.PAIDAMOUNT)
            ELSE 0
        END) AS JRNL_ADV,
        MAX(CASE
            WHEN PH.MODE = 'J' AND PH.CRLEDCODE NOT IN ('0000009606') AND PH.ADVANCE = 'Y'
            THEN CN.PAYMENTDT
        END) AS JRNL_ADV_DT,
        SUM(CASE
            WHEN PH.MODE = 'J' AND PH.CRLEDCODE = '0000009606' AND PH.ADVANCE = 'N'
            THEN IIF(PBR.COUNTRY = 'NEPAL', PD.PAIDAMOUNT / 1.60, PD.PAIDAMOUNT)
            ELSE 0
        END) AS IOCL_BAL,
        MAX(CASE
            WHEN PH.MODE = 'J' AND PH.CRLEDCODE = '0000009606' AND PH.ADVANCE = 'N'
            THEN PH.ADVICEDATE
        END) AS IOCL_BAL_DT,
        SUM(CASE
            WHEN PH.MODE = 'E' AND PH.ADVANCE = 'N'
            THEN IIF(PBR.COUNTRY = 'NEPAL', PD.PAIDAMOUNT / 1.60, PD.PAIDAMOUNT)
            ELSE 0
        END) AS HO_BAL,
        MAX(CASE
            WHEN PH.MODE = 'E' AND PH.ADVANCE = 'N'
            THEN CN.PAYMENTDT
        END) AS HO_BAL_DT,
        SUM(CASE
            WHEN PH.MODE = 'C' AND PH.ADVANCE = 'N'
            THEN IIF(PBR.COUNTRY = 'NEPAL', PD.PAIDAMOUNT / 1.60, PD.PAIDAMOUNT)
            ELSE 0
        END) AS CASH_BAL,
        MAX(CASE
            WHEN PH.MODE = 'C' AND PH.ADVANCE = 'N'
            THEN CN.PAYMENTDT
        END) AS CASH_BAL_DT,
        SUM(CASE
            WHEN PH.MODE = 'J' AND PH.CRLEDCODE NOT IN ('0000009606') AND PH.ADVANCE = 'N'
            THEN IIF(PBR.COUNTRY = 'NEPAL', PD.PAIDAMOUNT / 1.60, PD.PAIDAMOUNT)
            ELSE 0
        END) AS JRNL_BAL,
        MAX(CASE
            WHEN PH.MODE = 'J' AND PH.CRLEDCODE NOT IN ('0000009606') AND PH.ADVANCE = 'N'
            THEN CN.PAYMENTDT
        END) AS JRNL_BAL_DT
    FROM VIEWALLCOMPANIESLHCPAYMENTDETAIL PD
    LEFT JOIN VIEWALLCOMPANIESLHCPAYMENTHEAD PH
        ON PH.ADVICENO = PD.ADVICENO
    LEFT JOIN STATIONMAST PBR ON PBR.STNCODE = PH.BRANCHCODE
    LEFT JOIN
    (
        SELECT ADVICENO, MAX(PAYMENTDT) AS PAYMENTDT
        FROM LHCPAYMENTCREDITNOTE
        WHERE CANCEL <> 'Y'
        GROUP BY ADVICENO
    ) CN ON CN.ADVICENO = PD.ADVICENO
    WHERE PD.CANCEL <> 'Y'
      AND PH.CANCEL <> 'Y'
    GROUP BY PD.LHCNO
),
PENDING_DATA AS
(
    SELECT
        P.LHCNO,
        SUM(CASE
            WHEN P.COMPANYID IN ('26498135', '26498134')
                THEN (ISNULL(P.PAIDAMOUNT, 0)
                    + ISNULL(P.PENALTY, 0)
                    + ISNULL(P.DAMAGERECOVERABLE, 0)
                    - ISNULL(P.DETENTION, 0)) / 1.60
            WHEN P.COMPANYID = '26498132'
                THEN ISNULL(P.PAIDAMOUNT, 0)
                    + ISNULL(P.PENALTY, 0)
                    + ISNULL(P.DAMAGERECOVERABLE, 0)
                    - ISNULL(P.DETENTION, 0)
            ELSE 0
        END) AS TOT_PAID
    FROM VIEWALLCOMPANIESLHCPAYMENTDETAIL P
    INNER JOIN VIEWALLCOMPANIESLHCPAYMENTHEAD PH
        ON PH.ADVICENO = P.ADVICENO
    WHERE P.CANCEL <> 'Y'
      AND PH.CANCEL <> 'Y'
    GROUP BY P.LHCNO
)
SELECT DISTINCT
    AG.ISAGENCY, BR.ZONENAME AS ZONE, BR.HUBNAME AS CIRCLE, BR.STNNAME AS BRANCH,
    DSTZONE.DESTINATION_ZONE, DSTCIRCLE.DESTINATION_CIRCLE,
    DST.DESTINATION, LB.LHCNO, LB.LHCDT, LHD.LHCTYPE,
    CASE WHEN LB.MANIFESTTYPE = 'I' THEN 'FEEDER'
         WHEN LB.MANIFESTTYPE = 'O' THEN 'LINE HAUL'
         WHEN LB.MANIFESTTYPE = 'D' THEN 'LAST MILE'
         ELSE '' END AS MANIFESTTYPE, VM.REGNO,
    VT.TYPENAME AS VEHICLTYPE, LH.PAN, VM.OWNED, LH.PAIDTOVENDCODE,
    VD.PANNO, VD.GSTNO, VD.VENDNAME, VD.CTELNO AS CONTACTNO, VD.BLACKLISTED, HIRE.HIREAMOUNT,
    (LB.LHCAMOUNT - LH.TDSAMOUNT) AS LHCAMT,
    AR.ARRDT, LB.ADVANCE, (LB.LHCAMOUNT - LB.ADVANCE - LH.TDSAMOUNT) AS BALANCE,
    ISNULL(P.IOCL_ADV, 0) AS IOCL_ADV,
    P.IOCL_ADV_DT,
    ISNULL(P.HO_ADV, 0) AS HO_ADV,
    P.HO_ADV_DT,
    ISNULL(P.CASH_ADV, 0) AS CASH_ADV,
    P.CASH_ADV_DT,
    ISNULL(P.IOCL_BAL, 0) AS IOCL_BAL,
    P.IOCL_BAL_DT,
    ISNULL(P.HO_BAL, 0) AS HO_BAL,
    P.HO_BAL_DT,
    ISNULL(P.CASH_BAL, 0) AS CASH_BAL,
    P.CASH_BAL_DT,
    ISNULL(PD.TOT_PAID, 0) AS TOT_PAID,
    (LB.LHCAMOUNT - LH.TDSAMOUNT) - ISNULL(PD.TOT_PAID, 0) AS PENDING_BAL,
    DBO.CONVERT2APPDATE(AR.ARRDT) AS ARRIVALDT,
    DATEDIFF(DAY, LB.LHCDT, GETDATE()) AS BAL_PENDING_DAYS
FROM VIEWLHCDETAIL LB
INNER JOIN VIEWLHCREGISTER DST ON DST.LHCNO = LB.LHCNO
INNER JOIN LHCHEAD LH ON LH.LHCNO = LB.LHCNO
INNER JOIN VIEWSTATIONMAST BR ON BR.STNCODE = LH.BRANCHCODE
INNER JOIN STATIONMAST AG ON AG.STNCODE = LH.BRANCHCODE
INNER JOIN VENDMAST VD ON VD.VENDCODE = LH.PAIDTOVENDCODE
LEFT JOIN LHCHEADDETAIL LHD ON LHD.LHCNO = LH.LHCNO
LEFT JOIN VIEWALLCOMPANIESVIEWLHCMANIFEST MF
    ON MF.LHCNO = LB.LHCNO
    AND MF.MANIFESTNO = LB.MANIFESTNO
    AND MF.MANIFESTTYPE = LB.MANIFESTTYPE
    AND MF.COMPANYID = '26498132'
LEFT JOIN vehiclemast VM ON VM.VEHICLECODE = LH.MODECODE
LEFT JOIN VEHICLETYPEMAST VT ON VT.typecode = VM.typecode
LEFT JOIN PAYMENT_DATA P ON P.LHCNO = LB.LHCNO
LEFT JOIN PENDING_DATA PD ON PD.LHCNO = LB.LHCNO
OUTER APPLY
(
    SELECT MAX(A.DT) AS ARRDT
    FROM VIEWALLCOMPANIESVEHICLEARRIVAL A
    WHERE A.LHCNO = LH.LHCNO
) AS AR
OUTER APPLY
(
    SELECT SUM(TRY_CONVERT(DECIMAL(18,2), LE.AMOUNT)) AS HIREAMOUNT
    FROM LHCEXPENSE LE
    INNER JOIN MFEXPENSEMAST ME ON ME.MFEXPCODE = LE.MFEXPCODE
    WHERE LE.LHCNO = LH.LHCNO
      AND ISNULL(LE.CANCEL, 'N') <> 'Y'
      AND ME.MFEXPNAME = 'VEHICLE HIRE COST'
) AS HIRE
OUTER APPLY
(
    SELECT STRING_AGG(CAST(X.ZONENAME AS NVARCHAR(MAX)), ', ')
        WITHIN GROUP (ORDER BY X.ZONENAME) AS DESTINATION_ZONE
    FROM (
        SELECT DISTINCT STN.ZONENAME
        FROM STRING_SPLIT(DST.DESTINATION, ',') D
        INNER JOIN VIEWSTATIONMAST STN
            ON STN.STNNAME = LTRIM(RTRIM(D.VALUE))
        WHERE ISNULL(STN.ZONENAME, '') <> ''
    ) X
) AS DSTZONE
OUTER APPLY
(
    SELECT STRING_AGG(CAST(X.HUBNAME AS NVARCHAR(MAX)), ', ')
        WITHIN GROUP (ORDER BY X.HUBNAME) AS DESTINATION_CIRCLE
    FROM (
        SELECT DISTINCT STN.HUBNAME
        FROM STRING_SPLIT(DST.DESTINATION, ',') D
        INNER JOIN VIEWSTATIONMAST STN
            ON STN.STNNAME = LTRIM(RTRIM(D.VALUE))
        WHERE ISNULL(STN.HUBNAME, '') <> ''
    ) X
) AS DSTCIRCLE
WHERE LH.LHCDT >= :from_date
    AND LH.LHCDT < DATEADD(DAY, 1, CAST(:to_date AS date))
    AND (LB.LHCAMOUNT - LH.TDSAMOUNT) > 0
    AND LB.CANCEL <> 'Y';
"""


@st.cache_resource(show_spinner=False)
def get_vendor_route_engine():
    """Reuse the SQL Server connection pool across Streamlit reruns."""
    connection_url = URL.create(
        "mssql+pymssql",
        username=st.secrets["DB_USER"],
        password=st.secrets["DB_PASSWORD"],
        host=st.secrets["DB_SERVER"],
        port=int(st.secrets["DB_PORT"]),
        database=st.secrets["DB_NAME"],
    )
    return create_engine(connection_url, pool_pre_ping=True, pool_recycle=1800,
                         pool_size=2, max_overflow=1)


@st.cache_data(ttl=600, show_spinner=False)
def load_vendor_route_data(from_date, to_date) -> pd.DataFrame:
    with get_vendor_route_engine().connect() as conn:
        return pd.read_sql_query(
            text(VENDOR_ROUTE_SQL.strip()), conn,
            params={"from_date": from_date, "to_date": to_date},
        )


def nm(s) -> str:
    return "" if pd.isna(s) else " ".join(str(s).split())


def clean_dest(s) -> str:
    seen = []
    for p in nm(s).split(","):
        p = nm(p)
        if p and p not in seen:
            seen.append(p)
    return ", ".join(seen)


def prepare(df: pd.DataFrame) -> pd.DataFrame:
    d = pd.DataFrame({
        "z": df["ZONE"].map(nm),
        "circle": df["CIRCLE"].map(nm),
        "dest_zone": df["DESTINATION_ZONE"].map(clean_dest),
        "dest_circle": df["DESTINATION_CIRCLE"].map(clean_dest),
        "manifest_type": df["MANIFESTTYPE"].map(nm),
        "b": df["BRANCH"].map(nm),
        "d": df["DESTINATION"].map(clean_dest),
        "v": df["VENDNAME"].map(nm),
        "vendor_code": df["PAIDTOVENDCODE"].map(nm),
        "contact": df["CONTACTNO"].map(nm),
        "blacklisted": df["BLACKLISTED"].map(nm),
        "vehicle_type": df["VEHICLTYPE"].map(nm),
        "lhc": df["LHCNO"].map(nm).str.upper(),
        "lhc_date": df["LHCDT"],
        "hire": pd.to_numeric(df["HIREAMOUNT"], errors="coerce"),
        "paid": pd.to_numeric(df["TOT_PAID"], errors="coerce"),
        "age": pd.to_numeric(df["BAL_PENDING_DAYS"], errors="coerce"),
        "registration": df["REGNO"].map(
            lambda value: "".join(char for char in nm(value).upper() if char.isalnum())
        ),
        "a": pd.to_numeric(df["LHCAMT"], errors="coerce").fillna(0),
        "p": pd.to_numeric(df["PENDING_BAL"], errors="coerce").fillna(0),
    })
    d["k"] = d["b"] + ">" + d["d"]
    d["route"] = d["b"] + " → " + d["d"]
    return d


def build(d: pd.DataFrame):
    routes = {}
    vendors = {}
    for r in d.itertuples(index=False):
        R = routes.setdefault(r.k, dict(k=r.k, b=r.b, d=r.d, z=r.z, n=0, a=0.0, p=0.0, v={}))
        if r.vehicle_type:
            R.setdefault("vehicle_types", set()).add(r.vehicle_type)
        R["n"] += 1; R["a"] += r.a; R["p"] += r.p
        R["v"][r.v] = R["v"].get(r.v, 0) + 1
        V = vendors.setdefault(r.v, dict(v=r.v, n=0, a=0.0, p=0.0, r={}))
        V["n"] += 1; V["a"] += r.a; V["p"] += r.p
        if r.contact:
            V.setdefault("contacts", set()).add(r.contact)
        V["r"][r.k] = dict(b=r.b, d=r.d, n=V["r"].get(r.k, {}).get("n", 0) + 1)
    return list(routes.values()), list(vendors.values())


def inr(n) -> str:
    return "₹" + f"{round(n):,}"


# ============================================================
# STYLE
# ============================================================

CSS = """
<style>
.vr-h1{font-size:32px;font-weight:800;color:#14232e;margin:0 0 2px}
.vr-sub{color:#5b6b77;margin:0 0 14px;font-size:14px}
.vr-stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin-bottom:14px}
.vr-st{background:#fff;border:1px solid #d9e1e6;border-radius:8px;padding:10px 14px}
.vr-st b{display:block;font-size:26px;line-height:1.1;color:#14232e}
.vr-st span{color:#5b6b77;font-size:13px}
.vr-wrap{overflow-x:auto;background:#fff;border:1px solid #d9e1e6;border-radius:8px}
.vr-wrap table{border-collapse:collapse;width:100%;min-width:760px}
.vr-wrap th{text-align:left;font-weight:600;color:#5b6b77;font-size:13px;padding:10px 12px;
            border-bottom:1px solid #d9e1e6;background:#f2f5f7}
.vr-wrap td{padding:10px 12px;border-bottom:1px solid #d9e1e6;vertical-align:top;font-size:14px}
.vr-n{text-align:right;white-space:nowrap}
.vr-rt{font-weight:600}.vr-rt i{font-style:normal;color:#0b6e8a;margin:0 4px}
.vr-zn{color:#5b6b77;font-size:12px}
.vr-chip{display:inline-block;background:#e3f1f5;color:#0b6e8a;border-radius:5px;padding:2px 8px;
         margin:0 4px 4px 0;font-size:13px;font-weight:500}
.vr-chip em{font-style:normal;opacity:.75;margin-left:4px}
.vr-bd{display:inline-block;background:#fdf0dc;color:#9a4a05;border-radius:5px;padding:1px 7px;
       font-size:12px;font-weight:600;margin-left:6px}
.vr-pd{color:#b42318;font-weight:600}
.vr-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:12px}
.vr-vc{background:#fff;border:1px solid #d9e1e6;border-radius:8px;padding:14px}
.vr-vc h3{margin:0 0 2px;font-size:18px;font-weight:700;color:#14232e}
.vr-vc .m{color:#5b6b77;font-size:13px;margin-bottom:8px}
.vr-vc ul{margin:0;padding-left:18px}.vr-vc li{margin:2px 0;font-size:14px}
.vr-empty{padding:28px;text-align:center;color:#5b6b77;background:#fff;border:1px solid #d9e1e6;border-radius:8px}
:is([data-testid="stMainBlockContainer"], [data-testid="stAppViewContainer"] .main .block-container):has(.st-key-vendor_route_page) {
    width: 100% !important;
    max-width: none !important;
    padding: .4rem .8rem 1rem !important;
}
.st-key-vendor_route_page [data-testid="stVerticalBlock"] {gap:.36rem!important}
.st-key-vendor_route_page [data-testid="stHorizontalBlock"] {gap:.5rem}
.st-key-vendor_route_page [data-testid="stWidgetLabel"] {min-height:0;margin-bottom:2px}
.st-key-vendor_route_page [data-testid="stWidgetLabel"] p {font-size:12px}
.st-key-vendor_route_page [data-baseweb="input"],
.st-key-vendor_route_page [data-baseweb="select"] > div {min-height:34px;font-size:13px}
.st-key-vendor_route_page input {padding-top:5px;padding-bottom:5px}
.st-key-vr_run button {
    min-height:34px;border:0;color:white;
    background:linear-gradient(120deg,#17488d,#087c86);font-weight:650;
}
.st-key-vr_run button:hover {color:white;filter:brightness(1.12)}
.vr-h1 {
    display:flex;align-items:center;gap:9px;padding:7px 11px;
    color:white;font-size:18px;line-height:1.2;margin:0;border-radius:8px;
    background:linear-gradient(118deg,#142c55,#185397 55%,#087b85);
}
.vr-heading-icon,.vr-stat-icon {
    display:grid;place-items:center;width:28px;height:28px;
    background:rgba(255,255,255,.16);border-radius:6px;
}
.vr-stats,.vr-grid {gap:6px}
.vr-stats {margin:0}
.vr-st {
    display:flex;justify-content:space-between;align-items:center;gap:5px;
    padding:6px 9px;border:0;color:white;
    background:linear-gradient(125deg,var(--vr-start),var(--vr-end));
}
.vr-st b {font-size:19px;line-height:1.12;color:white}
.vr-st span {font-size:11px;color:#fff}
.vr-st:nth-child(1) {--vr-start:#193d78;--vr-end:#2367a8}
.vr-st:nth-child(2) {--vr-start:#13526c;--vr-end:#0c7483}
.vr-st:nth-child(3) {--vr-start:#443777;--vr-end:#64519f}
.vr-st:nth-child(4) {--vr-start:#146258;--vr-end:#137b69}
.vr-st:nth-child(5) {--vr-start:#833b30;--vr-end:#a04f35}
.vr-wrap th,.vr-wrap td {padding:4px 7px;font-size:12px;line-height:1.3}
.vr-wrap thead {background:linear-gradient(100deg,#e5edf8,#e1f1f1)}
.vr-wrap th {background:transparent;color:#203d5d}
.vr-wrap tbody tr:nth-child(even) {background:#f7f9fc}
.vr-wrap tbody tr:hover {background:#eef5ff}
.vr-chip {padding:1px 5px;margin:0 3px 2px 0;font-size:11px}
.vr-vc {padding:6px 9px;border-top:2px solid #267e9d}
.vr-vc h3 {font-size:15px}
.vr-vc .m {margin-bottom:3px}
.vr-empty {padding:12px}
.st-key-vendor_route_page [role="tab"] {min-height:34px;height:34px;padding:0 9px}
@media(max-width:1050px) {
    .st-key-vr_primary_filters [data-testid="stHorizontalBlock"] {flex-wrap:wrap}
    .st-key-vr_primary_filters [data-testid="stColumn"] {flex:1 1 140px;min-width:0}
}
@media(max-width:600px) {
    :is([data-testid="stMainBlockContainer"], [data-testid="stAppViewContainer"] .main .block-container):has(.st-key-vendor_route_page) {
        padding:.35rem .45rem .8rem !important;
    }
    .vr-stats {grid-template-columns:repeat(2,minmax(0,1fr))}
}
</style>
"""


# ============================================================
# RENDER
# ============================================================

def render_stats(routes, vendors, d):
    items = [
        (f"{len(routes):,}", "Total routes"),
        (f"{len(vendors):,}", "Total vendors"),
        (f"{len(d):,}", "Total LHC"),
        (f"{sum(1 for r in routes if len(r['v']) > 1):,}", "Multi-vendor routes"),
        (inr(d["p"].sum()), "Pending balance"),
    ]
    icons = ("🛣️", "👥", "📋", "🔀", "₹")
    st.markdown(
        "<div class='vr-stats'>" + "".join(
            f"<div class='vr-st'><div><b>{esc(value)}</b><span>{esc(label)}</span></div>"
            f"<span class='vr-stat-icon' aria-hidden='true'>{icon}</span></div>"
            for (value, label), icon in zip(items, icons)
        ) + "</div>",
        unsafe_allow_html=True,
    )


def render_route_view(fr):
    if not fr:
        st.markdown("<div class='vr-empty'>No routes match the selected filters. "
                    "Try adjusting the filters.</div>", unsafe_allow_html=True)
        return
    rows = []
    for r in fr:
        badge = f"<span class='vr-bd'>{len(r['v'])} vendors</span>" if len(r["v"]) > 1 else ""
        chips = "".join(
            f"<span class='vr-chip'>{esc(v)}<em>×{n}</em></span>" for v, n in r["v"].items()
        )
        pend = f"<td class='vr-n vr-pd'>{inr(r['p'])}</td>" if r["p"] > 0 else "<td class='vr-n'>–</td>"
        vehicle_types = esc(", ".join(sorted(r.get("vehicle_types", ()))) or "–")
        rows.append(
            f"<tr><td><div class='vr-rt'>{esc(r['b'])}<i>→</i>{esc(r['d'])}{badge}</div>"
            f"<div class='vr-zn'>{esc(r['z'])}</div></td><td>{chips}</td><td>{vehicle_types}</td>"
            f"<td class='vr-n'>{r['n']}</td><td class='vr-n'>{inr(r['a'])}</td>{pend}</tr>"
        )
    st.markdown(
        "<div class='vr-wrap'><table><thead><tr><th>Route (branch → destination)</th>"
        "<th>Vendor</th><th>Vehicle Type</th><th class='vr-n'>LHC</th><th class='vr-n'>LHC amount</th>"
        "<th class='vr-n'>Pending</th></tr></thead><tbody>" + "".join(rows) + "</tbody></table></div>",
        unsafe_allow_html=True,
    )


def render_vendor_view(vendors, keys):
    fv = []
    for V in vendors:
        rl = [(k, x) for k, x in V["r"].items() if k in keys]
        if rl:
            fv.append({**V, "rl": rl})
    fv.sort(key=lambda V: (-V["n"], V["v"]))
    if not fv:
        st.markdown("<div class='vr-empty'>No vendors match the selected filters. "
                    "Try adjusting the filters.</div>", unsafe_allow_html=True)
        return
    cards = []
    for V in fv:
        pend = f" · <span class='vr-pd'>pending {inr(V['p'])}</span>" if V["p"] > 0 else ""
        lis = "".join(
            f"<li>{esc(x['b'])} → {esc(x['d'])} <span class='vr-zn'>×{x['n']}</span></li>"
            for _, x in V["rl"]
        )
        cards.append(
            f"<div class='vr-vc'><h3>{esc(V['v'])}</h3>"
            f"<div class='m'>Contact: {esc(', '.join(sorted(V.get('contacts', set()))) or '—')}</div>"
            f"<div class='m'>{len(V['rl'])} route · "
            f"{V['n']} LHC · {inr(V['a'])}{pend}</div><ul>{lis}</ul></div>"
        )
    st.markdown("<div class='vr-grid'>" + "".join(cards) + "</div>", unsafe_allow_html=True)


# ============================================================
# PAGE
# ============================================================

def render_vendor_route_dashboard():
    st.markdown(CSS, unsafe_allow_html=True)
    st.markdown(
        '<div class="vr-h1"><span class="vr-heading-icon" aria-hidden="true">🚚</span>'
        '<strong>Vendor Route</strong></div>',
        unsafe_allow_html=True,
    )

    today = date.today()
    with st.container(key="vr_primary_filters"):
        from_col, to_col, manifest_col, type_col, action = st.columns(
            [1.1, 1.1, 1.4, 1.4, .65],
            gap="small",
            vertical_alignment="bottom",
        )
        from_date = from_col.date_input(
            "From Date", value=today - timedelta(days=7),
            format="DD/MM/YYYY", key="vr_from_date",
        )
        to_date = to_col.date_input(
            "To Date", value=today,
            format="DD/MM/YYYY", key="vr_to_date",
        )
        run = action.button("Run", use_container_width=True, key="vr_run")
        zone_col, circle_col, branch_col = st.columns(3, gap="small")
        dest_zone_col, dest_circle_col, destination_col = st.columns(3, gap="small")

    period = (from_date, to_date)
    if from_date > to_date:
        st.warning("From Date must not be later than To Date.")
        return

    if run:
        try:
            with st.spinner("Loading vendor route data..."):
                st.session_state["vr_raw_with_destination_v2"] = load_vendor_route_data(*period)
                st.session_state["vr_loaded_period"] = tuple(period)
        except Exception as exc:
            st.error("Could not load data from SQL Server.")
            st.exception(exc)
            return

    if st.session_state.get("vr_loaded_period") != period or "vr_raw_with_destination_v2" not in st.session_state:
        st.info("Select the date range and click Run to load data.")
        return

    raw = st.session_state.get("vr_raw_with_destination_v2")
    if raw is None or raw.empty:
        st.warning("No records found for this date range.")
        return

    raw = raw.reset_index(drop=True)
    d = prepare(raw)
    d = filter_multiple(manifest_col, d, "manifest_type", "Manifest Type", "vr_manifest_type")
    d = filter_multiple(type_col, d, "vehicle_type", "Vehicle Type", "vr_vehicle_type")
    d = filter_multiple(zone_col, d, "z", "Origin Zone", "vr_zone_filter")
    d = filter_multiple(circle_col, d, "circle", "Origin Circle", "vr_origin_circle")
    d = filter_multiple(branch_col, d, "b", "Origin Branch", "vr_from_branch")
    d = filter_multiple(dest_zone_col, d, "dest_zone", "Destination Zone", "vr_dest_zone", split=True)
    d = filter_multiple(dest_circle_col, d, "dest_circle", "Destination Circle", "vr_dest_circle", split=True)
    d = filter_multiple(destination_col, d, "d", "Destination Branch", "vr_destination", split=True)

    search_col, multi_col = st.columns([3, 2], gap="small", vertical_alignment="bottom")
    q = search_col.text_input(
        "Search", placeholder="Vendor, branch, or destination",
        label_visibility="collapsed", key="vr_q",
    ).strip().casefold()
    multi_vendor = multi_col.checkbox("Multi-vendor routes only", key="vr_mv")

    routes, _ = build(d)
    matching_routes = {
        route["k"] for route in routes
        if (not multi_vendor or len(route["v"]) > 1)
        and (not q or q in " ".join([route["b"], route["d"], *route["v"]]).casefold())
    }
    d = d.loc[d["k"].isin(matching_routes)]
    routes, vendors = build(d)
    render_stats(routes, vendors, d)

    views = [
        "🛣️ Vendors by Route", "👥 Routes by Vendor", "🚚 Vehicles by Vendor",
        "💰 Rate Comparison", "🔀 Vendor Dependency", "📅 Pending Aging",
        "📋 LHC Details",
    ]
    view = st.radio("View", views, horizontal=True, key="vr_view_insights")
    if view == views[0]:
        render_route_view(sorted(routes, key=lambda route: (route["b"], route["d"])))
    elif view == views[1]:
        render_vendor_view(vendors, matching_routes)
    elif view == views[2]:
        render_vehicle_insight(d)
    elif view == views[6]:
        render_lhc_details(raw.loc[d.index])
    elif view == views[3]:
        render_rate_comparison(d)
    else:
        trips = d.loc[d["lhc"].ne("")].drop_duplicates(
            subset=d.columns.difference(["hire", "contact", "blacklisted"])
        )
        conflicts = trips["lhc"].duplicated(keep=False)
        if conflicts.any():
            st.caption(
                f"Excluded {trips.loc[conflicts, 'lhc'].nunique():,} LHC numbers "
                "with conflicting records from this calculation. They are visible in LHC Details."
            )
        trips = trips.loc[~conflicts]
        if view == views[4]:
            render_vendor_dependency(trips)
        else:
            render_pending_aging(trips)


def filter_multiple(column, data, field, label, key, split=False):
    def tokens(value):
        return {nm(part) for part in value.split(",") if nm(part)}
    options = sorted({part for value in data[field] for part in tokens(value)} if split else set(data[field]) - {""})
    previous = st.session_state.get(key, [])
    if not isinstance(previous, (list, tuple)):
        previous = [previous] if previous else []
    valid = [value for value in previous if value in options]
    if st.session_state.get(key) != valid:
        st.session_state[key] = valid
    column.caption(label)
    with column.popover("All" if not valid else f"{len(valid)} selected", use_container_width=True):
        search = st.text_input("Search options", key=f"{key}_search")
        visible = [v for v in options if search.casefold() in v.casefold()]
        def update_selection(value, widget_key):
            current = set(st.session_state.get(key, []))
            if st.session_state[widget_key]:
                current.add(value)
            else:
                current.discard(value)
            st.session_state[key] = sorted(current)
        def set_selection(values):
            st.session_state[key] = sorted(values)
        c1, c2 = st.columns(2)
        c1.button("Select all", key=f"{key}_all", on_click=set_selection, args=(options,))
        c2.button("Clear all", key=f"{key}_clear", on_click=set_selection, args=([],))
        with st.container(height=240):
            for value in visible:
                widget_key = f"{key}_check_{value}"
                st.session_state[widget_key] = value in valid
                st.checkbox(value, key=widget_key, on_change=update_selection, args=(value, widget_key))
    selected = valid
    if not selected:
        return data
    if split:
        chosen = set(selected)
        return data.loc[data[field].map(lambda value: bool(tokens(value) & chosen))]
    return data.loc[data[field].isin(selected)]


def filter_options(column, data, field, label, key):
    options = sorted(set(data[field]) - {""})
    selected = column.selectbox(
        label, [None, *options],
        format_func=lambda value: "All" if value is None else value,
        key=key,
    )
    return data if selected is None else data.loc[data[field].eq(selected)]


def count_vendor_vehicles(data):
    # Use the vendor code when available so vendors with the same name stay separate.
    vehicles = data.assign(
        vendor_key=[
            ("code", code) if code else ("name", name)
            for code, name in zip(data["vendor_code"], data["v"])
        ],
        registration=data["registration"].replace("", pd.NA),
    )
    return (
        vehicles.groupby("vendor_key", sort=False)
        .agg(
            **{
                "Vendor": ("v", "first"),
                "Vendor Code": ("vendor_code", "first"),
                "Contact Number": ("contact", unique_labels),
                "Blacklisted": ("blacklisted", unique_labels),
                "Unique Vehicles": ("registration", "nunique"),
            }
        )
        .sort_values(["Unique Vehicles", "Vendor"], ascending=[False, True])
        .reset_index(drop=True)
    )


def render_vehicle_insight(data):
    st.caption("Unique vehicle registrations per vendor in the selected LHC records.")
    if data.empty:
        st.info("No vendors match the selected filters.")
        return
    # Count distinct vendors, not LHC rows, for each nonblank contact value.
    contacts = data.loc[data["contact"].ne(""), ["contact", "vendor_code", "v"]].copy()
    contacts["vendor_key"] = [
        ("code", code) if code else ("name", name)
        for code, name in zip(contacts["vendor_code"], contacts["v"])
    ]
    counts = contacts.groupby("contact")["vendor_key"].nunique().to_dict()
    chosen = st.selectbox(
        "Contact Number", [None, *sorted(counts)],
        format_func=lambda value: "All" if value is None else f"{value} ({counts[value]})",
        key="vr_vehicle_contact_filter",
    )
    if chosen is not None:
        data = data.loc[data["contact"].eq(chosen)]
    summary = count_vendor_vehicles(data)
    st.caption("Select a vendor row to view its vehicle numbers, or use the dropdown below.")
    import inspect
    import hashlib
    signature = hashlib.sha256(summary.to_json().encode()).hexdigest()[:16]
    selected = None
    if "on_select" in inspect.signature(st.dataframe).parameters:
        event = st.dataframe(summary, hide_index=True, use_container_width=True,
                             key="vr_vehicle_table_" + signature,
                             on_select="rerun", selection_mode="single-row")
        rows = event.selection.rows
        if rows and rows[0] < len(summary):
            row = summary.iloc[rows[0]]
            selected = (row["Vendor Code"], row["Vendor"])
    else:
        show_insight_table(summary)
    options = list(summary[["Vendor Code", "Vendor"]].itertuples(index=False, name=None))
    fallback = st.selectbox(
        "Vendor vehicle details", [None, *options],
        format_func=lambda key: "Select a vendor" if key is None else
            f"{key[1]} ({key[0]})" if key[0] else (key[1] or "Unknown vendor"),
        key="vr_vehicle_drilldown_" + signature,
    )
    selected = selected or fallback
    if selected is None:
        return
    code, name = selected
    st.markdown("**Vehicle numbers — " + esc(name) + "**")
    vendor = data["vendor_code"].eq(code)
    if not code:
        vendor &= data["v"].eq(name)
    vehicles = data.loc[vendor & data["registration"].ne("")]
    detail = vehicles.groupby("registration").agg(
        **{
            "Vehicle Type": ("vehicle_type", unique_labels),
            "LHC Count": ("lhc", lambda values: values[values.ne("")].nunique()),
            "Routes": ("route", unique_labels),
            "Last LHC Date": ("lhc_date", "max"),
        }
    ).rename_axis("Registration").reset_index()
    show_insight_table(detail.sort_values(["LHC Count", "Registration"], ascending=[False, True]))


def unique_labels(values):
    return ", ".join(sorted(set(values) - {""}))


def show_insight_table(frame, currency=(), percentages=()):
    if frame.empty:
        st.info("No records match the selected filters.")
        return
    config = {
        name: st.column_config.NumberColumn(format="₹%.2f") for name in currency
    }
    config.update({
        name: st.column_config.NumberColumn(format="%.1f%%") for name in percentages
    })
    st.dataframe(frame, hide_index=True, use_container_width=True, column_config=config)


def render_rate_comparison(data):
    st.caption("Rates use Vehicle Hire Cost (HIREAMOUNT) by route and vehicle type.")
    fields = ["lhc", "route", "vehicle_type", "vendor_code", "v", "hire"]
    trips = data.loc[data["lhc"].ne(""), fields].drop_duplicates()
    conflicts = trips["lhc"].duplicated(keep=False)
    if conflicts.any():
        st.caption(
            f"Skipped {trips.loc[conflicts, 'lhc'].nunique():,} LHCs with conflicting rate records."
        )
    eligible = trips.loc[~conflicts & trips["hire"].gt(0) & trips["vehicle_type"].ne("")]
    rated = filter_options(st, eligible, "route", "Compare route", "vr_rate_route")
    rated = filter_options(st, rated, "vehicle_type", "Compare vehicle type", "vr_rate_type")
    comparison = (
        rated
        .groupby(["route", "vehicle_type", "vendor_code", "v"], as_index=False)
        .agg(
            **{
                "LHC Count": ("lhc", "size"),
                "Total Hire": ("hire", "sum"),
                "Average Hire": ("hire", "mean"),
                "Median Hire": ("hire", "median"),
                "Lowest Hire": ("hire", "min"),
                "Highest Hire": ("hire", "max"),
            }
        )
        .rename(columns={"route": "Route", "vehicle_type": "Vehicle Type",
                         "vendor_code": "Vendor Code", "v": "Vendor"})
        .sort_values(["Route", "Vehicle Type", "Median Hire"])
    )
    show_insight_table(comparison, ("Total Hire", "Average Hire", "Median Hire", "Lowest Hire", "Highest Hire"))


def render_vendor_dependency(trips):
    st.caption("Leading vendor share of LHCs by route within the selected filters.")
    counts = trips.groupby(["route", "vendor_code", "v"], as_index=False).agg(
        **{"Vendor LHCs": ("lhc", "size")}
    )
    counts["Vendor"] = [
        f"{name} ({code})" if code else name for name, code in zip(counts["v"], counts["vendor_code"])
    ]
    counts = counts.sort_values(
        ["route", "Vendor LHCs", "Vendor"], ascending=[True, False, True]
    )
    grouped = counts.groupby("route", sort=False)
    leaders = counts.drop_duplicates("route").set_index("route")
    result = pd.DataFrame({
        "Leading Vendor": leaders["Vendor"],
        "Vendor LHCs": leaders["Vendor LHCs"],
        "Route LHCs": grouped["Vendor LHCs"].sum(),
        "Other Vendors": grouped["Vendor"].agg(lambda values: ", ".join(values.iloc[1:])),
    })
    result["Leading Share"] = 100 * result["Vendor LHCs"] / result["Route LHCs"]
    result = result.rename_axis("Route").reset_index()
    show_insight_table(
        result.sort_values(["Leading Share", "Route LHCs"], ascending=False),
        percentages=("Leading Share",),
    )


def render_pending_aging(trips):
    st.caption("Positive pending balances grouped by days since LHC date.")
    open_trips = trips.loc[trips["p"].gt(0)].copy()
    labels = ["0–7", "8–15", "16–30", "31+"]
    open_trips["bucket"] = pd.cut(
        open_trips["age"], [-1, 7, 15, 30, float("inf")], labels=labels
    ).astype(object).fillna("Unknown")
    buckets = [*labels, "Unknown"]
    amounts = open_trips.pivot_table(
        index=["vendor_code", "v"], columns="bucket", values="p",
        aggfunc="sum", fill_value=0,
    ).reindex(columns=buckets, fill_value=0)
    amounts["Total Pending"] = amounts.sum(axis=1)
    result = amounts.sort_values("Total Pending", ascending=False).reset_index()
    result = result.rename(columns={"vendor_code": "Vendor Code", "v": "Vendor"})
    show_insight_table(result, (*buckets, "Total Pending"))


def render_lhc_details(details):
    # Show the SQL result with its original column names, values and row granularity.
    show_insight_table(details)
    if details.empty:
        return
    try:
        workbook = export_lhc_excel(details)
    except ImportError:
        st.info("Excel export requires the openpyxl package.")
        return
    st.download_button(
        "Download LHC Details (Excel)", workbook, "vendor_route_lhc_details.xlsx",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@st.cache_data(ttl=600, show_spinner=False, max_entries=16)
def export_lhc_excel(details):
    from openpyxl import Workbook
    from openpyxl.utils.dataframe import dataframe_to_rows

    workbook = Workbook(write_only=True)
    sheet = workbook.create_sheet("LHC Details")
    sheet.freeze_panes = "A2"
    # Explicit text cells preserve identifiers and prevent spreadsheet formulas.
    from openpyxl.cell import WriteOnlyCell
    safe_details = details.astype(object).where(details.notna(), None)
    for row in dataframe_to_rows(safe_details, index=False, header=True):
        cells = []
        for value in row:
            cell = WriteOnlyCell(sheet, value=value)
            if isinstance(value, str):
                cell.data_type = "s"
            cells.append(cell)
        sheet.append(cells)
    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def show_vendor_route():
    with st.container(key="vendor_route_page"):
        render_vendor_route_dashboard()
