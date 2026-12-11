"""Streamlit page module for pages/Home/employee_rights.py."""

import logging
from html import escape

import pandas as pd
import streamlit as st
from sqlalchemy import text

from services.database import get_engine

logger = logging.getLogger(__name__)
MENU_LABEL = "🔐 Employee ERP Rights"
_RESULT_KEY = "_employee_erp_rights_result_v5"
_EMPLOYEE_REPORT = "Employee Rights"
_UNASSIGNED_REPORT = "Menus Without Rights"

_PERMISSION_COLUMNS = {
    "addrec": "Add",
    "updaterec": "Update",
    "deleterec": "Delete",
    "cancelrec": "Cancel",
    "printrec": "View",
}
_MENU_COLUMNS = {
    "menucode": "Menu Code",
    "modulename": "Module",
    "menuname": "Menu Name",
    "menutype": "Menu Type",
    "rights": "Rights",
    "role_user_code": "Rights User Code",
}
_MENU_FILTERS = ("Module", "Menu Type", "Menu Name")
_EMPLOYEE_FILTERS = (
    "Employee", "Assigned Role", "Employee Branch", "Department Name", "Resigned",
    *_MENU_FILTERS, "Rights Source", "Rights Status",
    *_PERMISSION_COLUMNS.values(),
)
_GRANTED = """(
    COALESCE(VR.RIGHTS, '') LIKE '%[^0 ]%'
    OR COALESCE(VR.ADDREC, 0) <> 0 OR COALESCE(VR.UPDATEREC, 0) <> 0
    OR COALESCE(VR.DELETEREC, 0) <> 0 OR COALESCE(VR.CANCELREC, 0) <> 0
    OR COALESCE(VR.PRINTREC, 0) <> 0
)"""

_USER_RIGHTS_JOIN = """LEFT JOIN USERMAST AS U
    ON (U.USERCODE = VR.ROLE_USER_CODE OR U.ROLECODE = RR.ROLECODE)
   AND (U.ROLECODE IS NULL OR U.ROLECODE <> 'R373')"""
_CREATE_RIGHTS_ACCOUNTS = text("""
SELECT M.RIGHTS_CODE, M.USERCODE, M.USERNAME, M.USERGROUPCODE,
       M.ROLECODE, M.EMPLOYEEID, M.BRANCHCODE, M.EXPIRED
INTO #EmployeeRightsAccounts
FROM (
    SELECT U.USERCODE AS RIGHTS_CODE, U.USERCODE, U.USERNAME, U.USERGROUPCODE,
           U.ROLECODE, U.EMPLOYEEID, U.BRANCHCODE, U.EXPIRED
    FROM USERMAST AS U
    WHERE U.ROLECODE IS NULL OR U.ROLECODE <> 'R373'

    UNION ALL

    SELECT U.ROLECODE, U.USERCODE, U.USERNAME, U.USERGROUPCODE,
           U.ROLECODE, U.EMPLOYEEID, U.BRANCHCODE, U.EXPIRED
    FROM USERMAST AS U
    WHERE U.ROLECODE <> 'R373'
      AND (U.USERCODE IS NULL OR U.ROLECODE <> U.USERCODE)
      AND EXISTS (SELECT 1 FROM ROLEMAST AS R WHERE R.ROLECODE = U.ROLECODE)
) AS M
""")
_INDEX_RIGHTS_ACCOUNTS = text("""
CREATE CLUSTERED INDEX IX_EmployeeRightsAccounts_RightsCode
ON #EmployeeRightsAccounts (RIGHTS_CODE)
""")
_DROP_RIGHTS_ACCOUNTS = text("DROP TABLE IF EXISTS #EmployeeRightsAccounts")

_EMPLOYEE_SQL = f"""
SELECT CASE WHEN VR.ROLE_USER_CODE = U.USERCODE THEN 'Direct User'
            WHEN RR.ROLECODE IS NOT NULL THEN 'Role'
            ELSE 'Unlinked' END AS [Rights Source],
       U.USERGROUPCODE AS [User Group],
       BR.STNNAME AS [Employee Branch], U.EMPLOYEEID AS [Employee ID],
       EMP.EMPNAME AS [Employee Name], CONVERT(CHAR(10), EMP.RESIGNDT, 105) AS [Resign Date],
       DPT.DEPTNAME AS [Department Name],
       U.USERCODE AS [ERP User Code], U.USERNAME AS [ERP Username],
       LastLog.LOGINDATE AS [Last Login Date],
       DATEDIFF(DAY, LastLog.LOGINDATE, GETDATE()) AS [Days Since Login],
       CASE WHEN U.USERCODE IS NULL THEN NULL
            WHEN EMP.RESIGNDT IS NOT NULL THEN 'INACTIVE (Resigned)'
            WHEN LOWER(U.EXPIRED) = 'y' THEN 'INACTIVE (Login Expired)'
            ELSE 'ACTIVE' END AS [User Status],
       COALESCE(RR.ROLECODE, U.ROLECODE) AS [Assigned Role Code],
       COALESCE(RR.ROLENAME, URR.ROLENAME) AS [Assigned Role],
       CASE WHEN {_GRANTED} THEN 'Granted' ELSE 'No rights' END AS [Rights Status], VR.*
FROM VIEWRIGHTS AS VR
LEFT JOIN ROLEMAST AS RR ON RR.ROLECODE = VR.ROLE_USER_CODE
{_USER_RIGHTS_JOIN}
LEFT JOIN ROLEMAST AS URR ON URR.ROLECODE = U.ROLECODE
LEFT JOIN EMPLOYEEMAST AS EMP ON EMP.EMPLOYEEID = U.EMPLOYEEID
LEFT JOIN DEPARTMENTMAST AS DPT ON DPT.DEPTID = EMP.DEPTID
LEFT JOIN STATIONMAST AS BR ON BR.STNCODE = U.BRANCHCODE
LEFT JOIN (
    SELECT S.USERCODE, MAX(S.LOGINDATE) AS LOGINDATE
    FROM SESSIONS AS S
    GROUP BY S.USERCODE
) AS LastLog ON LastLog.USERCODE = U.USERCODE
WHERE (:granted_only = 0 OR (COALESCE(CONVERT(INT, VR.ADDREC), 0) + COALESCE(CONVERT(INT, VR.UPDATEREC), 0)
    + COALESCE(CONVERT(INT, VR.CANCELREC), 0) + COALESCE(CONVERT(INT, VR.DELETEREC), 0)
    + COALESCE(CONVERT(INT, VR.PRINTREC), 0) > 0))
  AND (:employee_id = '' OR CONVERT(NVARCHAR(50), U.EMPLOYEEID) = :employee_id)
  AND (:employee_name = '' OR CHARINDEX(UPPER(:employee_name), UPPER(EMP.EMPNAME)) > 0)
ORDER BY EMP.EMPNAME, U.USERCODE, VR.MODULENAME, VR.MENUNAME
"""
_EMPLOYEE_QUERY = text(_EMPLOYEE_SQL)
_ALL_EMPLOYEES_QUERY = text(_EMPLOYEE_SQL.replace(
    _USER_RIGHTS_JOIN,
    "LEFT JOIN #EmployeeRightsAccounts AS U ON U.RIGHTS_CODE = VR.ROLE_USER_CODE",
))

_UNASSIGNED_QUERY = text(f"""
WITH MenuRights AS (
    SELECT VR.MENUCODE,
           MAX(VR.MODULENAME) AS MODULENAME,
           MAX(VR.MENUNAME) AS MENUNAME,
           MAX(VR.MENUTYPE) AS MENUTYPE,
           MAX(CASE
               WHEN NULLIF(LTRIM(RTRIM(VR.ROLE_USER_CODE)), '') IS NOT NULL
                AND {_GRANTED} THEN 1 ELSE 0 END) AS HasRights
    FROM VIEWRIGHTS AS VR
    WHERE NULLIF(LTRIM(RTRIM(VR.MENUCODE)), '') IS NOT NULL
    GROUP BY VR.MENUCODE
)
SELECT MENUCODE, MODULENAME, MENUNAME, MENUTYPE
FROM MenuRights
WHERE HasRights = 0
ORDER BY MODULENAME, MENUNAME, MENUCODE
""")


def _load_all_employee_rights(connection, params):
    connection.execute(_CREATE_RIGHTS_ACCOUNTS)
    try:
        connection.execute(_INDEX_RIGHTS_ACCOUNTS)
        return pd.read_sql_query(_ALL_EMPLOYEES_QUERY, connection, params=params)
    finally:
        connection.execute(_DROP_RIGHTS_ACCOUNTS)


def _prepare_grid(data):
    hidden = {"dataid", "editdays"}
    rename = {**_MENU_COLUMNS, **_PERMISSION_COLUMNS}
    return data.drop(columns=[name for name in data if name.lower() in hidden]).rename(
        columns=lambda name: rename.get(name.lower(), name)
    )


def _filter_grid(data, filters, report):
    visible = data
    layout = st.columns(3)
    for index, name in enumerate(filters):
        if name not in ("Employee", "Resigned") and name not in data:
            continue
        if name == "Employee":
            ids = data["Employee ID"].astype("string").fillna("").str.strip()
            names = data["Employee Name"].astype("string").fillna("").str.strip()
            labels = (names + " (" + ids + ")").where(names.ne("") & ids.ne(""), names + ids)
            labels = labels.replace("", "(No employee)")
            options = sorted(labels.unique(), key=str.casefold)
        elif name == "Resigned":
            labels = data["Resign Date"].notna().map({True: "Y", False: "N"})
            options = ["Y", "N"]
        elif name in _PERMISSION_COLUMNS.values():
            values = pd.to_numeric(data[name], errors="coerce").fillna(0)
            labels = values.ne(0).map({True: "Yes", False: "No"})
            options = ["Yes", "No"]
        else:
            labels = data[name].astype("string").fillna("").str.strip().replace("", "(Blank)")
            options = sorted(labels.unique(), key=str.casefold)

        with layout[index % len(layout)]:
            selected = st.multiselect(
                name, options, key=f"{_RESULT_KEY}:{report}:{name}"
            )
        if selected:
            visible = visible.loc[labels.isin(selected)]
    return visible


def _clear_filters(result_key, filters):
    for name in filters:
        st.session_state.pop(f"{result_key}:{name}", None)


def _csv_bytes(data):
    # Prefix formula-like text values so spreadsheets open them as text.
    export = data.copy()
    for name in export.select_dtypes(include=["object", "string"]).columns:
        export[name] = export[name].map(
            lambda value: "'" + value
            if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@"))
            else value
        )
    return export.to_csv(index=False).encode("utf-8-sig")


def _colored_counts(labels, group):
    palette = (
        ("#173f86", "#e8f0ff"),
        ("#086353", "#e2f7ef"),
        ("#63338b", "#f2e9fc"),
        ("#853a09", "#fff0de"),
        ("#8d2e54", "#fce8f0"),
        ("#15576f", "#e0f5fa"),
    )
    badges = []
    for index, label in enumerate(labels):
        foreground, background = palette[index % len(palette)]
        badges.append(
            f'<strong style="color:{foreground};background:{background};'
            'font-weight:700;padding:.2rem .55rem;border-radius:.35rem;'
            f'white-space:nowrap">{escape(label)}</strong>'
        )
    st.markdown(
        f'<div role="group" aria-label="{escape(group)}" '
        'style="display:flex;flex-wrap:wrap;gap:.35rem;font-size:.85rem">'
        + "".join(badges) + "</div>",
        unsafe_allow_html=True,
    )


def show_employee_rights():
    """Render the employee ERP rights report inside the authenticated app."""
    role = str(st.session_state.get("role", "")).strip().lower()
    if not st.session_state.get("logged_in") or role != "admin":
        st.error("This report is available to administrators only.")
        return

    st.markdown("""
    <style>
    [data-testid="stMainBlockContainer"]:has(.erp-rights-heading),
    .block-container:has(.erp-rights-heading) {
        padding-top: 2.5rem !important;
    }
    .st-key-erp_rights_controls [data-testid="stVerticalBlock"] {
        gap: .5rem;
    }
    .erp-rights-heading {
        display: flex;
        align-items: center;
        min-height: 2.5rem;
        margin: 0;
        padding: .35rem .85rem;
        border-left: 4px solid #47bccc;
        border-radius: .45rem;
        background: linear-gradient(105deg, #112b4d, #174767);
        color: #fff;
        font-size: 1.08rem;
        font-weight: 700;
        line-height: 1.3;
    }
    </style>
    """, unsafe_allow_html=True)

    with st.container(key="erp_rights_controls"):
        heading, selector = st.columns([3, 1], vertical_alignment="center")
        with heading:
            st.markdown(
                '<h1 class="erp-rights-heading" style="color:#fff;font-size:1.08rem;'
                'padding:.35rem .85rem">Employee ERP Rights</h1>',
                unsafe_allow_html=True,
            )
        with selector:
            report = st.selectbox(
                "Report", (_EMPLOYEE_REPORT, _UNASSIGNED_REPORT),
                key="employee_erp_rights_report_type", label_visibility="collapsed",
            )

        by_employee = report == _EMPLOYEE_REPORT
        filters = _EMPLOYEE_FILTERS if by_employee else _MENU_FILTERS
        result_key = f"{_RESULT_KEY}:{report}"
        employee_id = employee_name = ""
        search_employees = False
        if by_employee:
            scope_col, form_col = st.columns([1, 4], vertical_alignment="bottom")
            search_employees = scope_col.selectbox(
                "Employee scope", ("Search employees", "All employees"),
                key="employee_erp_rights_scope",
            ) == "Search employees"
        else:
            form_col = st.container()

        with form_col, st.form(f"employee_erp_rights_search:{report}", border=False):
            if by_employee:
                widths = [1, 2, 1.3, 1] if search_employees else [2, 1]
                fields = st.columns(widths, vertical_alignment="bottom")
                if search_employees:
                    employee_id = fields[0].text_input("Employee ID", max_chars=50).strip()
                    employee_name = fields[1].text_input("Employee Name", max_chars=150).strip()
                rights_scope = fields[-2].selectbox(
                    "Rights rows", ("Granted only", "All records"),
                    index=0 if search_employees else 1,
                    key=f"employee_rights_row_scope:{search_employees}",
                )
                with fields[-1]:
                    submitted = st.form_submit_button("Run Report", type="primary")
            else:
                submitted = st.form_submit_button("Run Report", type="primary")

    if submitted:
        st.session_state.pop(result_key, None)
        if search_employees and not (employee_id or employee_name):
            st.warning("Enter an Employee ID or Employee Name, or select All employees.")
            return

        query = _EMPLOYEE_QUERY if by_employee else _UNASSIGNED_QUERY
        params = {}
        if by_employee:
            params = {
                "employee_id": employee_id,
                "employee_name": employee_name,
                "granted_only": int(rights_scope == "Granted only"),
            }
        try:
            with st.spinner("Loading ERP rights…"), get_engine().connect() as connection:
                if by_employee and not search_employees:
                    rows = _load_all_employee_rights(connection, params)
                else:
                    rows = pd.read_sql_query(query, connection, params=params)
                data = _prepare_grid(rows)
        except Exception:
            logger.exception("Failed to load %s", report)
            st.error("Unable to load the report. Check the application logs for details.")
            return

        _clear_filters(result_key, filters)
        st.session_state[result_key] = data

    data = st.session_state.get(result_key)
    if data is None:
        return
    if data.empty:
        st.info("No matching records found.")
        return

    with st.expander("Filter results", expanded=False):
        visible = _filter_grid(data, filters, report)
        st.button("Clear filters", key=f"{result_key}:clear",
                  on_click=_clear_filters, args=(result_key, filters))

    summary = [f"{len(visible):,} of {len(data):,} rows"]
    if by_employee:
        summary.extend([
            f"{visible['Employee ID'].nunique():,} employees",
            f"{visible['ERP User Code'].nunique():,} ERP user codes",
        ])
    _colored_counts(summary, "Result summary")
    if not visible.empty and "Menu Type" in visible:
        menu_types = visible["Menu Type"].astype("string").fillna("").str.strip()
        counts = menu_types.str.upper().replace("", "(Blank)").value_counts()
        _colored_counts(
            [f"{menu_type} {count:,}" for menu_type, count in counts.items()],
            "Menu type counts",
        )

    if visible.empty:
        st.info("No records match the selected filters.")
        return
    st.download_button(
        "Download filtered rows (CSV)", _csv_bytes(visible),
        file_name="employee_rights.csv" if by_employee else "menus_without_rights.csv",
        mime="text/csv", key=f"{result_key}:download",
    )
    st.dataframe(visible, use_container_width=True, hide_index=True)
