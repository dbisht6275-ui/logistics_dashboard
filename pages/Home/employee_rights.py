"""Streamlit page module for pages/Home/employee_rights.py."""

import logging

import pandas as pd
import streamlit as st
from sqlalchemy import text

from services.database import get_engine

logger = logging.getLogger(__name__)
MENU_LABEL = "🔐 Employee ERP Rights"
_RESULT_KEY = "_employee_erp_rights_result"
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
_EMPLOYEE_FILTERS = ("Assigned Role", "Menu Type", *_PERMISSION_COLUMNS.values())

_EMPLOYEE_QUERY = text("""
SELECT RR.ROLENAME AS [Matched Role], U.USERGROUPCODE AS [User Group],
       BR.STNNAME AS [Employee Branch], U.EMPLOYEEID AS [Employee ID],
       EMP.EMPNAME AS [Employee Name], DPT.DEPTNAME AS [Department Name],
       U.USERCODE AS [ERP User Code], U.USERNAME AS [ERP Username],
       U.ROLECODE AS [Assigned Role Code], URR.ROLENAME AS [Assigned Role], VR.*
FROM VIEWRIGHTS AS VR
INNER JOIN USERMAST AS U ON U.USERCODE = VR.ROLE_USER_CODE
LEFT JOIN ROLEMAST AS RR ON RR.ROLECODE = VR.ROLE_USER_CODE
LEFT JOIN ROLEMAST AS URR ON URR.ROLECODE = U.ROLECODE
LEFT JOIN EMPLOYEEMAST AS EMP ON EMP.EMPLOYEEID = U.EMPLOYEEID
LEFT JOIN DEPARTMENTMAST AS DPT ON DPT.DEPTID = EMP.DEPTID
LEFT JOIN STATIONMAST AS BR ON BR.STNCODE = U.BRANCHCODE
WHERE U.ROLECODE <> 'R373'
  AND (:employee_id = '' OR CONVERT(NVARCHAR(50), U.EMPLOYEEID) = :employee_id)
  AND (:employee_name = '' OR CHARINDEX(UPPER(:employee_name), UPPER(EMP.EMPNAME)) > 0)
ORDER BY EMP.EMPNAME, U.USERCODE, VR.MODULENAME, VR.MENUNAME
""")

_UNASSIGNED_QUERY = text("""
WITH MenuRights AS (
    SELECT VR.MENUCODE,
           MAX(VR.MODULENAME) AS MODULENAME,
           MAX(VR.MENUNAME) AS MENUNAME,
           MAX(VR.MENUTYPE) AS MENUTYPE,
           MAX(CASE
               WHEN NULLIF(LTRIM(RTRIM(VR.ROLE_USER_CODE)), '') IS NOT NULL
                AND (
                    COALESCE(VR.RIGHTS, '') LIKE '%[^0 ]%'
                    OR COALESCE(VR.ADDREC, 0) <> 0
                    OR COALESCE(VR.UPDATEREC, 0) <> 0
                    OR COALESCE(VR.DELETEREC, 0) <> 0
                    OR COALESCE(VR.CANCELREC, 0) <> 0
                    OR COALESCE(VR.PRINTREC, 0) <> 0
                ) THEN 1 ELSE 0 END) AS HasRights
    FROM VIEWRIGHTS AS VR
    WHERE NULLIF(LTRIM(RTRIM(VR.MENUCODE)), '') IS NOT NULL
    GROUP BY VR.MENUCODE
)
SELECT MENUCODE, MODULENAME, MENUNAME, MENUTYPE
FROM MenuRights
WHERE HasRights = 0
ORDER BY MODULENAME, MENUNAME, MENUCODE
""")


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
        if name not in data:
            continue
        if name in _PERMISSION_COLUMNS.values():
            values = pd.to_numeric(data[name], errors="coerce").fillna(0)
            labels = values.ne(0).map({True: "Yes", False: "No"})
            options = ["Yes", "No"]
        else:
            labels = data[name].fillna("").astype(str).str.strip().replace("", "(Blank)")
            options = sorted(labels.unique(), key=str.casefold)

        with layout[index % len(layout)]:
            selected = st.multiselect(
                name, options, key=f"{_RESULT_KEY}:{report}:{name}"
            )
        if selected:
            visible = visible.loc[labels.isin(selected)]
    return visible


def show_employee_rights():
    """Render the employee ERP rights report inside the authenticated app."""
    role = str(st.session_state.get("role", "")).strip().lower()
    if not st.session_state.get("logged_in") or role != "admin":
        st.error("This report is available to administrators only.")
        return

    st.title("Employee ERP Rights")
    report = st.radio(
        "Report", (_EMPLOYEE_REPORT, _UNASSIGNED_REPORT), horizontal=True,
        key="employee_erp_rights_report_type",
    )
    by_employee = report == _EMPLOYEE_REPORT
    with st.form(f"employee_erp_rights_search:{report}"):
        if by_employee:
            id_col, name_col = st.columns(2)
            employee_id = id_col.text_input("Employee ID", max_chars=50).strip()
            employee_name = name_col.text_input("Employee Name", max_chars=150).strip()
        else:
            st.caption("Menus in VIEWRIGHTS with no permission granted to any user or role.")
        submitted = st.form_submit_button("Run Report", type="primary")

    result_key = f"{_RESULT_KEY}:{report}"
    if submitted:
        st.session_state.pop(result_key, None)
        if by_employee and not (employee_id or employee_name):
            st.warning("Enter an Employee ID or Employee Name.")
            return

        query = _EMPLOYEE_QUERY if by_employee else _UNASSIGNED_QUERY
        params = {"employee_id": employee_id, "employee_name": employee_name} if by_employee else {}
        try:
            with st.spinner("Loading ERP rights…"), get_engine().connect() as connection:
                data = _prepare_grid(pd.read_sql_query(query, connection, params=params))
        except Exception:
            logger.exception("Failed to load %s", report)
            st.error("Unable to load the report. Check the application logs for details.")
            return

        filters = _EMPLOYEE_FILTERS if by_employee else ("Menu Type",)
        for name in filters:
            st.session_state.pop(f"{result_key}:{name}", None)
        st.session_state[result_key] = data

    data = st.session_state.get(result_key)
    if data is None:
        return
    if data.empty:
        st.info("No matching records found.")
        return

    filters = _EMPLOYEE_FILTERS if by_employee else ("Menu Type",)
    visible = _filter_grid(data, filters, report)

    if by_employee:
        rows, accounts, roles = st.columns(3)
        rows.metric("Rights rows", f"{len(visible):,} / {len(data):,}")
        accounts.metric("ERP user codes", visible["ERP User Code"].nunique())
        roles.metric("Assigned roles", visible["Assigned Role Code"].nunique())
    else:
        st.metric("Menus without rights", f"{len(visible):,} / {len(data):,}")

    if visible.empty:
        st.info("No records match the selected filters.")
        return
    st.dataframe(visible, use_container_width=True, hide_index=True)
