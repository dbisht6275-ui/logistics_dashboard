"""Streamlit page module for pages/Home/employee_rights.py."""

import logging

import pandas as pd
import streamlit as st
from sqlalchemy import text

from services.database import get_engine

logger = logging.getLogger(__name__)
MENU_LABEL = "🔐 Employee ERP Rights"
_RESULT_KEY = "_employee_erp_rights_result"

_QUERY = text("""
SELECT RR.ROLENAME AS [Matched Role], U.USERGROUPCODE AS [User Group],
       BR.STNNAME AS [Employee Branch], U.EMPLOYEEID AS [Employee ID],
       EMP.EMPNAME AS [Employee Name], DPT.DEPTNAME AS [Department Name],
       U.USERCODE AS [ERP User Code], U.USERNAME AS [ERP Username],
       U.ROLECODE AS [Assigned Role Code],
       URR.ROLENAME AS [Assigned Role], VR.*
FROM VIEWRIGHTS AS VR
INNER JOIN USERMAST AS U ON U.USERCODE = VR.ROLE_USER_CODE
LEFT JOIN ROLEMAST AS RR ON RR.ROLECODE = VR.ROLE_USER_CODE
LEFT JOIN ROLEMAST AS URR ON URR.ROLECODE = U.ROLECODE
LEFT JOIN EMPLOYEEMAST AS EMP ON EMP.EMPLOYEEID = U.EMPLOYEEID
LEFT JOIN DEPARTMENTMAST AS DPT ON DPT.DEPTID = EMP.DEPTID
LEFT JOIN STATIONMAST AS BR ON BR.STNCODE = U.BRANCHCODE
WHERE U.EMPLOYEEID = :employee_id AND U.ROLECODE <> 'R373'
ORDER BY VR.ROLE_USER_CODE
""")


def show_employee_rights():
    """Render the employee ERP rights report inside the authenticated app."""
    role = str(st.session_state.get("role", "")).strip().lower()
    if not st.session_state.get("logged_in") or role != "admin":
        st.error("This report is available to administrators only.")
        return

    st.title("Employee ERP Rights")
    st.caption("Review rights assigned directly to an employee’s ERP user codes.")

    with st.form("employee_erp_rights_filters"):
        employee_id = st.text_input("Employee ID", max_chars=50)
        submitted = st.form_submit_button("Run Report", type="primary")

    if submitted:
        st.session_state.pop(_RESULT_KEY, None)
        employee_id = employee_id.strip()
        if not employee_id:
            st.warning("Enter an Employee ID.")
            return

        try:
            with st.spinner("Loading ERP rights…"):
                with get_engine().connect() as connection:
                    data = pd.read_sql_query(
                        _QUERY, connection, params={"employee_id": employee_id}
                    )
        except Exception:
            logger.exception("Failed to load the employee ERP rights report")
            st.error("Unable to load ERP rights. Check the application logs for details.")
            return

        st.session_state[_RESULT_KEY] = (employee_id, data)

    result = st.session_state.get(_RESULT_KEY)
    if result is None:
        return

    employee_id, data = result
    if data.empty:
        st.info(f"No matching rights found for employee {employee_id}.")
        return

    st.subheader(f"Results for Employee ID {employee_id}")
    records, accounts, roles = st.columns(3)
    records.metric("Rights rows", len(data))
    accounts.metric("ERP user codes", data["ERP User Code"].nunique())
    roles.metric("Assigned roles", data["Assigned Role Code"].nunique())
    st.dataframe(data, use_container_width=True, hide_index=True)
