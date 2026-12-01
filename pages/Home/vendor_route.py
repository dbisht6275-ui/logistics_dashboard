from datetime import date, timedelta
from html import escape

import pandas as pd
import streamlit as st
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL


VENDOR_ROUTE_SQL = """
;WITH PAYMENT_DATA AS
(
    SELECT
        PD.LHCNO,
        SUM(CASE
            WHEN PH.MODE = 'J' AND PH.CRLEDCODE = '0000009606'
                AND PH.ADVANCE = 'Y'
            THEN IIF(PBR.COUNTRY = 'NEPAL', PD.PAIDAMOUNT / 1.60, PD.PAIDAMOUNT)
            ELSE 0
        END) AS IOCL_ADV,
        MAX(CASE
            WHEN PH.MODE = 'J' AND PH.CRLEDCODE = '0000009606'
                AND PH.ADVANCE = 'Y'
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
            WHEN PH.MODE = 'J' AND PH.CRLEDCODE NOT IN ('0000009606')
                AND PH.ADVANCE = 'Y'
            THEN IIF(PBR.COUNTRY = 'NEPAL', PD.PAIDAMOUNT / 1.60, PD.PAIDAMOUNT)
            ELSE 0
        END) AS JRNL_ADV,
        MAX(CASE
            WHEN PH.MODE = 'J' AND PH.CRLEDCODE NOT IN ('0000009606')
                AND PH.ADVANCE = 'Y'
            THEN CN.PAYMENTDT
        END) AS JRNL_ADV_DT,
        SUM(CASE
            WHEN PH.MODE = 'J' AND PH.CRLEDCODE = '0000009606'
                AND PH.ADVANCE = 'N'
            THEN IIF(PBR.COUNTRY = 'NEPAL', PD.PAIDAMOUNT / 1.60, PD.PAIDAMOUNT)
            ELSE 0
        END) AS IOCL_BAL,
        MAX(CASE
            WHEN PH.MODE = 'J' AND PH.CRLEDCODE = '0000009606'
                AND PH.ADVANCE = 'N'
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
            WHEN PH.MODE = 'C' AND PH.ADVANCE = 'Y'
            THEN CN.PAYMENTDT
        END) AS CASH_BAL_DT,
        SUM(CASE
            WHEN PH.MODE = 'J' AND PH.CRLEDCODE NOT IN ('0000009606')
                AND PH.ADVANCE = 'N'
            THEN IIF(PBR.COUNTRY = 'NEPAL', PD.PAIDAMOUNT / 1.60, PD.PAIDAMOUNT)
            ELSE 0
        END) AS JRNL_BAL,
        MAX(CASE
            WHEN PH.MODE = 'J' AND PH.CRLEDCODE NOT IN ('0000009606')
                AND PH.ADVANCE = 'N'
            THEN CN.PAYMENTDT
        END) AS JRNL_BAL_DT
    FROM VIEWALLCOMPANIESLHCPAYMENTDETAIL PD
    LEFT JOIN VIEWALLCOMPANIESLHCPAYMENTHEAD PH
        ON PH.ADVICENO = PD.ADVICENO
    LEFT JOIN STATIONMAST PBR
        ON PBR.STNCODE = PH.BRANCHCODE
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
    AG.ISAGENCY, BR.ZONENAME AS ZONE, BR.HUBNAME AS CIRCLE,
    BR.STNNAME AS BRANCH, DST.DESTINATION, LB.LHCNO, LB.LHCDT,
    LHD.LHCTYPE, VM.REGNO, VT.TYPENAME AS VEHICLTYPE,
    LH.PAN, VM.OWNED, LH.PAIDTOVENDCODE, VD.PANNO, VD.GSTNO, VD.VENDNAME,
    (LB.LHCAMOUNT - LH.TDSAMOUNT) AS LHCAMT,
    AR.ARRDT,
    LB.ADVANCE,
    (LB.LHCAMOUNT - LB.ADVANCE - LH.TDSAMOUNT) AS BALANCE,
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
LEFT JOIN VEHICLEMAST VM ON VM.VEHICLECODE = LH.MODECODE
LEFT JOIN VEHICLETYPEMAST VT ON VT.TYPECODE = VM.TYPECODE
LEFT JOIN PAYMENT_DATA P ON P.LHCNO = LB.LHCNO
LEFT JOIN PENDING_DATA PD ON PD.LHCNO = LB.LHCNO
OUTER APPLY
(
    SELECT MAX(A.DT) AS ARRDT
    FROM VIEWALLCOMPANIESVEHICLEARRIVAL A
    WHERE A.LHCNO = LH.LHCNO
) AS AR
WHERE LH.LHCDT >= :from_date
    AND LH.LHCDT < DATEADD(DAY, 1, CAST(:to_date AS date))
    AND (LB.LHCAMOUNT - LH.TDSAMOUNT) > 0
    AND LB.CANCEL <> 'Y';
"""


CSS = """
<style>
.st-key-vendor_route_page [data-testid="stVerticalBlock"] {gap: .45rem}
.st-key-vendor_route_page [data-testid="stHorizontalBlock"] {gap: .5rem}
.vr-title {font-size:24px;font-weight:800;line-height:1.2;margin:0;color:#14232e}
.vr-stats {display:grid;grid-template-columns:repeat(auto-fit,minmax(112px,1fr));gap:6px}
.vr-stat,.vr-card,.vr-table {background:#fff;border:1px solid #d9e1e6;border-radius:6px}
.vr-stat,.vr-card {padding:6px 9px}
.vr-stat strong {display:block;font-size:20px;line-height:1.15;color:#14232e}
.vr-stat span,.vr-meta {font-size:11px;color:#5b6b77}
.vr-table {overflow-x:auto}
.vr-table table {border-collapse:collapse;width:100%;min-width:650px}
.vr-table th,.vr-table td {
    padding:5px 8px;border-bottom:1px solid #e4e9ee;font-size:12px;vertical-align:top
}
.vr-table th {text-align:left;background:#f2f5f7;color:#344454}
.vr-table tbody tr:last-child td {border-bottom:0}
.vr-table .vr-number {text-align:right;white-space:nowrap}
.vr-pending {color:#b42318;font-weight:600}
.vr-chip {
    display:inline-block;padding:1px 5px;margin:0 3px 2px 0;
    border-radius:4px;background:#e3f1f5;color:#0b5268;font-size:11px
}
.vr-cards {display:grid;grid-template-columns:repeat(auto-fit,minmax(245px,1fr));gap:6px}
.vr-card h3 {font-size:15px;margin:0 0 2px;padding:0;line-height:1.25;color:#14232e}
.vr-card ul {margin:3px 0 0;padding-left:16px}
.vr-card li {font-size:12px;margin:0;color:#344454}
</style>
"""


@st.cache_resource(show_spinner=False)
def get_vendor_route_engine():
    connection_url = URL.create(
        "mssql+pymssql",
        username=st.secrets["DB_USER"],
        password=st.secrets["DB_PASSWORD"],
        host=st.secrets["DB_SERVER"],
        port=int(st.secrets["DB_PORT"]),
        database=st.secrets["DB_NAME"],
    )
    return create_engine(
        connection_url,
        pool_pre_ping=True,
        pool_recycle=1800,
        pool_size=2,
        max_overflow=1,
    )


@st.cache_data(ttl=600, show_spinner=False)
def load_vendor_route_data(from_date, to_date) -> pd.DataFrame:
    with get_vendor_route_engine().connect() as connection:
        return pd.read_sql_query(
            text(VENDOR_ROUTE_SQL),
            connection,
            params={"from_date": from_date, "to_date": to_date},
        )


def normalize_name(value):
    if pd.isna(value):
        return ""
    return " ".join(str(value).split())


def clean_destination(value):
    destinations = (
        normalize_name(part) for part in normalize_name(value).split(",")
    )
    return ", ".join(dict.fromkeys(part for part in destinations if part))


def prepare_data(raw):
    return pd.DataFrame({
        "zone": raw["ZONE"].map(normalize_name),
        "branch": raw["BRANCH"].map(normalize_name),
        "destination": raw["DESTINATION"].map(clean_destination),
        "vendor": raw["VENDNAME"].map(normalize_name),
        "vehicle_type": raw["VEHICLTYPE"].map(normalize_name),
        "amount": pd.to_numeric(raw["LHCAMT"], errors="coerce").fillna(0),
        "pending": pd.to_numeric(raw["PENDING_BAL"], errors="coerce").fillna(0),
    })


def build_routes(data):
    routes = {}
    for row in data.itertuples(index=False):
        route_key = (row.branch, row.destination)
        route = routes.setdefault(route_key, {
            "branch": row.branch,
            "destination": row.destination,
            "zone": row.zone,
            "count": 0,
            "amount": 0,
            "pending": 0,
            "vendors": {},
            "vehicle_types": set(),
        })
        route["count"] += 1
        route["amount"] += row.amount
        route["pending"] += row.pending
        route["vendors"][row.vendor] = route["vendors"].get(row.vendor, 0) + 1
        if row.vehicle_type:
            route["vehicle_types"].add(row.vehicle_type)
    return routes


def format_amount(amount):
    return f"₹{amount:,.0f}"


def render_stats(data, routes):
    stats = [
        ("Total routes", f"{len(routes):,}"),
        ("Total vendors", f"{data['vendor'].nunique():,}"),
        ("Total LHC", f"{len(data):,}"),
        ("Multi-vendor routes", f"{sum(len(route['vendors']) > 1 for route in routes.values()):,}"),
        ("Pending balance", format_amount(data["pending"].sum())),
    ]
    cards = "".join(
        f'<div class="vr-stat"><strong>{escape(value)}</strong>'
        f'<span>{escape(label)}</span></div>'
        for label, value in stats
    )
    st.markdown(f'<div class="vr-stats">{cards}</div>', unsafe_allow_html=True)


def render_route_view(routes):
    rows = []
    for route in routes:
        branch = escape(route["branch"])
        destination = escape(route["destination"])
        zone = escape(route["zone"])
        vehicle_types = escape(", ".join(sorted(route["vehicle_types"])) or "–")
        vendors = "".join(
            f'<span class="vr-chip">{escape(vendor or "–")} ×{count:,}</span>'
            for vendor, count in route["vendors"].items()
        )
        pending = (
            format_amount(route["pending"]) if route["pending"] > 0 else "–"
        )
        rows.append(
            f'<tr><td><strong>{branch} → {destination}</strong>'
            f'<div class="vr-meta">{zone}</div></td>'
            f'<td>{vendors}</td><td>{vehicle_types}</td>'
            f'<td class="vr-number">{route["count"]:,}</td>'
            f'<td class="vr-number">{format_amount(route["amount"])}</td>'
            f'<td class="vr-number vr-pending">{pending}</td></tr>'
        )

    st.markdown(
        '<div class="vr-table"><table><thead><tr>'
        '<th>Route</th><th>Vendor</th><th>Vehicle Type</th>'
        '<th class="vr-number">LHC</th><th class="vr-number">LHC amount</th>'
        '<th class="vr-number">Pending</th>'
        '</tr></thead><tbody>' + "".join(rows) + '</tbody></table></div>',
        unsafe_allow_html=True,
    )


def render_vendor_view(data, route_keys):
    vendors = {}
    for row in data.itertuples(index=False):
        route_key = (row.branch, row.destination)
        vendor = vendors.setdefault(row.vendor, {
            "count": 0,
            "amount": 0,
            "pending": 0,
            "routes": {},
        })
        vendor["count"] += 1
        vendor["amount"] += row.amount
        vendor["pending"] += row.pending

        if route_key in route_keys:
            route = vendor["routes"].setdefault(
                route_key, {"count": 0, "vehicle_types": set()}
            )
            route["count"] += 1
            if row.vehicle_type:
                route["vehicle_types"].add(row.vehicle_type)

    cards = []
    for name, vendor in sorted(
        vendors.items(), key=lambda item: (-item[1]["count"], item[0])
    ):
        if not vendor["routes"]:
            continue

        items = []
        for (branch, destination), route in sorted(vendor["routes"].items()):
            vehicle_types = ", ".join(sorted(route["vehicle_types"]))
            detail = f"×{route['count']:,}"
            if vehicle_types:
                detail += f" · {vehicle_types}"
            items.append(
                f"<li>{escape(branch)} → {escape(destination)} "
                f'<span class="vr-meta">{escape(detail)}</span></li>'
            )

        meta = (
            f'{len(vendor["routes"])} routes · {vendor["count"]:,} LHC · '
            f'{format_amount(vendor["amount"])}'
        )
        if vendor["pending"] > 0:
            meta += f' · Pending {format_amount(vendor["pending"])}'

        cards.append(
            f'<div class="vr-card"><h3>{escape(name or "–")}</h3>'
            f'<div class="vr-meta">{escape(meta)}</div>'
            f'<ul>{"".join(items)}</ul></div>'
        )

    st.markdown(
        f'<div class="vr-cards">{"".join(cards)}</div>',
        unsafe_allow_html=True,
    )


def render_vendor_route_dashboard():
    st.markdown(CSS, unsafe_allow_html=True)
    st.markdown('<h2 class="vr-title">Vendor Route</h2>', unsafe_allow_html=True)

    today = date.today()
    dates, action = st.columns([4, 1], gap="small", vertical_alignment="bottom")
    period = dates.date_input(
        "LHC date range",
        value=(today - timedelta(days=7), today),
        format="DD/MM/YYYY",
        key="vr_period",
    )
    run = action.button("Run", key="vr_run", use_container_width=True)

    if not isinstance(period, (tuple, list)) or len(period) != 2:
        st.info("From aur To dono dates select karein.")
        return

    if (
        run
        or "vr_raw" not in st.session_state
        or st.session_state.get("vr_loaded_period") != tuple(period)
    ):
        try:
            with st.spinner("Data load ho raha hai..."):
                st.session_state["vr_raw"] = load_vendor_route_data(*period)
                st.session_state["vr_loaded_period"] = tuple(period)
        except Exception as exc:
            st.error("SQL Server se data load nahi ho paya.")
            st.exception(exc)
            return

    raw = st.session_state["vr_raw"]
    if raw.empty:
        st.warning("Is date range mein koi data nahi mila.")
        return

    data = prepare_data(raw)
    search_col, zone_col, type_col, view_col = st.columns(
        [2.2, 1.3, 1.5, 2.1], gap="small", vertical_alignment="bottom"
    )
    search = search_col.text_input(
        "Search", placeholder="Vendor, branch or destination", key="vr_q"
    ).strip().casefold()
    zone = zone_col.selectbox(
        "Zone",
        [None, *sorted(set(data["zone"]) - {""})],
        format_func=lambda value: "All zones" if value is None else value,
        key="vr_zone_filter",
    )
    vehicle_type = type_col.selectbox(
        "Vehicle Type",
        [None, *sorted(set(data["vehicle_type"]) - {""})],
        format_func=lambda value: "All types" if value is None else value,
        key="vr_vehicle_type",
    )
    view = view_col.radio(
        "View", ["Route se vendor", "Vendor ke routes"],
        horizontal=True, key="vr_view",
    )
    multi_vendor = st.checkbox("Sirf multi-vendor routes", key="vr_mv")

    if vehicle_type is not None:
        data = data.loc[data["vehicle_type"].eq(vehicle_type)]

    routes = build_routes(data)
    render_stats(data, routes)

    visible_routes = {}
    for key, route in sorted(routes.items()):
        if zone is not None and route["zone"] != zone:
            continue
        if multi_vendor and len(route["vendors"]) < 2:
            continue
        searchable = " ".join([
            route["branch"], route["destination"], *route["vendors"]
        ]).casefold()
        if search and search not in searchable:
            continue
        visible_routes[key] = route

    if not visible_routes:
        st.info("Is filter mein koi route nahi mila.")
    elif view == "Route se vendor":
        render_route_view(visible_routes.values())
    else:
        render_vendor_view(data, visible_routes.keys())


def show_vendor_route():
    with st.container(key="vendor_route_page"):
        render_vendor_route_dashboard()
