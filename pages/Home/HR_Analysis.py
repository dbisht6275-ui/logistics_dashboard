"""HR & Salary Analytics | SQL Server + Streamlit.
Run: streamlit run HR_Analysis_sql_filters.py
Current gross salary uses only earning heads with TODT IS NULL. No deductions are calculated.
"""
from __future__ import annotations

from datetime import date
from html import escape

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL


# Preserve the supplied master-table joins: unqualified master names use DB_NAME.
# All four company databases must be accessible to the configured SQL login.
EMPLOYEE_SQL = """
SELECT
    'SUGAM PARIVAHAN' AS COMPANY, E.EMPLOYEEID, E.EMPCODE, ZONE.ZONENAME AS ZONE,
    BR.STNNAME AS BRANCH, E.EMPNAME, E.GENDER, E.MARITALSTATUS,
    DEPT.DEPTNAME AS DEPARTMENT, E.DOB, E.DOJ,
    E.RESIGNDT, E.DATEOFLEAVING, E.AADHARNO, E.PAN
FROM GREENTRANSSUGAMPARIVAHAN..EMPLOYEEMAST E
INNER JOIN STATIONMAST BR ON BR.STNCODE = E.BRANCHCODE
LEFT JOIN ZONEMAST ZONE ON ZONE.ZONECODE = BR.ZONECODE
LEFT JOIN DEPARTMENTMAST DEPT ON DEPT.DEPTID = E.DEPTID
where e.empcode not in ('2383', '2001', '2000', '2344', '1993', '2567')
UNION ALL

SELECT
    'SUGAM EXPRESS' AS COMPANY, E.EMPLOYEEID, E.EMPCODE, ZONE.ZONENAME AS ZONE,
    BR.STNNAME AS BRANCH, E.EMPNAME, E.GENDER, E.MARITALSTATUS,
    DEPT.DEPTNAME AS DEPARTMENT, E.DOB, E.DOJ,
    E.RESIGNDT, E.DATEOFLEAVING, E.AADHARNO, E.PAN
FROM GREENTRANSSUGAMEXPRESS..EMPLOYEEMAST E
INNER JOIN STATIONMAST BR ON BR.STNCODE = E.BRANCHCODE
LEFT JOIN ZONEMAST ZONE ON ZONE.ZONECODE = BR.ZONECODE
LEFT JOIN DEPARTMENTMAST DEPT ON DEPT.DEPTID = E.DEPTID
where e.empcode not in ('271', '30027', '30028')

UNION ALL

SELECT
    'SUGAM SUPPLY CHAIN' AS COMPANY, E.EMPLOYEEID, E.EMPCODE, ZONE.ZONENAME AS ZONE,
    BR.STNNAME AS BRANCH, E.EMPNAME, E.GENDER, E.MARITALSTATUS,
    DEPT.DEPTNAME AS DEPARTMENT, E.DOB, E.DOJ,
    E.RESIGNDT, E.DATEOFLEAVING, E.AADHARNO, E.PAN
FROM GREENTRANSSUPPLYCHAIN..EMPLOYEEMAST E
INNER JOIN STATIONMAST BR ON BR.STNCODE = E.BRANCHCODE
LEFT JOIN ZONEMAST ZONE ON ZONE.ZONECODE = BR.ZONECODE
LEFT JOIN DEPARTMENTMAST DEPT ON DEPT.DEPTID = E.DEPTID

UNION ALL

SELECT
    'KNM TRANS' AS COMPANY, E.EMPLOYEEID, E.EMPCODE, ZONE.ZONENAME AS ZONE,
    BR.STNNAME AS BRANCH, E.EMPNAME, E.GENDER, E.MARITALSTATUS,
    DEPT.DEPTNAME AS DEPARTMENT, E.DOB, E.DOJ,
    E.RESIGNDT, E.DATEOFLEAVING, E.AADHARNO, E.PAN
FROM greentransknm..EMPLOYEEMAST E
INNER JOIN STATIONMAST BR ON BR.STNCODE = E.BRANCHCODE
LEFT JOIN ZONEMAST ZONE ON ZONE.ZONECODE = BR.ZONECODE
LEFT JOIN DEPARTMENTMAST DEPT ON DEPT.DEPTID = E.DEPTID
"""

# Salary assumption: this view exists with the same columns in every company DB.
# DESIGNATIONMAST remains in the configured DB_NAME, as in the original code.
SALARY_SQL = """
SELECT
    'SUGAM PARIVAHAN' AS COMPANY, S.EMPLOYEEID, S.EMPCODE, S.EMPNAME,
    DESG.DESIGNATION,
    S.SALARYHEAD, S.AMOUNT, S.FROMDT, S.TODT
FROM GREENTRANSSUGAMPARIVAHAN..VIEWEMPLOYEESALARYDETAIL S
LEFT JOIN DESIGNATIONMAST DESG ON DESG.DESIGNATIONID = S.DESIGNATIONID

UNION ALL

SELECT
    'SUGAM EXPRESS' AS COMPANY, S.EMPLOYEEID, S.EMPCODE, S.EMPNAME,
    DESG.DESIGNATION,
    S.SALARYHEAD, S.AMOUNT, S.FROMDT, S.TODT
FROM GREENTRANSSUGAMEXPRESS..VIEWEMPLOYEESALARYDETAIL S
LEFT JOIN DESIGNATIONMAST DESG ON DESG.DESIGNATIONID = S.DESIGNATIONID

UNION ALL

SELECT
    'SUGAM SUPPLY CHAIN' AS COMPANY, S.EMPLOYEEID, S.EMPCODE, S.EMPNAME,
    DESG.DESIGNATION,
    S.SALARYHEAD, S.AMOUNT, S.FROMDT, S.TODT
FROM GREENTRANSSUPPLYCHAIN..VIEWEMPLOYEESALARYDETAIL S
LEFT JOIN DESIGNATIONMAST DESG ON DESG.DESIGNATIONID = S.DESIGNATIONID

UNION ALL

SELECT
    'KNM TRANS' AS COMPANY, S.EMPLOYEEID, S.EMPCODE, S.EMPNAME,
    DESG.DESIGNATION,
    S.SALARYHEAD, S.AMOUNT, S.FROMDT, S.TODT
FROM greentransknm..VIEWEMPLOYEESALARYDETAIL S
LEFT JOIN DESIGNATIONMAST DESG ON DESG.DESIGNATIONID = S.DESIGNATIONID
"""

# Employee IDs can repeat across databases; never join or group on ID alone.
EMPLOYEE_KEYS = ["COMPANY", "EMPLOYEEID"]
COMPANY_OPTIONS = (
    "SUGAM PARIVAHAN", "SUGAM EXPRESS", "SUGAM SUPPLY CHAIN", "KNM TRANS",
)

EARNING_HEADS = {"BASIC SALARY", "HRA", "MED. ALLW.", "TRPT. ALLW.", "SPECIAL ALLOWNCES"}


@st.cache_resource(show_spinner=False)
def get_hr_engine():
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


def employee_key_mask(records: pd.DataFrame, employees: pd.DataFrame) -> pd.Series:
    """Match company/employee pairs without multiplying rows or matching NULL IDs."""
    valid_keys = employees[EMPLOYEE_KEYS].dropna().drop_duplicates()
    record_index = pd.MultiIndex.from_frame(records[EMPLOYEE_KEYS])
    valid_index = pd.MultiIndex.from_frame(valid_keys)
    matched = pd.Series(record_index.isin(valid_index), index=records.index)
    return records[EMPLOYEE_KEYS].notna().all(axis=1) & matched


# SQL runs only on cache miss (first load, 1-hour expiry, or explicit Refresh).
# Tab changes and widget filters reuse the cached employee and salary DataFrames.
@st.cache_data(ttl=3600, show_spinner="Loading HR records...")
def load_data():
    engine = get_hr_engine()
    with engine.connect() as con:
        emps = pd.read_sql_query(text(EMPLOYEE_SQL), con)
        salary = pd.read_sql_query(text(SALARY_SQL), con)
    # Employee-code exclusions are maintained only in EMPLOYEE_SQL.
    # Keep salary rows only for company/employee pairs returned by that query.
    salary = salary.loc[employee_key_mask(salary, emps)].copy()
    return emps, salary


def dt(series):
    return pd.to_datetime(series, errors="coerce")


def prepare_employees(df, asof):
    x = df.copy()
    for col in ["DOB", "DOJ", "RESIGNDT", "DATEOFLEAVING"]:
        x[col] = dt(x[col]).dt.normalize()
    ref = pd.Timestamp(asof)
    joined = x.DOJ.notna() & (x.DOJ <= ref)
    left = x.DATEOFLEAVING.notna() & (x.DATEOFLEAVING < ref)
    resigned = x.RESIGNDT.notna() & (x.RESIGNDT <= ref)
    active = joined & ~left
    # A future LWD without a resignation is reported separately, not inferred as resignation.
    x["STATUS"] = np.select(
        [~joined, left, resigned & x.DATEOFLEAVING.isna(),
         resigned & active, active & x.DATEOFLEAVING.notna()],
        ["NOT YET JOINED / DOJ MISSING", "LEFT", "RESIGNED - LWD PENDING",
         "SERVING NOTICE PERIOD", "LWD SCHEDULED (NO RESIGN DATE)"],
        default="ACTIVE",
    )
    x["ACTIVE_HEADCOUNT"] = active.astype(int)
    x["RESIGNED_NOT_LEFT"] = (resigned & active).astype(int)
    x["AGE"] = ((ref.year - x.DOB.dt.year) -
                ((ref.month < x.DOB.dt.month) |
                 ((ref.month == x.DOB.dt.month) & (ref.day < x.DOB.dt.day))).fillna(False).astype(int))
    x.loc[x.DOB.isna() | (x.DOB > ref), "AGE"] = np.nan
    service_end = x.DATEOFLEAVING.where(left, ref)
    x["SERVICE_MONTHS"] = ((service_end.dt.year - x.DOJ.dt.year) * 12 +
                           (service_end.dt.month - x.DOJ.dt.month) -
                           (service_end.dt.day < x.DOJ.dt.day).astype(int))
    x.loc[x.DOJ.isna() | (x.DOJ > ref) | (service_end < x.DOJ), "SERVICE_MONTHS"] = np.nan
    x["SERVICE_YEARS"] = (x.SERVICE_MONTHS / 12).round(2)
    x["AGE_GROUP"] = pd.cut(x.AGE, bins=[-1,24,30,40,50,np.inf],
                            labels=["<25", "25-30", "31-40", "41-50", "51+"]).astype("object").fillna("UNKNOWN")
    x["SERVICE_GROUP"] = pd.cut(x.SERVICE_MONTHS,
                                bins=[-1,11,35,59,119,179,239,299,np.inf],
                                labels=["0-1 Year", "1-3 Years", "3-5 Years", "5-10 Years", "10-15 Years", "15-20 Years", "20-25 Years", "25+ Years"]).astype("object").fillna("UNKNOWN")
    return x



def prepare_rejoining(employees):
    """Find sequential employment spells linked by valid Aadhaar or PAN."""
    x = employees.copy().reset_index(drop=True)
    aadhaar = x["AADHARNO"].fillna("").astype(str).str.replace(r"\D", "", regex=True)
    pan = x["PAN"].fillna("").astype(str).str.upper().str.replace(r"\s+", "", regex=True)
    x["_aadhaar"] = aadhaar.where(aadhaar.str.fullmatch(r"[2-9][0-9]{11}").fillna(False))
    x["_pan"] = pan.where(pan.str.fullmatch(r"[A-Z]{5}[0-9]{4}[A-Z]").fillna(False))
    x = x[x.DOJ.notna() & x.EMPLOYEEID.notna()].copy()
    x = x.sort_values("DOJ").drop_duplicates(EMPLOYEE_KEYS, keep="last")
    # Build every qualifying pair, then deduplicate pairs matching via both identifiers.
    pairs = {}
    for identifier in ("_aadhaar", "_pan"):
        valid = x[x[identifier].notna()]
        for _, group in valid.groupby(identifier, sort=False):
            ordered = group.sort_values(["DOJ", "COMPANY", "EMPLOYEEID"])
            rows = list(ordered.iterrows())
            for j in range(1, len(rows)):
                current_idx, current = rows[j]
                current_key = (current.COMPANY, current.EMPLOYEEID)
                earlier = [(idx, prior) for idx, prior in rows[:j]
                           if (prior.COMPANY, prior.EMPLOYEEID) != current_key]
                if not earlier:
                    continue
                # Most recent earlier employment for each matched current ID.
                prev_idx, previous = earlier[-1]
                key = ((previous.COMPANY, previous.EMPLOYEEID), current_key)
                pairs[key] = (prev_idx, current_idx)
    output_columns = ["COMPANY", "EMPCODE", "EMPNAME", "ZONE", "BRANCH", "DEPARTMENT", "DOJ", "STATUS", "PREVIOUS_COMPANY", "PREVIOUS_EMPCODE", "PREVIOUS_DOJ", "PREVIOUS_LWD", "DAYS_BETWEEN", "REJOINING_STATUS", "MATCH_METHOD", "AADHAAR_MASKED", "PAN_MASKED", "EMPLOYEEID"]
    output = []
    for prev_idx, current_idx in pairs.values():
        previous, current = x.loc[prev_idx], x.loc[current_idx]
        aadhaar_match = (pd.notna(previous["_aadhaar"]) and previous["_aadhaar"] == current["_aadhaar"])
        pan_match = (pd.notna(previous["_pan"]) and previous["_pan"] == current["_pan"])
        if not (aadhaar_match or pan_match):
            continue
        method = "BOTH" if aadhaar_match and pan_match else "AADHAAR" if aadhaar_match else "PAN"
        aadhaar_conflict = (pd.notna(previous["_aadhaar"]) and pd.notna(current["_aadhaar"]) and not aadhaar_match)
        pan_conflict = (pd.notna(previous["_pan"]) and pd.notna(current["_pan"]) and not pan_match)
        if aadhaar_conflict or pan_conflict:
            status = "REVIEW - IDENTITY CONFLICT"
        elif pd.isna(previous.DATEOFLEAVING):
            status = "REVIEW - PRIOR LWD MISSING"
        elif current.DOJ <= previous.DATEOFLEAVING:
            status = "REVIEW - OVERLAPPING EMPLOYMENT"
        else:
            status = "REJOINED - PRIOR EXIT RECORDED"
        rec = {
            "COMPANY": current.COMPANY,
            "EMPCODE": current.EMPCODE, "EMPNAME": current.EMPNAME,
            "ZONE": current.ZONE, "BRANCH": current.BRANCH,
            "DEPARTMENT": current.DEPARTMENT, "DOJ": current.DOJ,
            "STATUS": current.STATUS, "EMPLOYEEID": current.EMPLOYEEID,
            "PREVIOUS_COMPANY": previous.COMPANY,
            "PREVIOUS_EMPCODE": previous.EMPCODE,
            "PREVIOUS_DOJ": previous.DOJ,
            "PREVIOUS_LWD": previous.DATEOFLEAVING,
            "DAYS_BETWEEN": (current.DOJ - previous.DATEOFLEAVING).days if pd.notna(previous.DATEOFLEAVING) else np.nan,
            "REJOINING_STATUS": status, "MATCH_METHOD": method,
            "AADHAAR_MASKED": "XXXX-XXXX-" + str(current["_aadhaar"])[-4:] if pd.notna(current["_aadhaar"]) else "-",
            "PAN_MASKED": str(current["_pan"])[:2] + "******" + str(current["_pan"])[-2:] if pd.notna(current["_pan"]) else "-",
        }
        output.append(rec)
    return pd.DataFrame(output, columns=output_columns)


def prepare_salary(df):
    x = df.copy()
    for col in ["FROMDT", "TODT"]:
        x[col] = dt(x[col]).dt.normalize()
    x["SALARY_HEAD_CLEAN"] = x.SALARYHEAD.fillna("").astype(str).str.strip().str.upper()
    x["AMOUNT"] = pd.to_numeric(x.AMOUNT, errors="coerce").fillna(0)
    return x


def salary_snapshot(salary, asof):
    """Current gross salary: open-ended (TODT NULL) earnings only.

    Keep latest FROMDT per employee and earning head for duplicate open-ended revisions.
    Flag conflicting rows with the same latest FROMDT rather than summing them.
    """
    ref = pd.Timestamp(asof)
    x = salary[
        salary["TODT"].isna()
        & salary["FROMDT"].notna()
        & salary["FROMDT"].le(ref)
        & salary["SALARY_HEAD_CLEAN"].isin(EARNING_HEADS)
    ].copy()
    if x.empty:
        return x.assign(AMBIGUOUS_RECORD=pd.Series(dtype=bool))
    keys = EMPLOYEE_KEYS + ["SALARY_HEAD_CLEAN"]
    x = x.sort_values("FROMDT", ascending=False)
    newest = x.groupby(keys, dropna=False)["FROMDT"].transform("max")
    top = x.loc[x["FROMDT"].eq(newest)].copy()
    conflicts = top.groupby(keys, dropna=False)["AMOUNT"].nunique(dropna=False).gt(1)
    # Identical repeated records are safely reduced to one component.
    top = top.drop_duplicates(keys, keep="first")
    top["AMBIGUOUS_RECORD"] = [bool(conflicts.get(tuple(vals), False))
                                    for vals in top[keys].itertuples(index=False, name=None)]
    return top


def gross_salary_history(salary):
    """Period-wise earnings, with each original FROMDT/TODT retained separately."""
    x = salary[salary["SALARY_HEAD_CLEAN"].isin(EARNING_HEADS)].copy()
    if x.empty:
        return pd.DataFrame(columns=EMPLOYEE_KEYS + ["FROMDT", "TODT", "GROSS_SALARY"])
    keys = EMPLOYEE_KEYS + ["FROMDT", "TODT"]
    # pandas pivot_table(dropna=False) can generate a cross product of periods;
    # instead aggregate by actual observed periods, including NULL TODT.
    observed = x.groupby(keys + ["SALARY_HEAD_CLEAN"], dropna=False, as_index=False)["AMOUNT"].sum()
    rows = []
    for (company, employee_id, start, end), group in observed.groupby(keys, dropna=False):
        record = {"COMPANY": company, "EMPLOYEEID": employee_id, "FROMDT": start, "TODT": end}
        for head in EARNING_HEADS:
            record[head] = float(group.loc[group.SALARY_HEAD_CLEAN.eq(head), "AMOUNT"].sum())
        record["GROSS_SALARY"] = sum(record[h] for h in EARNING_HEADS)
        rows.append(record)
    return pd.DataFrame(rows)


# ---------------- Month-wise salary (processed salary sheet) ----------------
# Same logic as stored procedure greentransweb_salarysheet, run once per company DB and month.
# Rights check is skipped. Totals (earned gross, deductions, net) are calculated in pandas
# and rounded like SQL ROUND(). Company/employee-code exclusions come from EMPLOYEE_SQL
# (rows are filtered with employee_key_mask), so they are maintained in one place only.
COMPANY_DBS = {
    "SUGAM PARIVAHAN": "GREENTRANSSUGAMPARIVAHAN",
    "SUGAM EXPRESS": "GREENTRANSSUGAMEXPRESS",
    "SUGAM SUPPLY CHAIN": "GREENTRANSSUPPLYCHAIN",
    "KNM TRANS": "greentransknm",
}
MSAL_EARNING_HEADS = {
    "BASICSALARY": 1, "BASIC_ARR": 29, "HRA": 18, "HRA_ARR": 30, "TA": 5, "TA_ARR": 31,
    "CHA": 16, "CHA_ARR": 32, "MEDICAL": 4, "MEDICAL_ARR": 33, "SPSALARY": 56,
    "SPSALARY_ARR": 57, "EXGRATIA": 15, "MISCEARNING": 41,
}
MSAL_DEDUCTION_HEADS = {
    "PF": 7, "VPF": 11, "ESI": 9, "LWF": 35, "PROFTAX": 10, "LOAN": 34,
    "TDS": 36, "DCS": 37, "MISC": 38,
}
# ADV / MEDICLAIM are pending loan-advance balances (information only, not part of net salary).
# They need EXECUTE permission on getpendingloanandadvance / getemployeependingoploanbalance.
# True = same as the latest salary-sheet query (ADV + MEDICLAIM calculated).
# If the SQL login lacks EXECUTE permission, load_monthly_salary() falls back to 0 automatically.
MSAL_INCLUDE_BALANCES = True
MSAL_MEDICLAIM_HEADS = (23, 40)  # shown as MEDICALAIM, same as the procedure
MSAL_EARN_COLS = list(MSAL_EARNING_HEADS)
MSAL_DED_COLS = list(MSAL_DEDUCTION_HEADS) + ["MEDICALAIM"]
MSAL_ARREAR_COLS = [c for c in MSAL_EARN_COLS if c.endswith("_ARR")]
MSAL_NUMERIC = (["BASICRATE", "HRARATE", "TARATE", "CHARATE", "MEDICALRATE", "SPECIALALLOWANCE",
                 "GROSS", "LOP", "PAIDDAYS", "ARREARDAYS", "ADV", "MEDICLAIM"]
                + MSAL_EARN_COLS + MSAL_DED_COLS)
MSAL_EARN_GROUPS = {
    "Basic": ["BASICSALARY"], "HRA": ["HRA"], "Transport (TA)": ["TA"], "CHA": ["CHA"],
    "Medical": ["MEDICAL"], "Special": ["SPSALARY"], "Ex-gratia": ["EXGRATIA"],
    "Misc Earning": ["MISCEARNING"], "Arrears": MSAL_ARREAR_COLS,
}
MSAL_DED_GROUPS = {
    "PF": ["PF"], "VPF": ["VPF"], "ESI": ["ESI"], "LWF": ["LWF"], "Prof. Tax": ["PROFTAX"],
    "Loan": ["LOAN"], "Medical Claim": ["MEDICALAIM"], "TDS": ["TDS"], "DCS": ["DCS"], "Misc": ["MISC"],
}


def build_monthly_sql(db, include_balances=None):
    """Salary-sheet query for one company database. `db` comes from COMPANY_DBS only."""
    if include_balances is None:
        include_balances = MSAL_INCLUDE_BALANCES
    fn = f"{db}.dbo.getemployeemonthlyamount"

    def head(alias, ids):
        expr = " + ".join(f"{fn}(emp.employeeid,:month,:year,{i})" for i in ids)
        return f"{expr} AS {alias}"

    heads = ",\n    ".join(
        [head(c, [i]) for c, i in MSAL_EARNING_HEADS.items()]
        + [head(c, [i]) for c, i in MSAL_DEDUCTION_HEADS.items()]
        + [head("MEDICALAIM", MSAL_MEDICLAIM_HEADS)]
    )
    if include_balances:
        balances = (f"{db}.dbo.getpendingloanandadvance(emp.employeeid,34,d.todt) AS ADV,\n"
                    f"    {db}.dbo.getemployeependingoploanbalance(emp.employeeid,d.fromdt,d.todt,'4,23,40') AS MEDICLAIM,")
    else:
        balances = "CAST(0 AS numeric(12,2)) AS ADV,\n    CAST(0 AS numeric(12,2)) AS MEDICLAIM,"
    return f"""
SELECT
    emp.employeeid AS EMPLOYEEID, b.stnname AS SHEET_BRANCH, b.state AS STATE, cm.stnname AS SHEET_ZONE,
    emp.empcode AS EMPCODE, emp.empname AS EMPNAME, emp.gender AS GENDER, emp.doj AS DOJ,
    ISNULL(gs.basic,0)             AS BASICRATE,
    ISNULL(gs.hra,0)               AS HRARATE,
    ISNULL(gs.ta,0)                AS TARATE,
    ISNULL(gs.cha,0)               AS CHARATE,
    ISNULL(gs.medical,0)           AS MEDICALRATE,
    ISNULL(gs.specaialallowance,0) AS SPECIALALLOWANCE,
    ISNULL(gs.gross,0)             AS GROSS,
    f.lopavailed                   AS LOP,
    sh.paiddays                    AS PAIDDAYS,
    ISNULL(arrear.arreardays,0)    AS ARREARDAYS,
    {heads},
    {balances}
    CASE WHEN emp.dateofleaving BETWEEN d.fromdt AND d.todt THEN emp.dateofleaving END AS DOL,
    sh.hold AS HOLDSALARY
FROM {db}.dbo.employeemast emp
CROSS APPLY (SELECT {db}.dbo.salaryfromdt(:month,:year) AS fromdt,
                    {db}.dbo.salarytodt(:month,:year)   AS todt,
                    {db}.dbo.companyid()                AS companyid) d
INNER JOIN {db}.dbo.stationmast b   ON b.stncode  = emp.branchcode
INNER JOIN {db}.dbo.stationmast cm  ON cm.stncode = b.controlcode
INNER JOIN {db}.dbo.salaryhead  sh  ON sh.employeeid = emp.employeeid
LEFT  JOIN {db}.dbo.divisionmast dm ON dm.divisionid = emp.divisionid
OUTER APPLY (SELECT * FROM {db}.dbo.getemployeegrossearning_nv(emp.employeeid,d.todt)) gs
OUTER APPLY (SELECT * FROM {db}.dbo.greentransweb_showemployeeleaves(emp.employeeid,d.fromdt,d.todt)) f
OUTER APPLY (SELECT TOP 1 arreardays FROM {db}.dbo.salaryadvicehead
             WHERE employeeid = emp.employeeid
               AND salarymonth = :month AND salaryyear = :year
               AND cancel <> 'Y' AND advicetype = 'A') arrear
WHERE sh.salarymonth = :month
  AND sh.salaryyear  = :year
  AND ISNULL(dm.companyid, d.companyid) = d.companyid
  AND (emp.dateofleaving IS NULL OR emp.dateofleaving > d.fromdt)
"""


# One company + one month per call, so every result is cached separately (1 hour).
@st.cache_data(ttl=3600, show_spinner=False)
def load_monthly_salary(company, year, month):
    params = {"month": int(month), "year": str(year)}
    db = COMPANY_DBS[company]
    try:
        with get_hr_engine().connect() as con:
            df = pd.read_sql_query(text(build_monthly_sql(db)), con, params=params)
    except Exception:
        if not MSAL_INCLUDE_BALANCES:
            raise
        # Most likely no EXECUTE permission on the ADV / MEDICLAIM functions: retry without them.
        with get_hr_engine().connect() as con:
            df = pd.read_sql_query(text(build_monthly_sql(db, include_balances=False)), con, params=params)
    df.columns = [str(c).upper() for c in df.columns]
    df.insert(0, "COMPANY", company)
    df.insert(1, "SALARY_MONTH", pd.Timestamp(int(year), int(month), 1))
    return df


def msal_round(values):
    """SQL ROUND(x, 0): halves round away from zero (numpy round() would use banker's rounding)."""
    v = pd.to_numeric(values, errors="coerce").fillna(0).to_numpy(dtype=float)
    return np.sign(v) * np.floor(np.abs(v) + 0.5)


def prepare_monthly(df):
    x = df.copy()
    for col in MSAL_NUMERIC:
        x[col] = pd.to_numeric(x[col], errors="coerce").fillna(0)
    x["DOJ"] = pd.to_datetime(x["DOJ"], errors="coerce").dt.normalize()
    x["DOL"] = pd.to_datetime(x["DOL"], errors="coerce").dt.normalize()
    earn = x[MSAL_EARN_COLS].sum(axis=1)
    ded = x[MSAL_DED_COLS].sum(axis=1)
    hold = x["HOLDSALARY"].fillna("N").astype(str).str.strip().str.upper().eq("Y")
    net = msal_round(earn - ded)
    x["ON_HOLD"] = hold
    x["EARNEDGROSS"] = msal_round(earn)
    x["TOTALDEDUCTION"] = msal_round(ded)
    x["NETSALARY"] = np.where(hold, 0.0, net)
    x["NET_ON_HOLD"] = np.where(hold, net, 0.0)
    x["LOPSALARY"] = x["GROSS"] - x["EARNEDGROSS"]  # same formula as the salary sheet
    x["ARREAR_AMOUNT"] = x[MSAL_ARREAR_COLS].sum(axis=1)
    month = x["SALARY_MONTH"].dt.to_period("M")
    x["JOINED_IN_MONTH"] = x["DOJ"].dt.to_period("M").eq(month)
    x["LEFT_IN_MONTH"] = x["DOL"].notna()
    return x


def msal_plot(fig, height=320, money_axis=True):
    """Plain chart layout (no automatic value labels), used for stacked/multi-series charts."""
    fig.update_layout(template="plotly_white", height=height, margin=dict(l=22, r=20, t=40, b=45),
                      font=dict(family="Arial", size=11, color="#38506b"),
                      paper_bgcolor="white", plot_bgcolor="white",
                      legend=dict(orientation="h", y=1.02, x=0, xanchor="left", yanchor="bottom", title_text=""),
                      xaxis_title=None, yaxis_title="₹ Lakh" if money_axis else None)
    fig.update_xaxes(showgrid=False, zeroline=False)
    fig.update_yaxes(gridcolor="#edf2f7", zeroline=False)
    st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})


def employee_filtered(df, zones, branches, departments, genders, companies=None):
    for col, chosen in [("COMPANY", companies), ("ZONE", zones), ("BRANCH", branches),
                        ("DEPARTMENT", departments), ("GENDER", genders)]:
        if chosen:
            df = df[df[col].fillna("Unknown").astype(str).isin(chosen)]
    return df


DISPLAY_COLUMNS = {
    "COMPANY": "Company", "PREVIOUS_COMPANY": "Previous Company",
    "EMPLOYEEID": "Employee ID", "EMPCODE": "Employee Code", "EMPNAME": "Employee Name",
    "ZONE": "Zone", "BRANCH": "Branch", "DEPARTMENT": "Department", "GENDER": "Gender", "MARITALSTATUS": "Marital Status",
    "DOJ": "Joining Date", "DOB": "Date of Birth", "AGE": "Age",
    "SERVICE_YEARS": "Years Worked", "RESIGNDT": "Resignation Date",
    "DATEOFLEAVING": "Last Working Date", "STATUS": "Employee Status",
    "ACTIVE_HEADCOUNT": "Active Employee",
    "GROSS_SALARY": "Monthly Gross Salary", "HAS_CURRENT_STRUCTURE": "Salary Details Available",
    "FROMDT": "Salary Start Date", "TODT": "Salary End Date",
    "INCREASE_AMOUNT": "Salary Change (Amount)", "INCREASE_PERCENT": "Salary Change (%)",
    "PREVIOUS_EMPCODE": "Previous Employee Code", "PREVIOUS_DOJ": "Previous Joining Date",
    "PREVIOUS_LWD": "Previous Last Working Date", "DAYS_BETWEEN": "Days Between Jobs",
    "REJOINING_STATUS": "Rejoining Status", "MATCH_METHOD": "Matched Using",
    "AADHAAR_MASKED": "Aadhaar (Hidden)", "PAN_MASKED": "PAN (Hidden)",
}


def indian_number(value, decimals=0):
    """Format numeric display using Indian grouping: 12,34,567."""
    if pd.isna(value):
        return "—"
    sign = "-" if float(value) < 0 else ""
    regular = f"{abs(float(value)):.{decimals}f}"
    whole, dot, fraction = regular.partition(".")
    if len(whole) > 3:
        last_three = whole[-3:]
        prefix = whole[:-3]
        groups = []
        while prefix:
            groups.insert(0, prefix[-2:])
            prefix = prefix[:-2]
        whole = ",".join(groups + [last_three])
    return sign + whole + ("." + fraction if dot else "")


def show_employee_table(data):
    shown = data.rename(columns=DISPLAY_COLUMNS).copy()
    for col in ["Monthly Gross Salary", "Salary Change (Amount)", "BASIC SALARY", "HRA",
                "MED. ALLW.", "TRPT. ALLW.", "SPECIAL ALLOWNCES"]:
        if col in shown.columns:
            shown[col] = shown[col].apply(lambda x: indian_number(x, 2))
    st.dataframe(shown, use_container_width=True, hide_index=True)


def download_csv(data, title):
    st.download_button("Download CSV", data.rename(columns=DISPLAY_COLUMNS).to_csv(index=False).encode("utf-8-sig"),
                       file_name=f"{title}.csv", mime="text/csv", key=f"download_{title}")



# ---------------- Gratuity analysis helpers ----------------
# This is a management estimate, not an actuarial provision or legal determination.
# Current mapped salary heads do not necessarily include every component under the
# statutory wage definition. Review allowances/DA and any unmapped payroll heads.

def gratuity_salary_at_date(salary_data, people):
    """One effective salary component per employee/head at the employee's cutoff date.

    For departed employees use the earlier last working date rather than today's wage.
    A same-date conflicting revision invalidates the employee's estimate.
    """
    keys = EMPLOYEE_KEYS
    cols = keys + ["CUTOFF_DATE"]
    source = salary_data.loc[salary_data.SALARY_HEAD_CLEAN.isin(EARNING_HEADS)].copy()
    if source.empty or people.empty:
        return pd.DataFrame(columns=keys + ["BASIC SALARY", "GROSS_MAPPED", "SALARY_ISSUE", "COMPONENT_COUNT"])
    scoped = source.merge(people[cols].drop_duplicates(keys), on=keys, how="inner")
    valid = scoped.loc[
        scoped.FROMDT.notna() & scoped.FROMDT.le(scoped.CUTOFF_DATE) &
        (scoped.TODT.isna() | scoped.TODT.ge(scoped.CUTOFF_DATE))
    ].copy()
    if valid.empty:
        return pd.DataFrame(columns=keys + ["BASIC SALARY", "GROSS_MAPPED", "SALARY_ISSUE", "COMPONENT_COUNT"])
    gkeys = keys + ["SALARY_HEAD_CLEAN"]
    valid = valid.loc[valid.FROMDT.eq(valid.groupby(gkeys, dropna=False).FROMDT.transform("max"))].copy()
    count_distinct = valid.groupby(gkeys, dropna=False).AMOUNT.nunique(dropna=False)
    conflicts = count_distinct.gt(1).rename("CONFLICT").reset_index()
    valid = valid.sort_values("FROMDT").drop_duplicates(gkeys, keep="last")
    valid = valid.merge(conflicts, on=gkeys, how="left")
    summary = valid.groupby(keys, as_index=False).agg(
        GROSS_MAPPED=("AMOUNT", "sum"),
        COMPONENT_COUNT=("SALARY_HEAD_CLEAN", "nunique"),
        HAS_CONFLICT=("CONFLICT", "any")
    )
    basic = valid.loc[valid.SALARY_HEAD_CLEAN.eq("BASIC SALARY"), keys + ["AMOUNT"]].rename(columns={"AMOUNT": "BASIC SALARY"})
    summary = summary.merge(basic, on=keys, how="left")
    summary["SALARY_ISSUE"] = np.select(
        [summary.HAS_CONFLICT, summary["BASIC SALARY"].isna(), summary["BASIC SALARY"].le(0), summary.GROSS_MAPPED.le(0)],
        ["Conflicting Salary Entries", "Basic Salary Missing", "Basic Salary Invalid", "Gross Salary Invalid"],
        default=""
    )
    return summary.drop(columns=["HAS_CONFLICT"])


def make_gratuity_report(employees, salary_data, asof, cap=2000000):
    """Return employee-level indicative exposure and eligibility as of report date."""
    ref = pd.Timestamp(asof).normalize()
    names = employees.drop_duplicates(EMPLOYEE_KEYS).copy()
    names = names.loc[names.DOJ.notna() & names.DOJ.le(ref)].copy()
    if names.empty:
        return names
    names["CUTOFF_DATE"] = names.DATEOFLEAVING.where(
        names.DATEOFLEAVING.notna() & names.DATEOFLEAVING.le(ref), ref)
    names["INVALID_DATES"] = names.CUTOFF_DATE.lt(names.DOJ)
    names["FIFTH_ANNIVERSARY"] = names.DOJ.apply(lambda d: d + pd.DateOffset(years=5))
    names["ELIGIBLE_STANDARD"] = (~names.INVALID_DATES) & names.CUTOFF_DATE.ge(names.FIFTH_ANNIVERSARY)
    names["COMPLETED_YEARS"] = [
        (end.year - start.year) - ((end.month, end.day) < (start.month, start.day))
        if pd.notna(start) and pd.notna(end) and end >= start else 0
        for start, end in zip(names.DOJ, names.CUTOFF_DATE)
    ]
    anniv = [start + pd.DateOffset(years=int(y)) for start, y in zip(names.DOJ, names.COMPLETED_YEARS)]
    sixmonths = [d + pd.DateOffset(months=6) for d in anniv]
    names["CALC_YEARS"] = names.COMPLETED_YEARS + pd.Series(
        [int(end > six) for end, six in zip(names.CUTOFF_DATE, sixmonths)], index=names.index
    )
    names["SERVICE_DAYS"] = (names.CUTOFF_DATE - names.DOJ).dt.days.clip(lower=0)
    names["SERVICE_YEARS_EXACT"] = (names.SERVICE_DAYS / 365.25).round(2)
    names["DAYS_TO_ELIGIBILITY"] = (names.FIFTH_ANNIVERSARY - ref).dt.days.clip(lower=0)
    sal = gratuity_salary_at_date(salary_data, names)
    names = names.merge(sal, on=EMPLOYEE_KEYS, how="left")
    names["SALARY_ISSUE"] = names.SALARY_ISSUE.fillna("Salary Not Available")
    # Provisional wage proxy: mapped Basic + the 50%-of-mapped-gross floor.
    # Actual statutory wages must be validated including DA, excluded heads,
    # remuneration in kind, overtime etc. before legal/accounting use.
    names["GRATUITY_WAGES_PROXY"] = np.maximum(
        names["BASIC SALARY"].fillna(0), names.GROSS_MAPPED.fillna(0) * .5)
    names["WAGES_NEED_REVIEW"] = names.GROSS_MAPPED.notna() & (
        names.GROSS_MAPPED.mul(.5) > names["BASIC SALARY"].fillna(0))
    has_salary = names.SALARY_ISSUE.eq("")
    names["ESTIMATED_EXPOSURE"] = np.where(
        has_salary & ~names.INVALID_DATES,
        np.minimum(cap, names.GRATUITY_WAGES_PROXY * 15 / 26 * names.CALC_YEARS), np.nan)
    names["ESTIMATED_ELIGIBLE"] = np.where(names.ELIGIBLE_STANDARD, names.ESTIMATED_EXPOSURE, 0.0)
    names["ESTIMATED_PRE_ELIGIBILITY"] = np.where(~names.ELIGIBLE_STANDARD, names.ESTIMATED_EXPOSURE, 0.0)
    names["GRATUITY_STATUS"] = np.select(
        [names.INVALID_DATES, ~has_salary, names.STATUS.eq("LEFT"), names.ELIGIBLE_STANDARD],
        ["Review Dates", "Review Salary", "Exited - Payment Status Unknown", "Eligible - Standard 5Y"],
        default="Not Yet Eligible - Standard 5Y"
    )
    return names


# ----------------- HR dashboard presentation -----------------

st.markdown('''<style>
/* Scoped to this HR page. Leave the shared app/sidebar intact. */
[data-testid="stMainBlockContainer"], .main .block-container {
    max-width:100% !important; width:100% !important;
    padding:0.35rem 0.8rem 1.3rem !important;
}
[data-testid="stMainBlockContainer"] [data-testid="stVerticalBlock"] {gap:.48rem !important;}
.hr-topbar{display:flex;justify-content:space-between;align-items:center;gap:1rem;
    padding:11px 15px;border-radius:10px;background:#122d52;color:white;
    border-left:4px solid #40c7b2;}
.hr-topbar strong{font-size:17px;letter-spacing:-.3px;color:#fff;}
.hr-topbar .hr-top-caption{font-size:11px;color:#c9dbed;}
.hr-kicker{font-size:10px;font-weight:700;letter-spacing:1.4px;color:#8eddd8;}
.hr-chip{position:relative;overflow:hidden;border:1px solid rgba(255,255,255,.24);border-radius:13px;
  background:linear-gradient(135deg,var(--kpi-a,#1465b8),var(--kpi-b,#26a4db));
  padding:9px 11px;min-height:88px;box-shadow:0 5px 14px rgba(18,45,82,.12);color:#fff;}
.hr-chip:after{content:"";position:absolute;width:110px;height:110px;right:-38px;bottom:-55px;
  background:rgba(255,255,255,.10);border-radius:50%;pointer-events:none;}
.hr-chip .hr-chip-top{display:flex;justify-content:space-between;align-items:flex-start;gap:8px;}
.hr-chip .lbl{font-size:10.5px;color:rgba(255,255,255,.96);font-weight:700;line-height:1.3;}
.hr-chip .hr-kpi-icon{display:inline-flex;align-items:center;justify-content:center;flex:0 0 27px;
  width:27px;height:27px;border-radius:8px;background:rgba(255,255,255,.22);
  border:1px solid rgba(255,255,255,.27);font-size:15px;line-height:1;}
.hr-chip .val{font-size:24px;color:white;font-weight:800;line-height:1.25;margin-top:3px;letter-spacing:-.6px;}
.hr-chip .foot{font-size:10px;color:rgba(255,255,255,.83);margin-top:3px;line-height:1.2;}
@media(max-width:1100px){.hr-chip{min-height:82px;padding:8px 9px;}.hr-chip .val{font-size:22px;}}

.hr-kpi-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(175px,205px));gap:10px;align-items:stretch;margin:2px 0 7px;}
.hr-kpi-grid .hr-chip{height:100%;}
@media(max-width:600px){.hr-kpi-grid{grid-template-columns:repeat(2,minmax(0,1fr));gap:7px;}}
.hr-section-header{font-size:14px !important;font-weight:750;color:#172e50;margin:18px 0 12px !important;padding:0 0 6px;line-height:1.45;clear:both;border-bottom:1px solid #e9eef6;}
.hr-note{padding:10px 13px;background:#eff7ff;border:1px solid #dceafa;border-radius:9px;color:#34516f;font-size:12px;}
.hr-small{font-size:11px;color:#64748b;}
.st-key-hr_nav_row button {min-height:35px !important;border-radius:9px !important;font-size:11.5px !important;
    padding:4px 6px !important;font-weight:650 !important;white-space:nowrap !important;}
.st-key-hr_nav_row button[kind="primary"]{background:#17618c !important;border-color:#17618c !important;color:#fff !important;}
.st-key-hr_nav_row button[kind="secondary"]{background:#f7faff !important;border-color:#dce6f0 !important;color:#29415d !important;}
.st-key-hr_nav_row button p{font-size:11.5px !important;}
.st-key-hr_filter_bar {border:1px solid #e1e9f2;border-radius:10px;padding:8px 12px;
    background:#f8fafc;margin-top:4px;}
.st-key-hr_filter_bar [data-testid="stWidgetLabel"] p{font-size:11px !important;}
[data-testid="stPlotlyChart"]{border:1px solid #e2eaf3;border-radius:10px;padding:4px;background:#fff;}
[data-testid="stDataFrame"] {border-radius:9px;overflow:hidden;}
[data-testid="stSelectbox"] label p,[data-testid="stMultiSelect"] label p {font-size:11px;}
@media(max-width:850px){[data-testid="stMainBlockContainer"],.main .block-container{padding:.35rem .4rem !important;}
 .hr-topbar .hr-top-caption{display:none;}.hr-chip .val{font-size:22px;}}
/* Gratuity KPI drill-down buttons */
[class*="st-key-gratuity_kpi_"] button {
    white-space: pre-line !important; text-align:left !important;
    min-height:106px !important; border-radius:13px !important;
    font-weight:750 !important; font-size:17px !important;
    padding:14px !important; box-shadow:0 4px 12px rgba(18,45,82,.10);
}
[class*="st-key-gratuity_kpi_"] button p {white-space:pre-line !important;line-height:1.65 !important;}
[class*="st-key-gratuity_kpi_"] button[kind="primary"] {background:#075985 !important;border-color:#075985 !important;color:white !important;}
</style>''',unsafe_allow_html=True)


# Presentation-only mapping; SQL, HR logic and calculations remain unchanged.
HR_KPI_STYLES = {
    "Active Employees": ("👥", "#075985", "#0ea5e9"),
    "Male / Female Employees": ("👫", "#155e75", "#0d9488"),
    "Resigned Employees Still Working": ("📨", "#9a3412", "#f97316"),
    "Leaving Date Not Updated": ("⏳", "#a16207", "#eab308"),
    "Employees Left": ("🚪", "#6d28d9", "#a78bfa"),
    "Rejoining Employees": ("🔄", "#047857", "#34d399"),
    "Joined This Year": ("📈", "#0369a1", "#38bdf8"),
    "Left This Year": ("📉", "#b45309", "#f59e0b"),
    "Net Employee Change This Year": ("⚖️", "#0f766e", "#2dd4bf"),
    "Employee Leaving Rate (Estimate)": ("📊", "#7c3aed", "#a78bfa"),
    "New Joiners": ("🆕", "#0369a1", "#38bdf8"),
    "Eligible for Gratuity": ("✅", "#047857", "#34d399"),
    "Estimated Eligible Gratuity": ("₹", "#075985", "#0ea5e9"),
    "Future Service Exposure": ("₹", "#9a3412", "#f97316"),
    "Nearing 5 Years": ("⏳", "#155e75", "#22b8a6"),
    "Still Active": ("✅", "#047857", "#34d399"),
    "Exited After Joining": ("🚪", "#b45309", "#f59e0b"),
    "Employees Exited": ("🚪", "#9a3412", "#f97316"),
    "Early Exits (< 1 Year)": ("⚠️", "#b45309", "#f59e0b"),
    "Average Tenure at Exit": ("📆", "#155e75", "#22b8a6"),
}
HR_KPI_STYLES.update({
    "Gross Salary Earned": ("₹", "#075985", "#0ea5e9"),
    "Total Deductions": ("➖", "#9a3412", "#f97316"),
    "Net Salary Payable": ("💰", "#047857", "#34d399"),
    "Employees On Salary Sheet": ("👥", "#155e75", "#0d9488"),
    "Avg Net per Employee": ("📊", "#7c3aed", "#a78bfa"),
    "LOP Deduction": ("📉", "#b45309", "#f59e0b"),
    "Arrears Paid": ("🧾", "#0369a1", "#38bdf8"),
    "Salary On Hold": ("⏸️", "#a16207", "#eab308"),
})
HR_KPI_FALLBACK = ("📌", "#1d4ed8", "#60a5fa")


def hr_metric_html(label, value, subtitle=""):
    icon, color_a, color_b = HR_KPI_STYLES.get(label, HR_KPI_FALLBACK)
    return (
        f'<div class="hr-chip" style="--kpi-a:{color_a};--kpi-b:{color_b}">'
        f'<div class="hr-chip-top"><div class="lbl">{escape(str(label))}</div>'
        f'<span class="hr-kpi-icon" aria-hidden="true">{icon}</span></div>'
        f'<div class="val">{escape(str(value))}</div>'
        f'<div class="foot">{escape(str(subtitle))}</div></div>'
    )


def hr_metric_grid(items):
    st.markdown('<div class="hr-kpi-grid">' + ''.join(
        hr_metric_html(label, value, subtitle) for label, value, subtitle in items
    ) + '</div>', unsafe_allow_html=True)


def hr_metric(label, value, subtitle=""):
    icon, color_a, color_b = HR_KPI_STYLES.get(label, HR_KPI_FALLBACK)
    st.markdown(
        f'<div class="hr-chip" style="--kpi-a:{color_a};--kpi-b:{color_b}">'
        f'<div class="hr-chip-top"><div class="lbl">{escape(str(label))}</div>'
        f'<span class="hr-kpi-icon" aria-hidden="true">{icon}</span></div>'
        f'<div class="val">{escape(str(value))}</div>'
        f'<div class="foot">{escape(str(subtitle))}</div></div>',
        unsafe_allow_html=True,
    )


def hr_plot(fig, height=300):
    # Show readable dark-blue values on every horizontal / vertical bar chart.
    # Pie and other chart traces remain unchanged.
    for trace in fig.data:
        if trace.type == "bar":
            horizontal = getattr(trace, "orientation", None) == "h"
            trace.update(
                text=[indian_number(v) for v in (trace.x if horizontal else trace.y)],
                texttemplate="%{text}",
                hovertemplate=("%{y}<br>%{text}<extra></extra>" if horizontal else "%{x}<br>%{text}<extra></extra>"),
                textposition="outside",
                textfont=dict(color="#123B70", size=12, family="Arial Black"),
                cliponaxis=False,
            )
    fig.update_layout(template="plotly_white", height=height,
        margin=dict(l=22,r=72,t=65,b=52),font=dict(family="Arial",size=11,color="#38506b"),
        paper_bgcolor="white",plot_bgcolor="white",showlegend=True,
        legend=dict(orientation="h",y=1.02,x=0,xanchor="left",yanchor="bottom"),
        autosize=True)
    fig.update_xaxes(showgrid=True,gridcolor="#edf2f7",zeroline=False)
    fig.update_yaxes(showgrid=False,zeroline=False)
    st.plotly_chart(fig, use_container_width=True, config={"displayModeBar":False})


st.markdown('''<div class="hr-topbar"><div><div class="hr-kicker">SUGAM  /  EMPLOYEE REPORTS</div>
<strong>HR Dashboard</strong></div><div class="hr-top-caption">Employees &nbsp;•&nbsp; Rejoining &nbsp;•&nbsp; Salary</div></div>''',unsafe_allow_html=True)

try:
    employees_raw, salary_raw = load_data()
except Exception as exc:
    st.error("SQL Server se HR data load nahi ho raha. DB credentials, network, chaaron databases ki SELECT permissions aur salary views check karein.")
    with st.expander("Technical error"):
        st.code(f"{type(exc).__name__}: {exc}")
    st.stop()

with st.container(key="hr_filter_bar"):
    filter_cols = st.columns([1,1.65,1.1,1.1,1.25,.8,.68],gap="small")
    asof = filter_cols[0].date_input("Report Date",value=date.today(),max_value=date.today(),key="hr_asof_exec")
    emp_all = prepare_employees(employees_raw,asof)
    rejoining_all = prepare_rejoining(emp_all)
    sal_all = prepare_salary(salary_raw)
    def selector(where, label, field):
        return where.multiselect(label, sorted(emp_all[field].dropna().astype(str).unique()),key=f"hr_exec_{field}")
    companies=filter_cols[1].multiselect(
        "Company", COMPANY_OPTIONS, key="hr_exec_COMPANY",
        help="Leave blank for all companies. Select one or more companies to filter every report.",
    )
    zones=selector(filter_cols[2],"Zone","ZONE")
    branches=selector(filter_cols[3],"Branch","BRANCH")
    departments=selector(filter_cols[4],"Department","DEPARTMENT")
    genders=selector(filter_cols[5],"Gender","GENDER")
    with filter_cols[6]:
        st.write("")
        if st.button("↻ Refresh",key="hr_exec_refresh",use_container_width=True):
            load_data.clear()  # Force a fresh SQL load on the next rerun.
            st.rerun()

emp=employee_filtered(emp_all,zones,branches,departments,genders,companies=companies)
salary=sal_all.loc[employee_key_mask(sal_all,emp)].copy()
snapshot=salary_snapshot(salary,asof)
# Filter on current employment; previous employment may be in another company.
rejoining=rejoining_all.loc[employee_key_mask(rejoining_all,emp)].copy()
sections=[("Overview","Overview"), ("New Joiners","New Joiners"), ("Exit Insights","Exit Insights"),
          ("Salary & Costs","Salary & Costs"),("Monthly Salary","Monthly Salary"),("Gratuity Analysis","Gratuity"),("Missing Salary Details","Missing Salary"),("Employee List","Employees"),("Rejoining Details","Rejoining")]
if st.session_state.get("hr_selected_section") not in [k for k,_ in sections]:
    st.session_state["hr_selected_section"]="Overview"
with st.container(key="hr_nav_row"):
    cols=st.columns(len(sections),gap="small")
    for c,(key,label) in zip(cols,sections):
        chosen=st.session_state.hr_selected_section==key
        if c.button(("✓ " if chosen else "")+label,key="hr_nav_exec_"+label,
                    type="primary" if chosen else "secondary",use_container_width=True):
            st.session_state.hr_selected_section=key;st.rerun()

page=st.session_state.hr_selected_section
active_emp=emp.loc[emp.ACTIVE_HEADCOUNT.eq(1)].copy()

if page=="Overview":
    active=int(emp.ACTIVE_HEADCOUNT.sum())
    resigned=int(emp.RESIGNED_NOT_LEFT.sum())
    pending=int(emp.STATUS.eq("RESIGNED - LWD PENDING").sum())
    exited=int(emp.STATUS.eq("LEFT").sum())
    asof_ts=pd.Timestamp(asof)
    year_start=asof_ts.replace(month=1,day=1)
    join_ytd=int(emp.DOJ.between(year_start,asof_ts).sum())
    exit_ytd=int(emp.DATEOFLEAVING.between(year_start,asof_ts).sum())
    net_ytd=join_ytd-exit_ytd
    base_headcount=int(((emp.DOJ.notna()) & (emp.DOJ<year_start) &
       (emp.DATEOFLEAVING.isna() | (emp.DATEOFLEAVING>=year_start))).sum())
    attrition=(exit_ytd / ((base_headcount+active)/2)*100) if (base_headcount+active)>0 else 0
    kpis=[
       ("Active Employees",active,"On the selected report date"),
       ("Resigned Employees Still Working",resigned,"Includes notice period and missing leaving dates"),
       ("Leaving Date Not Updated",pending,"HR needs to update leaving date"),
       ("Employees Left",exited,"Total employees who left"),
       ("Possible Rejoining Employees",len(rejoining),"Matched using Aadhaar or PAN"),
    ]
    gender_values = active_emp.GENDER.fillna("").astype(str).str.strip().str.upper()
    male_count = int(gender_values.isin(["M", "MALE"]).sum())
    female_count = int(gender_values.isin(["F", "FEMALE"]).sum())
    gender_kpi = ("Male / Female Employees",
                  f"{indian_number(male_count)} / {indian_number(female_count)}",
                  "Male / Female (active employees only)")
    people_movement_kpis = [
        ("Joined This Year", indian_number(join_ytd), "Based on joining dates"),
        ("Left This Year", indian_number(exit_ytd), "Based on recorded leaving dates"),
        ("Net Employee Change This Year", ("+" if net_ytd > 0 else "") + indian_number(net_ytd), "Joined minus left"),
        ("Employee Leaving Rate (Estimate)", f"{attrition:.1f}%", "Left this year / average employees"),
    ]
    hr_metric_grid([(label, indian_number(val), detail) for label, val, detail in kpis]
                   + [gender_kpi] + people_movement_kpis)
    # Overview salary: same current-gross method as Salary & Costs.
    # Include only active employees and valid open-ended earning records.
    salary_clean = snapshot.loc[~snapshot.AMBIGUOUS_RECORD].copy()
    salary_conflict_keys = snapshot.loc[snapshot.AMBIGUOUS_RECORD, EMPLOYEE_KEYS]
    salary_clean = salary_clean.loc[~employee_key_mask(salary_clean, salary_conflict_keys)]
    salary_totals = salary_clean.groupby(EMPLOYEE_KEYS, as_index=False)["AMOUNT"].sum()
    # The latest valid salary row supplies designation without changing salary totals.
    salary_designations = (salary_clean.sort_values("FROMDT", ascending=False)
                           .drop_duplicates(EMPLOYEE_KEYS)[EMPLOYEE_KEYS + ["DESIGNATION"]])
    overview_salary = (active_emp[EMPLOYEE_KEYS + ["ZONE", "BRANCH", "DEPARTMENT"]]
                       .drop_duplicates(EMPLOYEE_KEYS)
                       .merge(salary_totals, on=EMPLOYEE_KEYS, how="left")
                       .merge(salary_designations, on=EMPLOYEE_KEYS, how="left"))
    overview_salary_valid = overview_salary.loc[overview_salary.AMOUNT.notna()].copy()

    left_sal, right_sal = st.columns(2, gap="medium")
    with left_sal:
        st.markdown('<div class="hr-section-header">Highest Monthly Salary Cost</div>', unsafe_allow_html=True)
        salary_group_by = st.selectbox(
            "Group salary by", ["Zone", "Branch", "Department", "Designation"],
            index=2, key="overview_salary_group_by"
        )
        top_choices = [10, 20, 30, 40, 50]
        if hasattr(st, "segmented_control"):
            top_n = st.segmented_control(
                "Show top", top_choices, default=10,
                key="overview_salary_top_n"
            )
        else:
            top_n = st.radio(
                "Show top", top_choices, index=0, horizontal=True,
                key="overview_salary_top_n"
            )
        top_n = top_n or 10
        if not overview_salary_valid.empty:
            group_column = salary_group_by.upper()
            grouped_salary = (
                overview_salary_valid.assign(
                    GROUP_NAME=overview_salary_valid[group_column].fillna("Not Available")
                                                 .astype(str).replace("", "Not Available")
                )
                .groupby("GROUP_NAME", dropna=False)["AMOUNT"]
                .sum().nlargest(top_n).sort_values()
            )
            fig = px.bar(
                x=grouped_salary.values,
                y=grouped_salary.index.astype(str),
                orientation="h", color_discrete_sequence=["#1682ae"],
                text=["₹" + indian_number(n) for n in grouped_salary.values]
            )
            fig.update_traces(texttemplate="%{text}", textposition="outside", cliponaxis=False)
            fig.update_layout(
                height=max(310, 36 * len(grouped_salary) + 90),
                xaxis_title="Monthly Gross Salary (₹)", yaxis_title=None,
                showlegend=False, margin=dict(l=20, r=100, t=15, b=40),
                yaxis=dict(automargin=True)
            )
            # Fixed-height viewport: Top 20/30/40/50 scrolls instead of expanding the page.
            with st.container(height=365, border=False):
                st.plotly_chart(fig, use_container_width=True,
                                config={"displayModeBar": False})
            st.caption(f"Showing top {min(top_n, len(grouped_salary))} {salary_group_by.lower()} groups by monthly gross salary.")
        else:
            st.info("No salary details available for active employees.")
    with right_sal:
        st.markdown('<div class="hr-section-header">Company-wise Employees · Active</div>', unsafe_allow_html=True)
        # Use filtered active employees, independently of salary availability.
        # Company + Employee ID prevents cross-company ID collisions and double counting.
        company_people = active_emp[EMPLOYEE_KEYS].drop_duplicates(EMPLOYEE_KEYS).copy()
        company_people["COMPANY"] = (
            company_people["COMPANY"].fillna("Unknown").astype(str).str.strip()
            .replace("", "Unknown")
        )
        company_counts = company_people.groupby("COMPANY", sort=False).size()
        # Keep selected companies in a consistent order, including zero headcounts.
        chart_companies = [c for c in COMPANY_OPTIONS if not companies or c in companies]
        chart_companies += sorted(set(company_counts.index) - set(chart_companies))
        company_counts = company_counts.reindex(chart_companies, fill_value=0)
        company_total = int(company_counts.sum())

        if company_total:
            count_labels = [indian_number(int(n)) for n in company_counts.values]
            legend_labels = [
                f"{company} | {count}"
                for company, count in zip(company_counts.index, count_labels)
            ]
            fig = go.Figure(go.Pie(
                labels=legend_labels,
                values=company_counts.values,
                text=count_labels,
                customdata=list(zip(company_counts.index, count_labels)),
                hole=0.58,
                sort=False,
                direction="clockwise",
                textposition="outside",
                texttemplate="<b>%{text}</b><br>%{percent:.1%}",
                textfont=dict(size=13),
                automargin=True,
                hovertemplate=(
                    "<b>%{customdata[0]}</b><br>"
                    "Active employees: %{customdata[1]}<br>"
                    "Share of filtered total: %{percent:.1%}<extra></extra>"
                ),
            ))
            fig.update_layout(
                template="plotly_white",
                height=425,
                margin=dict(l=35, r=35, t=35, b=115),
                font=dict(family="Arial", size=11),
                showlegend=True,
                legend=dict(
                    orientation="h", x=0.5, xanchor="center",
                    y=-0.12, yanchor="top", font=dict(size=11),
                    # Keep the centre total and percentages consistent with the slices.
                    itemclick=False, itemdoubleclick=False,
                ),
                annotations=[dict(
                    x=0.5, y=0.5, xref="paper", yref="paper",
                    text=(f"<b>{indian_number(company_total)}</b><br>"
                          '<span style="font-size:11px">Active Employees</span>'),
                    showarrow=False, align="center", font=dict(size=26),
                )],
            )
            st.plotly_chart(
                fig, use_container_width=True,
                config={"displayModeBar": False}, key="overview_company_employees",
            )
        else:
            st.info("No active employees found for the selected filters and report date.")
        st.caption(
            "Unique active employees by company on the selected report date. "
            "All filters apply; employees with missing salary details are included."
        )
    st.caption("Salary figures are indicative gross earnings from open-ended salary records (TODT NULL); deductions and employer costs are excluded. Employees with conflicting entries are excluded from salary totals.")

    a,b=st.columns([1.15,1],gap="medium")
    with a:
        st.markdown('<div class="hr-section-header">Active employees · Top 12 departments</div>',unsafe_allow_html=True)
        counts=active_emp.DEPARTMENT.fillna("Unknown").value_counts().head(12).sort_values()
        if not counts.empty:
            fig=px.bar(x=counts.values,y=counts.index,orientation="h",text=counts.values,color_discrete_sequence=["#246c9b"])
            fig.update_traces(textposition="outside",cliponaxis=False,marker_line_width=0)
            fig.update_layout(xaxis_title=None,yaxis_title=None,showlegend=False,margin=dict(l=22,r=60,t=20,b=35),xaxis=dict(range=[0,max(counts.values)*1.18]))
            hr_plot(fig,370)
        else:st.info("No active employee data by department")
    with b:
        st.markdown('<div class="hr-section-header">Active employees · Zone distribution</div>',unsafe_allow_html=True)
        counts=active_emp.ZONE.fillna("Unknown").value_counts().head(10).sort_values()
        if not counts.empty:
            fig=px.bar(x=counts.values,y=counts.index,orientation="h",text=counts.values,color_discrete_sequence=["#13a49c"])
            fig.update_traces(textposition="outside",cliponaxis=False)
            fig.update_layout(xaxis_title=None,yaxis_title=None,showlegend=False,xaxis=dict(range=[0,max(counts.values)*1.2]))
            hr_plot(fig,370)
        else:st.info("No active employee data by zone")
    st.markdown('<div class="hr-section-header">Workforce movement · Monthly / Quarterly / Yearly</div>',unsafe_allow_html=True)
    interval=st.segmented_control("Show Data By",options=["M","Q","Y"],default="M",key="hr_growth_period",label_visibility="collapsed") if hasattr(st,"segmented_control") else st.radio("Show Data By",["M","Q","Y"],horizontal=True,key="hr_growth_period")
    period_code={"M":"M","Q":"Q","Y":"Y"}[interval]
    last_period=asof_ts.to_period(period_code)
    periods=pd.period_range(end=last_period,periods={"M":12,"Q":8,"Y":6}[interval],freq=period_code)
    # Counts only events up to the reporting date; omit future exits/joins.
    start_period=periods[0].start_time
    valid_join=emp.DOJ.dropna().loc[lambda d:(d>=start_period)&(d<=asof_ts)]
    valid_exit=emp.DATEOFLEAVING.dropna().loc[lambda d:(d>=start_period)&(d<=asof_ts)]
    joins=valid_join.dt.to_period(period_code).value_counts().reindex(periods,fill_value=0)
    exits=valid_exit.dt.to_period(period_code).value_counts().reindex(periods,fill_value=0)
    movements=pd.DataFrame({"Period":[str(p) for p in periods],"Joined":joins.values,"Exited":exits.values})
    movements["Net Change"]=movements["Joined"]-movements["Exited"]
    # Reconstruct closing headcount per period to show workforce growth accurately.
    closing=[]
    for period in periods:
        cutoff=min(period.end_time.normalize(),asof_ts)
        closing.append(int((emp.DOJ.notna()&(emp.DOJ<=cutoff)&(emp.DATEOFLEAVING.isna()|(emp.DATEOFLEAVING>=cutoff))).sum()))
    movements["Closing Headcount"]=closing
    fig=go.Figure()
    fig.add_trace(go.Scatter(x=movements.Period,y=movements["Closing Headcount"],mode="lines+markers+text",
        text=[indian_number(v) for v in movements["Closing Headcount"]],textposition="top center",name="Total Employees at Period End",
        line=dict(color="#136b9c",width=3),marker=dict(size=7,color="#136b9c"),textfont=dict(color="#123B70",size=11)))
    fig.update_layout(showlegend=False,xaxis_title=None,yaxis_title="Employees",margin=dict(l=20,r=55,t=36,b=45))
    hr_plot(fig,285)
    st.markdown('<div class="hr-section-header">Joinings, Exits & Net Change · Selected period</div>',unsafe_allow_html=True)
    fig=go.Figure()
    fig.add_bar(x=movements.Period,y=movements.Joined,name="Joined",marker_color="#2786ae")
    fig.add_bar(x=movements.Period,y=movements.Exited,name="Exited",marker_color="#f59e7c")
    fig.add_trace(go.Scatter(x=movements.Period,y=movements["Net Change"],name="Net Change",mode="lines+markers",
       line=dict(color="#13436f",width=2),marker=dict(size=6)))
    fig.update_layout(barmode="group",yaxis_title="Employees")
    hr_plot(fig,280)

    st.markdown('<div class="hr-section-header">Workforce profile · Age and service</div>',unsafe_allow_html=True)
    age=active_emp.AGE_GROUP.value_counts().reindex(["<25","25-30","31-40","41-50","51+"],fill_value=0)
    tenure=active_emp.SERVICE_GROUP.value_counts().reindex(["0-1 Year","1-3 Years","3-5 Years","5-10 Years","10-15 Years","15-20 Years","20-25 Years","25+ Years"],fill_value=0)
    p1,p2=st.columns(2,gap="medium")
    with p1:
        st.markdown('<div class="hr-section-header">Age distribution · Active</div>',unsafe_allow_html=True)
        fig=px.bar(x=age.index,y=age.values,color_discrete_sequence=["#2e88b2"])
        fig.update_layout(showlegend=False,xaxis_title=None,yaxis_title="Employees")
        hr_plot(fig,280)
    with p2:
        st.markdown('<div class="hr-section-header">Service tenure · Active</div>',unsafe_allow_html=True)
        fig=px.bar(x=tenure.index,y=tenure.values,color_discrete_sequence=["#21a49c"])
        fig.update_layout(showlegend=False,xaxis_title=None,yaxis_title="Employees")
        fig.update_xaxes(tickangle=-30)
        hr_plot(fig,280)

    st.markdown('<div class="hr-section-header">Which age groups are leaving?</div>',unsafe_allow_html=True)
    exited_data=emp.loc[emp.DATEOFLEAVING.notna() & (emp.DATEOFLEAVING<=asof_ts) & emp.DOB.notna()].copy()
    if not exited_data.empty:
        leaving=exited_data.DATEOFLEAVING
        dob=exited_data.DOB
        exited_data["AGE_AT_EXIT"]=(leaving.dt.year-dob.dt.year)-(
            (leaving.dt.month<dob.dt.month)|((leaving.dt.month==dob.dt.month)&(leaving.dt.day<dob.dt.day))).astype(int)
        exited_data=exited_data[(exited_data.AGE_AT_EXIT>=0)&(exited_data.AGE_AT_EXIT<=100)]
        exited_data["EXIT_AGE_GROUP"]=pd.cut(exited_data.AGE_AT_EXIT,bins=[-1,24,30,40,50,np.inf],
            labels=["<25","25-30","31-40","41-50","51+"])
        exit_age=exited_data.EXIT_AGE_GROUP.value_counts().reindex(["<25","25-30","31-40","41-50","51+"],fill_value=0)
        fig=px.bar(x=exit_age.index,y=exit_age.values,color_discrete_sequence=["#e47b5c"])
        fig.update_layout(showlegend=False,xaxis_title="Age When Leaving",yaxis_title="Employees")
        hr_plot(fig,295)
        if int(exit_age.sum()):
            group=exit_age.idxmax()
            st.markdown(f'<div class="hr-note"><b>Highest number of employees who left:</b> {escape(str(group))} age group · <b>{indian_number(int(exit_age.max()))}</b> employees ({exit_age.max()/exit_age.sum():.1%} of exits with valid DOB). This is the number who left, not the percentage of each age group.</div>',unsafe_allow_html=True)
    else:
        st.info("No employee exits with valid DOB for the selected filters and as-of date.")

elif page in ("New Joiners", "Exit Insights"):
    # Dates control the event window; global filters above also apply to both reports.
    asof_ts = pd.Timestamp(asof).normalize()
    default_start = asof_ts.replace(month=1, day=1)
    st.markdown('<div class="hr-section-header">' +
                ("New Employee Joining Insights" if page == "New Joiners" else "Employee Exit Insights") +
                '</div>', unsafe_allow_html=True)
    left_date, right_date, interval_col = st.columns([1, 1, 1.2], gap="small")
    period_start = left_date.date_input("From Date", value=default_start.date(),
                                      max_value=asof, key=f"hr_{page}_from")
    period_end = right_date.date_input("To Date", value=asof,
                                     max_value=asof, key=f"hr_{page}_to")
    cadence = interval_col.selectbox("Trend", ["Monthly", "Quarterly", "Yearly"],
                                     key=f"hr_{page}_cadence")
    if period_start > period_end:
        st.warning("From Date cannot be after To Date. Please change the period.")
        st.stop()
    start_ts, end_ts = pd.Timestamp(period_start), pd.Timestamp(period_end)
    event_field = "DOJ" if page == "New Joiners" else "DATEOFLEAVING"
    people = emp.loc[emp[event_field].between(start_ts, end_ts)].copy()
    people = people.drop_duplicates(EMPLOYEE_KEYS)
    # A leaving date is the recorded last working date (LWD); it is not the resignation date.
    if page == "New Joiners":
        active_joiners = people.ACTIVE_HEADCOUNT.eq(1)
        exited_joiners = people.DATEOFLEAVING.notna() & people.DATEOFLEAVING.lt(asof_ts)
        potential_rejoiners = employee_key_mask(people, rejoining)
        hr_metric_grid([
            ("New Joiners", indian_number(len(people)), "DOJ within selected dates"),
            ("Still Active", indian_number(int(active_joiners.sum())), "Working on report date"),
            ("Exited After Joining", indian_number(int(exited_joiners.sum())), "LWD before report date"),
            ("Possible Rejoining Employees", indian_number(int(potential_rejoiners.sum())), "Matched to another employment record"),
        ])
        st.caption("Joining count includes recorded rejoinings as separate employment records. 'Still Active' includes notice-period employees.")
    else:
        people["TENURE_AT_EXIT_DAYS"] = (people.DATEOFLEAVING - people.DOJ).dt.days
        valid_tenure = people.TENURE_AT_EXIT_DAYS.ge(0) & people.TENURE_AT_EXIT_DAYS.notna()
        early_exits = valid_tenure & people.TENURE_AT_EXIT_DAYS.lt(365)
        avg_years = people.loc[valid_tenure, "TENURE_AT_EXIT_DAYS"].mean() / 365.25 if valid_tenure.any() else float("nan")
        hr_metric_grid([
            ("Employees Exited", indian_number(len(people)), "Recorded LWD within selected dates"),
            ("Early Exits (< 1 Year)", indian_number(int(early_exits.sum())), "Exited within 365 days of DOJ"),
            ("Average Tenure at Exit", f"{avg_years:.1f} years" if pd.notna(avg_years) else "—", "Based on valid DOJ and LWD"),
            ("Leaving Date Not Updated", indian_number(int(emp.STATUS.eq("RESIGNED - LWD PENDING").sum())), "Resigned employees missing LWD (all dates)"),
        ])
        st.caption("Exits use Last Working Date (LWD), not resignation date. Future LWDs are not included; missing LWDs cannot be counted as exits.")

    if people.empty:
        st.info("No " + ("joinings" if page == "New Joiners" else "exits") +
                " found for the selected dates and global filters.")
    else:
        freq = {"Monthly": "M", "Quarterly": "Q", "Yearly": "Y"}[cadence]
        all_periods = pd.period_range(start=start_ts.to_period(freq), end=end_ts.to_period(freq), freq=freq)
        counts = people[event_field].dt.to_period(freq).value_counts().reindex(all_periods, fill_value=0)
        movements = pd.DataFrame({"Period": counts.index.astype(str), "Employees": counts.to_numpy()})
        st.markdown('<div class="hr-section-header">' + cadence + ' Trend</div>', unsafe_allow_html=True)
        trend_fig = px.bar(movements, x="Period", y="Employees",
                           color_discrete_sequence=["#1682ae" if page == "New Joiners" else "#ea795e"])
        trend_fig.update_layout(showlegend=False, xaxis_title=None, yaxis_title="Employees")
        hr_plot(trend_fig, 290)

        st.markdown('<div class="hr-section-header">Where Are Employees ' +
                    ('Joining?' if page == "New Joiners" else 'Leaving From?') +
                    '</div>', unsafe_allow_html=True)
        breakdowns = [("Company", "COMPANY"), ("Zone", "ZONE"),
                      ("Branch", "BRANCH"), ("Department", "DEPARTMENT")]
        a, b = st.columns(2, gap="medium")
        for i, (label, field) in enumerate(breakdowns):
            with (a if i % 2 == 0 else b):
                st.markdown(f'<div class="hr-section-header">{label}-wise {"Joinings" if page == "New Joiners" else "Exits"}</div>',
                            unsafe_allow_html=True)
                grouped = people[field].fillna("Unknown").replace("", "Unknown").value_counts().head(12).sort_values()
                fig = px.bar(x=grouped.values, y=grouped.index.astype(str), orientation="h",
                             color_discrete_sequence=["#178aad" if page == "New Joiners" else "#e78a65"])
                fig.update_layout(showlegend=False, xaxis_title="Employees", yaxis_title=None,
                                  margin=dict(l=18, r=75, t=20, b=25))
                hr_plot(fig, max(270, 29 * len(grouped) + 90))

        if page == "Exit Insights":
            st.markdown('<div class="hr-section-header">Exit Tenure Analysis</div>', unsafe_allow_html=True)
            tenure_labels = ["< 3 Months", "3–6 Months", "6–12 Months", "1–3 Years", "3–5 Years", "5+ Years"]
            days = people.loc[valid_tenure, "TENURE_AT_EXIT_DAYS"]
            tenure_bands = pd.cut(days, bins=[-1, 89, 179, 364, 1094, 1825, float("inf")],
                                  labels=tenure_labels)
            tenure_count = tenure_bands.value_counts().reindex(tenure_labels, fill_value=0)
            fig = px.bar(x=tenure_count.index.astype(str), y=tenure_count.values,
                         color_discrete_sequence=["#d67e57"])
            fig.update_layout(showlegend=False, xaxis_title="Tenure at exit", yaxis_title="Employees")
            hr_plot(fig, 290)
            people["TENURE_AT_EXIT_YEARS"] = (people["TENURE_AT_EXIT_DAYS"] / 365.25).round(2)
            people.loc[~valid_tenure, "TENURE_AT_EXIT_YEARS"] = np.nan
            if (~valid_tenure).any():
                st.caption(f"{int((~valid_tenure).sum())} exit record(s) have missing or inconsistent joining dates; excluded from tenure calculations.")

        st.markdown('<div class="hr-section-header">Employee-wise ' +
                    ('New Joiners' if page == "New Joiners" else 'Exit Details') +
                    '</div>', unsafe_allow_html=True)
        search_term = st.text_input("Find by employee code or name", key=f"hr_{page}_search")
        if search_term.strip():
            matched = (people.EMPNAME.fillna("").astype(str).str.contains(search_term.strip(), case=False, regex=False) |
                       people.EMPCODE.fillna("").astype(str).str.contains(search_term.strip(), case=False, regex=False))
            people = people.loc[matched].copy()
        base_cols = ["COMPANY", "EMPCODE", "EMPNAME", "ZONE", "BRANCH", "DEPARTMENT", "GENDER", "DOJ"]
        if page == "New Joiners":
            table_cols = base_cols + ["RESIGNDT", "DATEOFLEAVING", "STATUS"]
            filename = "hr_new_joiners"
        else:
            table_cols = base_cols + ["RESIGNDT", "DATEOFLEAVING", "TENURE_AT_EXIT_YEARS"]
            filename = "hr_employee_exits"
        table = people[table_cols].sort_values(event_field, ascending=False)
        if "TENURE_AT_EXIT_YEARS" in table:
            table = table.rename(columns={"TENURE_AT_EXIT_YEARS": "Years Worked at Exit"})
        show_employee_table(table)
        download_csv(table, filename)

elif page=="Salary & Costs":
    st.markdown('<div class="hr-section-header">Current Gross Salary · TODT is NULL</div>', unsafe_allow_html=True)
    st.caption("Current gross salary includes Basic, HRA and allowances only. PF, ESI, gratuity and other deductions are not included.")
    names = emp[["COMPANY", "EMPLOYEEID", "EMPCODE", "EMPNAME", "ZONE", "BRANCH", "DEPARTMENT", "DOJ", "ACTIVE_HEADCOUNT"]].drop_duplicates(EMPLOYEE_KEYS)
    clean = snapshot.loc[~snapshot.AMBIGUOUS_RECORD].copy()
    conflicted_keys = snapshot.loc[snapshot.AMBIGUOUS_RECORD, EMPLOYEE_KEYS]
    clean = clean.loc[~employee_key_mask(clean, conflicted_keys)].copy()
    employee_gross = clean.groupby(EMPLOYEE_KEYS, as_index=False)["AMOUNT"].sum().rename(columns={"AMOUNT": "GROSS_SALARY"})
    details = names.merge(employee_gross, on=EMPLOYEE_KEYS, how="left")
    details["HAS_CURRENT_STRUCTURE"] = details.GROSS_SALARY.notna()
    details["GROSS_SALARY"] = details.GROSS_SALARY.astype(float)
    current = details.loc[details.ACTIVE_HEADCOUNT.eq(1)].copy()
    valid = current.loc[current.HAS_CURRENT_STRUCTURE].copy()
    total = float(valid.GROSS_SALARY.sum())
    st.markdown('<div class="hr-kpi-grid">' + ''.join([
        hr_metric_html("Monthly Gross Salary", "₹" + indian_number(total), "Active employees with salary records"),
        hr_metric_html("Yearly Gross Salary", "₹" + indian_number(total * 12), "Monthly gross multiplied by 12"),
        hr_metric_html("Average Monthly Gross", "₹" + indian_number(valid.GROSS_SALARY.mean()) if len(valid) else "—", "Per active employee with salary details"),
        hr_metric_html("Employees With Salary Details", indian_number(len(valid)), f"{len(current):,} active employees"),
        hr_metric_html("Employees Missing Salary Details", indian_number(len(current)-len(valid)), "Salary details need to be checked"),
    ]) + '</div>', unsafe_allow_html=True)
    conflicts = snapshot.loc[snapshot.AMBIGUOUS_RECORD]
    if not conflicts.empty:
        st.warning(f"{len(conflicts)} employee salary records have different amounts for the same start date. These employees are not included in gross salary totals until checked.")

    left, right = st.columns(2, gap="medium")
    with left:
        st.markdown('<div class="hr-section-header">Department-wise Monthly Gross</div>', unsafe_allow_html=True)
        if not valid.empty:
            d = valid.groupby("DEPARTMENT", dropna=False).GROSS_SALARY.sum().nlargest(10).sort_values()
            fig = px.bar(x=d.values, y=d.index.astype(str), orientation="h", color_discrete_sequence=["#1682ae"])
            fig.update_layout(xaxis_title="Monthly Gross Salary (₹)", yaxis_title=None, showlegend=False)
            hr_plot(fig, 330)
        else:
            st.info("No active employees with an open-ended gross structure.")
    with right:
        st.markdown('<div class="hr-section-header">Branch-wise Monthly Gross</div>', unsafe_allow_html=True)
        if not valid.empty:
            d = valid.groupby("BRANCH", dropna=False).GROSS_SALARY.sum().nlargest(10).sort_values()
            fig = px.bar(x=d.values, y=d.index.astype(str), orientation="h", color_discrete_sequence=["#20a79e"])
            fig.update_layout(xaxis_title="Monthly Gross Salary (₹)", yaxis_title=None, showlegend=False)
            hr_plot(fig, 330)
        else:
            st.info("No branch-level salary data available.")

    left, right = st.columns(2, gap="medium")
    with left:
        st.markdown('<div class="hr-section-header">Gross Salary Distribution · Active Workforce</div>', unsafe_allow_html=True)
        if not valid.empty:
            ranges = [0, 15000, 25000, 40000, 60000, 100000, float("inf")]
            labels = ["Under 15k", "15–25k", "25–40k", "40–60k", "60k–1L", "1L+"]
            band = pd.cut(valid.GROSS_SALARY, bins=ranges, labels=labels, include_lowest=True, right=False)
            counts = band.value_counts().reindex(labels, fill_value=0)
            fig = px.bar(x=counts.index.astype(str), y=counts.values, color_discrete_sequence=["#4567ba"])
            fig.update_layout(xaxis_title="Monthly Gross Salary Range (₹)", yaxis_title="Employees")
            hr_plot(fig, 300)
    with right:
        st.markdown('<div class="hr-section-header">Current Gross · Earning Components</div>', unsafe_allow_html=True)
        if not valid.empty:
            components = clean.loc[employee_key_mask(clean, valid)].groupby("SALARY_HEAD_CLEAN").AMOUNT.sum().sort_values(ascending=False)
            fig = px.bar(x=components.index, y=components.values, color_discrete_sequence=["#6e64b5"])
            fig.update_layout(xaxis_title=None, yaxis_title="Monthly Gross Salary (₹)")
            hr_plot(fig, 300)

    st.markdown('<div class="hr-section-header">Employee-wise Current Gross Salary</div>', unsafe_allow_html=True)
    table = details[["COMPANY", "EMPLOYEEID", "EMPCODE", "EMPNAME", "ZONE", "BRANCH", "DEPARTMENT", "DOJ", "ACTIVE_HEADCOUNT", "GROSS_SALARY", "HAS_CURRENT_STRUCTURE"]].sort_values("GROSS_SALARY", ascending=False)
    show_employee_table(table)
    download_csv(table, "employee_current_gross_salary")

    st.markdown('<div class="hr-section-header">Employee Salary History · FROMDT to TODT</div>', unsafe_allow_html=True)
    options = names[["COMPANY", "EMPLOYEEID", "EMPCODE", "EMPNAME"]].copy()
    options["DISPLAY"] = (
        options.COMPANY.fillna("").astype(str) + " | "
        + options.EMPCODE.fillna("").astype(str) + " | "
        + options.EMPNAME.fillna("").astype(str) + " | ID: "
        + options.EMPLOYEEID.astype(str)
    )
    selected = st.selectbox("Select an employee", options.DISPLAY.tolist() if len(options) else ["No Employees Found"], key="salary_history_employee")
    if len(options):
        selected_employee = options.loc[options.DISPLAY.eq(selected), EMPLOYEE_KEYS]
        periods = gross_salary_history(salary.loc[employee_key_mask(salary, selected_employee)])
        if not periods.empty:
            periods = periods.sort_values(["FROMDT", "TODT"], na_position="last").copy()
            # Compare each recorded gross structure with its immediately preceding period.
            periods["INCREASE_AMOUNT"] = periods["GROSS_SALARY"].diff()
            periods["INCREASE_PERCENT"] = periods["GROSS_SALARY"].pct_change(fill_method=None).mul(100)
            periods.loc[periods["GROSS_SALARY"].shift().eq(0), "INCREASE_PERCENT"] = np.nan
            periods["CHANGE_LABEL"] = [
                "First record" if pd.isna(change) else
                ("+₹" + indian_number(change) if change > 0 else
                 "-₹" + indian_number(abs(change)) if change < 0 else "No change")
                for change in periods["INCREASE_AMOUNT"]
            ]
            show_employee_table(periods.drop(columns=["CHANGE_LABEL"]))
            download_csv(periods.drop(columns=["CHANGE_LABEL"]), "employee_gross_salary_history")
            labels = [
                f"₹{indian_number(gross)}<br>({change})" if i else f"₹{indian_number(gross)}<br>(First record)"
                for i, (gross, change) in enumerate(zip(periods["GROSS_SALARY"], periods["CHANGE_LABEL"]))
            ]
            fig = go.Figure()
            fig.add_trace(go.Scatter(
                x=periods["FROMDT"], y=periods["GROSS_SALARY"],
                mode="lines+markers+text", text=labels, textposition="top center",
                name="Gross Salary", line=dict(color="#19659b", width=3),
                marker=dict(size=9, color="#19659b"),
                textfont=dict(color="#123B70", size=11),
                customdata=np.column_stack(([indian_number(v) for v in periods["GROSS_SALARY"]], periods["CHANGE_LABEL"])),
                hovertemplate="Date: %{x|%d %b %Y}<br>Gross salary: ₹%{customdata[0]}<br>Change: %{customdata[1]}<extra></extra>"
            ))
            fig.update_layout(xaxis_title="Salary Start Date", yaxis_title="Gross Salary (₹)",
                              height=350, margin=dict(l=25, r=35, t=65, b=35),
                              showlegend=False)
            st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
            st.caption("Each salary period is shown separately. Current gross salary uses only salary records without an end date.")
        else:
            st.info("This employee has no mapped salary earnings history.")


elif page=="Gratuity Analysis":
    st.markdown('<div class="hr-section-header">Gratuity Analysis · Employee-wise Estimated Exposure</div>', unsafe_allow_html=True)
    control_a, control_b, control_c = st.columns([1, 1, 2], gap="small")
    ceiling = control_a.number_input("Maximum payout cap (₹)", min_value=0, max_value=100000000,
                                     value=2000000, step=100000, key="hr_gratuity_cap")
    near_months = control_b.selectbox("Eligibility approaching in", [3, 6, 12, 24], index=2,
                                      format_func=lambda x: f"{x} months", key="hr_gratuity_near")
    include_exited = control_c.checkbox("Include exited employees in report (payment status unverified)", value=False,
                                       key="hr_gratuity_exited")
    report = make_gratuity_report(emp, salary, asof, cap=ceiling)
    if not include_exited and not report.empty:
        report = report.loc[report.ACTIVE_HEADCOUNT.eq(1)].copy()
    if report.empty:
        st.info("No employees found for selected filters and report date.")
    else:
        valid = report.loc[report.ESTIMATED_EXPOSURE.notna()]
        eligible = report.loc[report.ELIGIBLE_STANDARD & report.ESTIMATED_EXPOSURE.notna()]
        pending = report.loc[~report.ELIGIBLE_STANDARD & report.ESTIMATED_EXPOSURE.notna()]
        near_cutoff = pd.Timestamp(asof) + pd.DateOffset(months=near_months)
        near = report.loc[report.ACTIVE_HEADCOUNT.eq(1) & ~report.ELIGIBLE_STANDARD &
                          report.FIFTH_ANNIVERSARY.between(pd.Timestamp(asof), near_cutoff)]
        # Select a KPI to see the underlying employee records in the detail panel.
        kpi_items = [
            ("Eligible for Gratuity", indian_number(len(eligible)), eligible),
            ("Estimated Eligible Gratuity", "₹" + indian_number(eligible.ESTIMATED_EXPOSURE.sum()), eligible),
            ("Future Service Exposure", "₹" + indian_number(pending.ESTIMATED_EXPOSURE.sum()), pending),
            ("Nearing 5 Years", indian_number(len(near)), near),
        ]
        if st.session_state.get("gratuity_kpi_active") not in [item[0] for item in kpi_items]:
            st.session_state["gratuity_kpi_active"] = "Eligible for Gratuity"
        kpi_columns = st.columns(4, gap="small")
        for holder, (kpi_name, kpi_value, _) in zip(kpi_columns, kpi_items):
            with holder:
                chosen = st.session_state["gratuity_kpi_active"] == kpi_name
                if st.button(f"{kpi_name}\n\n{kpi_value}", key="gratuity_kpi_" + kpi_name.lower().replace(" ", "_"),
                             type="primary" if chosen else "secondary", use_container_width=True):
                    st.session_state["gratuity_kpi_active"] = kpi_name
                    st.rerun()
        active_kpi = st.session_state["gratuity_kpi_active"]
        selected = next(data for name, _, data in kpi_items if name == active_kpi)
        with st.container(border=True):
            st.markdown(f"**{active_kpi} — Employee Details ({len(selected):,})**")
            detail_cols = ["COMPANY", "EMPCODE", "EMPNAME", "ZONE", "BRANCH", "DEPARTMENT",
                           "DOJ", "SERVICE_YEARS_EXACT", "BASIC SALARY", "GROSS_MAPPED",
                           "GRATUITY_WAGES_PROXY", "CALC_YEARS", "ESTIMATED_EXPOSURE",
                           "FIFTH_ANNIVERSARY", "GRATUITY_STATUS"]
            detail = selected[detail_cols].rename(columns={
                "COMPANY": "Company", "EMPCODE": "Employee Code", "EMPNAME": "Employee Name",
                "ZONE": "Zone", "BRANCH": "Branch", "DEPARTMENT": "Department",
                "DOJ": "Joining Date", "SERVICE_YEARS_EXACT": "Service (Years)",
                "BASIC SALARY": "Basic Salary (₹)", "GROSS_MAPPED": "Gross Salary (₹)",
                "GRATUITY_WAGES_PROXY": "Gratuity Wages (₹)", "CALC_YEARS": "Formula Years",
                "ESTIMATED_EXPOSURE": "Estimated Gratuity (₹)",
                "FIFTH_ANNIVERSARY": "5-Year Completion Date", "GRATUITY_STATUS": "Status",
            }).sort_values("Estimated Gratuity (₹)", ascending=False, na_position="last")
            st.dataframe(detail, use_container_width=True, hide_index=True,
                         column_config={
                             "Basic Salary (₹)": st.column_config.NumberColumn(format="₹%.2f"),
                             "Gross Salary (₹)": st.column_config.NumberColumn(format="₹%.2f"),
                             "Gratuity Wages (₹)": st.column_config.NumberColumn(format="₹%.2f"),
                             "Estimated Gratuity (₹)": st.column_config.NumberColumn(format="₹%.2f"),
                         })
            st.download_button("Download Selected KPI (CSV)",
                               detail.to_csv(index=False).encode("utf-8-sig"),
                               file_name="gratuity_" + active_kpi.lower().replace(" ", "_") + ".csv",
                               mime="text/csv", key="gratuity_kpi_csv")
        a,b = st.columns(2, gap="medium")
        with a:
            st.markdown('<div class="hr-section-header">Estimated Gratuity Exposure by Company</div>',unsafe_allow_html=True)
            data = valid.groupby("COMPANY", dropna=False).ESTIMATED_EXPOSURE.sum().sort_values()
            if len(data):
                fig=px.bar(x=data.values, y=data.index.astype(str), orientation="h", color_discrete_sequence=["#1682ae"])
                fig.update_layout(xaxis_title="Estimated exposure (₹)", yaxis_title=None, showlegend=False)
                hr_plot(fig,300)
            else:st.info("No usable salary records")
        with b:
            st.markdown('<div class="hr-section-header">Standard Eligibility Breakdown</div>',unsafe_allow_html=True)
            grouped=report.GRATUITY_STATUS.value_counts()
            fig=px.bar(x=grouped.index.astype(str), y=grouped.values, color_discrete_sequence=["#20a79e"])
            fig.update_layout(xaxis_title=None,yaxis_title="Employees",showlegend=False)
            fig.update_xaxes(tickangle=-20)
            hr_plot(fig,300)
        st.markdown('<div class="hr-section-header">Employee-wise Gratuity Working</div>',unsafe_allow_html=True)
        q=st.text_input("Search employee name or code", key="hr_gratuity_search")
        shown=report.copy()
        if q.strip():
            match=(shown.EMPNAME.fillna("").astype(str).str.contains(q.strip(), case=False, regex=False) |
                   shown.EMPCODE.fillna("").astype(str).str.contains(q.strip(), case=False, regex=False))
            shown=shown.loc[match].copy()
        columns=["COMPANY","EMPCODE","EMPNAME","ZONE","BRANCH","DEPARTMENT","DOJ","DATEOFLEAVING",
                 "CUTOFF_DATE","SERVICE_YEARS_EXACT","CALC_YEARS","BASIC SALARY","GROSS_MAPPED",
                 "GRATUITY_WAGES_PROXY","ELIGIBLE_STANDARD","ESTIMATED_EXPOSURE","GRATUITY_STATUS",
                 "SALARY_ISSUE","WAGES_NEED_REVIEW","FIFTH_ANNIVERSARY"]
        formatted=shown[columns].rename(columns={
            "CUTOFF_DATE":"Calculation Date", "SERVICE_YEARS_EXACT":"Years of Service (Approx)",
            "CALC_YEARS":"Years for Formula", "BASIC SALARY":"Monthly Basic (₹)",
            "GROSS_MAPPED":"Mapped Gross (₹)","GRATUITY_WAGES_PROXY":"Gratuity Wage Proxy (₹)",
            "ELIGIBLE_STANDARD":"5-Year Eligibility", "ESTIMATED_EXPOSURE":"Estimated Gratuity (₹)",
            "GRATUITY_STATUS":"Gratuity Status","SALARY_ISSUE":"Data Issue",
            "WAGES_NEED_REVIEW":"50% Wage Floor Used", "FIFTH_ANNIVERSARY":"Standard Eligibility Date"
        }).sort_values("Estimated Gratuity (₹)",ascending=False,na_position="last")
        money_cols=["Monthly Basic (₹)","Mapped Gross (₹)","Gratuity Wage Proxy (₹)","Estimated Gratuity (₹)"]
        display=formatted.copy()
        for c in money_cols:
            display[c]=display[c].map(lambda v: indian_number(v,2))
        show_employee_table(display)
        st.download_button("Download Gratuity Working (CSV)",
            data=formatted.to_csv(index=False).encode("utf-8-sig"),
            file_name="sugam_gratuity_analysis.csv",mime="text/csv",key="hr_gratuity_download")

elif page=="Monthly Salary":
    st.markdown('<div class="hr-section-header">Month-wise Salary Insights</div>', unsafe_allow_html=True)
    st.caption("Based on processed salary sheets (same logic as the salary-sheet procedure). "
               "Company / Zone / Branch / Department / Gender filters above apply here too.")
    ms_end = pd.Timestamp(asof).to_period("M")
    ms_options = [ms_end - i for i in range(23, -1, -1)]
    ms_fc = st.columns([1, 1, 2.6], gap="small")
    ms_from = ms_fc[0].selectbox("From month", ms_options, index=18,
                                 format_func=lambda p: p.strftime("%b %Y"), key="hr_msal_from")
    ms_to = ms_fc[1].selectbox("To month", ms_options, index=23,
                               format_func=lambda p: p.strftime("%b %Y"), key="hr_msal_to")
    ms_periods = [p for p in ms_options if ms_from <= p <= ms_to]
    if not ms_periods:
        st.warning("'From month' must be on or before 'To month'.")
        st.stop()
    if len(ms_periods) > 12:
        st.warning("Please select at most 12 months at a time.")
        st.stop()

    # Load only the selected months and companies; each company-month is cached for 1 hour.
    ms_companies = list(companies) if companies else list(COMPANY_OPTIONS)
    ms_jobs = [(c, p) for p in ms_periods for c in ms_companies]
    ms_frames, ms_errors = [], []
    ms_bar = st.progress(0.0, text="Loading salary sheets...")
    for n, (c, p) in enumerate(ms_jobs, 1):
        try:
            part = load_monthly_salary(c, p.year, p.month)
            if len(part):
                ms_frames.append(part)
        except Exception as exc:
            # pandas/SQLAlchemy wrap the real DB error together with the whole SQL text.
            # Walk to the innermost cause so only the database's own message is shown.
            root = exc
            while root.__cause__ is not None or (root.__context__ is not None and not root.__suppress_context__):
                root = root.__cause__ or root.__context__
            reason = " ".join(str(root).split())[:400]
            ms_errors.append(f"{c} · {p.strftime('%b %Y')}: {reason}")
        ms_bar.progress(n / len(ms_jobs), text=f"Loading salary sheets... {n}/{len(ms_jobs)}")
    ms_bar.empty()
    if ms_errors:
        st.warning(f"{len(ms_errors)} company-month(s) could not be loaded. Totals below exclude them.")
        with st.expander("Technical error"):
            st.code("\n".join(ms_errors))
    if not ms_frames:
        st.info("No processed salary found for the selected months.")
        st.stop()

    ms = prepare_monthly(pd.concat(ms_frames, ignore_index=True))
    ms = ms.loc[employee_key_mask(ms, emp)].copy()  # applies every dashboard filter
    ms = ms.merge(emp[EMPLOYEE_KEYS + ["ZONE", "BRANCH", "DEPARTMENT"]].drop_duplicates(EMPLOYEE_KEYS),
                  on=EMPLOYEE_KEYS, how="left")
    for col in ["ZONE", "BRANCH", "DEPARTMENT"]:
        ms[col] = ms[col].fillna("Unknown").astype(str)
    if ms.empty:
        st.info("No salary records match the selected filters.")
        st.stop()
    ms["MONTH"] = ms.SALARY_MONTH.dt.strftime("%b %Y")

    monthly = ms.groupby("SALARY_MONTH").agg(
        EMPLOYEES=("EMPLOYEEID", "size"), GROSS=("GROSS", "sum"), EARNEDGROSS=("EARNEDGROSS", "sum"),
        TOTALDEDUCTION=("TOTALDEDUCTION", "sum"), NETSALARY=("NETSALARY", "sum"),
        LOPSALARY=("LOPSALARY", "sum"), ARREAR_AMOUNT=("ARREAR_AMOUNT", "sum"),
        HOLD_COUNT=("ON_HOLD", "sum"), NET_ON_HOLD=("NET_ON_HOLD", "sum"),
        JOINED=("JOINED_IN_MONTH", "sum"), LEFT=("LEFT_IN_MONTH", "sum"),
    ).sort_index()
    monthly["PAID_EMPLOYEES"] = monthly.EMPLOYEES - monthly.HOLD_COUNT
    monthly["AVG_NET"] = (monthly.NETSALARY / monthly.PAID_EMPLOYEES.replace(0, np.nan)).fillna(0)
    monthly["NET_CHANGE"] = monthly.NETSALARY.diff()
    monthly["NET_CHANGE_PCT"] = monthly.NETSALARY.pct_change().replace([np.inf, -np.inf], np.nan) * 100
    monthly["LABEL"] = monthly.index.strftime("%b %Y")
    ms_labels = list(monthly.LABEL)
    missing_months = [p.strftime("%b %Y") for p in ms_periods if p.strftime("%b %Y") not in ms_labels]
    if missing_months:
        st.caption("No salary processed for: " + ", ".join(missing_months))

    # ---- KPIs: latest month vs previous month ----
    cur = monthly.iloc[-1]
    prv = monthly.iloc[-2] if len(monthly) > 1 else None

    def vs_prev(col):
        if prv is None or not prv[col]:
            return cur.LABEL
        return f"{(cur[col] / prv[col] - 1) * 100:+.1f}% vs {prv.LABEL}"

    hr_metric_grid([
        ("Gross Salary Earned", "₹" + indian_number(cur.EARNEDGROSS), vs_prev("EARNEDGROSS")),
        ("Total Deductions", "₹" + indian_number(cur.TOTALDEDUCTION), vs_prev("TOTALDEDUCTION")),
        ("Net Salary Payable", "₹" + indian_number(cur.NETSALARY), vs_prev("NETSALARY")),
        ("Employees On Salary Sheet", indian_number(cur.EMPLOYEES), vs_prev("EMPLOYEES")),
        ("Avg Net per Employee", "₹" + indian_number(cur.AVG_NET), "Net / employees not on hold"),
        ("LOP Deduction", "₹" + indian_number(cur.LOPSALARY), "Gross minus earned gross"),
        ("Arrears Paid", "₹" + indian_number(cur.ARREAR_AMOUNT), cur.LABEL),
        ("Salary On Hold", "₹" + indian_number(cur.NET_ON_HOLD), f"{int(cur.HOLD_COUNT)} employees · {cur.LABEL}"),
    ])
    st.caption(f"KPI cards show {cur.LABEL}, compared with the previous month in the selected range.")

    lakh = lambda s: (s / 1e5).round(2)

    # ---- Trend charts ----
    t1, t2 = st.columns(2, gap="medium")
    with t1:
        st.markdown('<div class="hr-section-header">Net Salary Payable by Month</div>', unsafe_allow_html=True)
        fig = px.bar(x=monthly.LABEL, y=lakh(monthly.NETSALARY), color_discrete_sequence=["#1682ae"],
                     text=[f"{v:,.2f}" for v in lakh(monthly.NETSALARY)])
        fig.update_traces(textposition="outside", cliponaxis=False)
        fig.update_layout(showlegend=False)
        fig.update_xaxes(categoryorder="array", categoryarray=ms_labels)
        msal_plot(fig, 320)
    with t2:
        st.markdown('<div class="hr-section-header">Gross vs Deductions vs Net</div>', unsafe_allow_html=True)
        trend = pd.DataFrame({"Month": monthly.LABEL, "Earned Gross": lakh(monthly.EARNEDGROSS),
                              "Deductions": lakh(monthly.TOTALDEDUCTION), "Net Salary": lakh(monthly.NETSALARY)})
        fig = px.line(trend.melt("Month", var_name="Type", value_name="Lakh"), x="Month", y="Lakh",
                      color="Type", markers=True,
                      color_discrete_map={"Earned Gross": "#1682ae", "Deductions": "#e18e54", "Net Salary": "#20a79e"})
        fig.update_xaxes(categoryorder="array", categoryarray=ms_labels)
        msal_plot(fig, 320)

    # ---- Earnings / deductions mix ----
    def head_mix(groups):
        mix = pd.DataFrame({name: ms.groupby("SALARY_MONTH")[cols].sum().sum(axis=1)
                            for name, cols in groups.items()}).sort_index()
        mix = mix.loc[:, mix.abs().sum() > 0]
        mix.index = mix.index.strftime("%b %Y")
        return (mix / 1e5).round(2).rename_axis("Month").reset_index().melt("Month", var_name="Head", value_name="Lakh")

    m1, m2 = st.columns(2, gap="medium")
    with m1:
        st.markdown('<div class="hr-section-header">Earnings Mix by Month</div>', unsafe_allow_html=True)
        fig = px.bar(head_mix(MSAL_EARN_GROUPS), x="Month", y="Lakh", color="Head", barmode="stack")
        fig.update_xaxes(categoryorder="array", categoryarray=ms_labels)
        msal_plot(fig, 340)
    with m2:
        st.markdown('<div class="hr-section-header">Deductions Mix by Month</div>', unsafe_allow_html=True)
        fig = px.bar(head_mix(MSAL_DED_GROUPS), x="Month", y="Lakh", color="Head", barmode="stack")
        fig.update_xaxes(categoryorder="array", categoryarray=ms_labels)
        msal_plot(fig, 340)

    # ---- Month-wise comparison by group ----
    st.markdown('<div class="hr-section-header">Net Salary by Month - Group Comparison</div>', unsafe_allow_html=True)
    ms_dims = {"Company": "COMPANY", "Zone": "ZONE", "Branch": "BRANCH", "Department": "DEPARTMENT"}
    ms_dim_label = st.selectbox("Compare by", list(ms_dims), index=0, key="hr_msal_group_by")
    ms_dim = ms_dims[ms_dim_label]
    top_groups = ms.groupby(ms_dim).NETSALARY.sum().nlargest(8).index
    grp = ms.assign(GROUP=np.where(ms[ms_dim].isin(top_groups), ms[ms_dim], "Others"))
    grp = grp.groupby(["MONTH", "GROUP"], as_index=False).NETSALARY.sum()
    grp["Lakh"] = lakh(grp.NETSALARY)
    fig = px.bar(grp, x="MONTH", y="Lakh", color="GROUP", barmode="stack", labels={"MONTH": "Month", "GROUP": ms_dim_label})
    fig.update_xaxes(categoryorder="array", categoryarray=ms_labels)
    msal_plot(fig, 360)
    st.caption("Top 8 groups by net salary in the selected range are shown; the rest are combined as Others.")

    # ---- LOP, arrears and people movement ----
    l1, l2 = st.columns(2, gap="medium")
    with l1:
        st.markdown('<div class="hr-section-header">LOP Deduction & Arrears by Month</div>', unsafe_allow_html=True)
        la = pd.DataFrame({"Month": monthly.LABEL, "LOP Deduction": lakh(monthly.LOPSALARY),
                           "Arrears Paid": lakh(monthly.ARREAR_AMOUNT)})
        fig = px.bar(la.melt("Month", var_name="Type", value_name="Lakh"), x="Month", y="Lakh",
                     color="Type", barmode="group",
                     color_discrete_map={"LOP Deduction": "#e18e54", "Arrears Paid": "#1e799d"})
        fig.update_xaxes(categoryorder="array", categoryarray=ms_labels)
        msal_plot(fig, 320)
    with l2:
        st.markdown('<div class="hr-section-header">Salary Sheet Headcount, Joiners & Leavers</div>', unsafe_allow_html=True)
        hc = pd.DataFrame({"Month": monthly.LABEL, "Employees": monthly.EMPLOYEES,
                           "Joined": monthly.JOINED, "Left": monthly.LEFT})
        fig = px.bar(hc.melt("Month", var_name="Type", value_name="Count"), x="Month", y="Count",
                     color="Type", barmode="group",
                     color_discrete_map={"Employees": "#1682ae", "Joined": "#20a79e", "Left": "#e18e54"})
        fig.update_xaxes(categoryorder="array", categoryarray=ms_labels)
        msal_plot(fig, 320, money_axis=False)

    # ---- Month-wise summary table ----
    st.markdown('<div class="hr-section-header">Month-wise Summary</div>', unsafe_allow_html=True)
    summary = monthly.reset_index(drop=True)[
        ["LABEL", "EMPLOYEES", "HOLD_COUNT", "JOINED", "LEFT", "GROSS", "EARNEDGROSS", "LOPSALARY",
         "ARREAR_AMOUNT", "TOTALDEDUCTION", "NETSALARY", "NET_CHANGE", "NET_CHANGE_PCT", "AVG_NET"]
    ].rename(columns={
        "LABEL": "Month", "EMPLOYEES": "Employees", "HOLD_COUNT": "On Hold", "JOINED": "Joined", "LEFT": "Left",
        "GROSS": "Gross (Rate)", "EARNEDGROSS": "Earned Gross", "LOPSALARY": "LOP Deduction",
        "ARREAR_AMOUNT": "Arrears", "TOTALDEDUCTION": "Total Deductions", "NETSALARY": "Net Salary",
        "NET_CHANGE": "Net Change", "NET_CHANGE_PCT": "Net Change %", "AVG_NET": "Avg Net / Employee",
    })
    summary_view = summary.copy()
    for col in summary_view.columns[1:]:
        decimals = 1 if col == "Net Change %" else 0
        summary_view[col] = summary_view[col].apply(lambda v, d=decimals: indian_number(v, d))
    st.dataframe(summary_view, use_container_width=True, hide_index=True)
    download_csv(summary, "monthly_salary_summary")

    # ---- Payroll audit: biggest net-pay changes between the last two months ----
    if len(monthly) > 1:
        st.markdown('<div class="hr-section-header">Biggest Net Salary Changes (Latest vs Previous Month)</div>', unsafe_allow_html=True)
        both = ms.loc[ms.SALARY_MONTH.isin([monthly.index[-2], monthly.index[-1]])]
        chg = both.pivot_table(index=["COMPANY", "EMPCODE", "EMPNAME", "BRANCH"], columns="SALARY_MONTH",
                               values="NETSALARY", aggfunc="sum").reindex(columns=[monthly.index[-2], monthly.index[-1]])
        chg.columns = [prv.LABEL, cur.LABEL]
        chg = chg.dropna()
        chg = chg.loc[(chg[prv.LABEL] > 0) & (chg[cur.LABEL] > 0)].copy()  # same employee paid in both months
        chg["Change (₹)"] = chg[cur.LABEL] - chg[prv.LABEL]
        chg = chg.loc[chg["Change (₹)"] != 0].reset_index()
        if chg.empty:
            st.info("No net salary change between the last two months for employees paid in both.")
        else:
            up, down = st.columns(2, gap="medium")
            for box, title, part in [(up, "Top 10 Increases", chg.nlargest(10, "Change (₹)")),
                                     (down, "Top 10 Decreases", chg.nsmallest(10, "Change (₹)"))]:
                with box:
                    st.markdown(f"**{title}**")
                    view = part.copy()
                    for col in [prv.LABEL, cur.LABEL, "Change (₹)"]:
                        view[col] = view[col].apply(lambda v: indian_number(v, 0))
                    st.dataframe(view.rename(columns={"EMPCODE": "Emp Code", "EMPNAME": "Employee", "BRANCH": "Branch"}),
                                 use_container_width=True, hide_index=True)
            st.caption("Only employees with a positive net salary in both months. Check these for arrears, LOP, loan/advance or increment effects.")

    # ---- Employee-wise detail ----
    st.markdown('<div class="hr-section-header">Employee-wise Salary Details</div>', unsafe_allow_html=True)
    d1, d2 = st.columns([1, 2], gap="small")
    pick = d1.selectbox("Salary month", list(reversed(ms_labels)), key="hr_msal_detail_month")
    q = d2.text_input("Search employee name or code", key="hr_msal_search")
    detail = ms.loc[ms.MONTH.eq(pick)].copy()
    if q.strip():
        hit = (detail.EMPNAME.fillna("").astype(str).str.contains(q.strip(), case=False, regex=False) |
               detail.EMPCODE.fillna("").astype(str).str.contains(q.strip(), case=False, regex=False))
        detail = detail.loc[hit]
    detail_cols = (["COMPANY", "EMPLOYEEID", "EMPCODE", "EMPNAME", "ZONE", "BRANCH", "DEPARTMENT", "STATE", "GENDER", "DOJ",
                    "BASICRATE", "HRARATE", "TARATE", "CHARATE", "MEDICALRATE", "SPECIALALLOWANCE", "GROSS",
                    "LOP", "LOPSALARY", "PAIDDAYS", "ARREARDAYS"]
                   + MSAL_EARN_COLS + ["EARNEDGROSS"] + MSAL_DED_COLS
                   + ["TOTALDEDUCTION", "NETSALARY", "ADV", "MEDICLAIM", "DOL", "HOLDSALARY"])
    detail = detail[detail_cols].sort_values("EMPNAME")
    detail["DOJ"] = detail.DOJ.dt.strftime("%d-%m-%Y")
    detail["DOL"] = detail.DOL.dt.strftime("%d-%m-%Y")
    st.dataframe(detail, use_container_width=True, hide_index=True)
    st.download_button("Download Salary Details (CSV)", detail.to_csv(index=False).encode("utf-8-sig"),
                       file_name=f"salary_details_{pick.replace(' ', '_').lower()}.csv", mime="text/csv",
                       key="hr_msal_detail_csv")

    # ---- Employee x month matrix ----
    with st.expander("Employee-wise Net Salary Across Months"):
        matrix = ms.pivot_table(index=["COMPANY", "EMPCODE", "EMPNAME", "BRANCH"], columns="SALARY_MONTH",
                                values="NETSALARY", aggfunc="sum").sort_index(axis=1)
        matrix.columns = [c.strftime("%b %Y") for c in matrix.columns]
        matrix["Total"] = matrix.sum(axis=1)
        matrix = matrix.reset_index().sort_values("Total", ascending=False)
        st.dataframe(matrix, use_container_width=True, hide_index=True)
        st.download_button("Download Net Salary Matrix (CSV)", matrix.to_csv(index=False).encode("utf-8-sig"),
                           file_name="net_salary_by_month.csv", mime="text/csv", key="hr_msal_matrix_csv")

elif page=="Missing Salary Details":
    names = emp[["COMPANY", "EMPLOYEEID", "EMPCODE", "EMPNAME", "ZONE", "BRANCH", "DEPARTMENT", "DOJ", "ACTIVE_HEADCOUNT"]].drop_duplicates(EMPLOYEE_KEYS)
    conflicted_keys = snapshot.loc[snapshot.AMBIGUOUS_RECORD, EMPLOYEE_KEYS]
    clean = snapshot.loc[~snapshot.AMBIGUOUS_RECORD & ~employee_key_mask(snapshot, conflicted_keys)].copy()
    employee_gross = clean.groupby(EMPLOYEE_KEYS, as_index=False)["AMOUNT"].sum().rename(columns={"AMOUNT": "GROSS_SALARY"})
    details = names.merge(employee_gross, on=EMPLOYEE_KEYS, how="left")
    details["HAS_CURRENT_STRUCTURE"] = details.GROSS_SALARY.notna()
    current = details.loc[details.ACTIVE_HEADCOUNT.eq(1)].copy()
    valid = current.loc[current.HAS_CURRENT_STRUCTURE].copy()
    # Employees who have no usable current gross salary record.
    # This includes records missing salary and records with conflicting salary amounts.
    missing_salary = current.loc[~current.HAS_CURRENT_STRUCTURE].copy()
    missing_salary["SALARY_ISSUE"] = np.where(
        employee_key_mask(missing_salary, conflicted_keys),
        "Conflicting Salary Amounts", "Salary Details Not Filled"
    )
    st.markdown('<div class="hr-section-header">Missing Salary Details - Employee Insights</div>', unsafe_allow_html=True)
    st.caption("Active employees without a usable current salary structure. Historical or expired salary records are not counted as current salary details.")
    insight_cols = st.columns(3)
    with insight_cols[0]:
        hr_metric("Salary Details Not Filled", indian_number(int((missing_salary.SALARY_ISSUE == "Salary Details Not Filled").sum())), "Active employees without current salary details")
    with insight_cols[1]:
        hr_metric("Salary Records Need Review", indian_number(int((missing_salary.SALARY_ISSUE == "Conflicting Salary Amounts").sum())), "Different amounts on the same start date")
    with insight_cols[2]:
        coverage = (len(valid) / len(current) * 100) if len(current) else 0
        hr_metric("Salary Details Completed", f"{coverage:.1f}%", "Share of active employees with valid salary details")

    if missing_salary.empty:
        st.success("All active employees have usable current salary details.")
    else:
        by_branch, by_department = st.columns(2, gap="medium")
        with by_branch:
            st.markdown('<div class="hr-section-header">Missing Salary Details by Branch</div>', unsafe_allow_html=True)
            counts = missing_salary.BRANCH.fillna("Unknown").value_counts().head(10).sort_values()
            fig = px.bar(x=counts.values, y=counts.index, orientation="h", color_discrete_sequence=["#e18e54"])
            fig.update_layout(xaxis_title="Employees", yaxis_title=None, showlegend=False)
            hr_plot(fig, 300)
        with by_department:
            st.markdown('<div class="hr-section-header">Missing Salary Details by Department</div>', unsafe_allow_html=True)
            counts = missing_salary.DEPARTMENT.fillna("Unknown").value_counts().head(10).sort_values()
            fig = px.bar(x=counts.values, y=counts.index, orientation="h", color_discrete_sequence=["#d78a46"])
            fig.update_layout(xaxis_title="Employees", yaxis_title=None, showlegend=False)
            hr_plot(fig, 300)
        st.markdown('<div class="hr-section-header">Employees With Missing Salary Details</div>', unsafe_allow_html=True)
        missing_table = missing_salary[["COMPANY", "EMPCODE", "EMPNAME", "ZONE", "BRANCH", "DEPARTMENT", "DOJ", "SALARY_ISSUE"]].copy()
        missing_table = missing_table.rename(columns={"SALARY_ISSUE": "Issue"})
        show_employee_table(missing_table)
        download_csv(missing_table, "employees_missing_salary_details")


elif page=="Employee List":
    st.markdown('<div class="hr-section-header">Employee directory</div>',unsafe_allow_html=True)
    q=st.text_input("Search employee code or name",placeholder="Type employee code or name…")
    shown=emp.copy()
    if q.strip():shown=shown[shown.EMPNAME.fillna("").astype(str).str.contains(q,case=False,regex=False)|shown.EMPCODE.fillna("").astype(str).str.contains(q,case=False,regex=False)]
    col=["COMPANY","EMPLOYEEID","EMPCODE","EMPNAME","ZONE","BRANCH","DEPARTMENT","GENDER","MARITALSTATUS","DOJ","AGE","SERVICE_YEARS","RESIGNDT","DATEOFLEAVING","STATUS"]
    show_employee_table(shown[col])
    download_csv(shown[col],"employees_dashboard")
    with st.expander("Check Missing or Incorrect Data"):
        st.write("Duplicate employee IDs within the same company:",int(emp.duplicated(subset=EMPLOYEE_KEYS).sum()))
        st.write("Missing DOJ:",int(emp.DOJ.isna().sum()))
        st.write("LWD before joining:",int(((emp.DATEOFLEAVING<emp.DOJ)&emp.DATEOFLEAVING.notna()).sum()))
        st.write("Resignation date after leaving:",int(((emp.RESIGNDT>emp.DATEOFLEAVING)&emp.RESIGNDT.notna()).sum()))
        st.write("Salary lines without FROMDT:",int(salary.FROMDT.isna().sum()))

elif page=="Rejoining Details":
    confirmed=rejoining.REJOINING_STATUS.eq("REJOINED - PRIOR EXIT RECORDED")
    review=rejoining.REJOINING_STATUS.str.startswith("REVIEW",na=False)
    c=st.columns(4)
    for box,label,num,sub in zip(c,["Possible Rejoining Employees","Previous Leaving Date Available","Need Checking","Matched Using PAN Only"],
                                 [len(rejoining),int(confirmed.sum()),int(review.sum()),int(rejoining.MATCH_METHOD.eq("PAN").sum())],
                                 ["Employees with multiple employment records","Previous leaving date is before joining again","Employee details need checking","Only PAN matched"]):
        with box:hr_metric(label,indian_number(num),sub)
    st.markdown('<div class="hr-note">Employees are matched using Aadhaar and PAN. If both match, the result is more reliable. Check differences in IDs, missing leaving dates, or overlapping job dates. Full ID numbers are hidden. Company filter applies to the current employment; previous employment may belong to another group company.</div>',unsafe_allow_html=True)
    if rejoining.empty:st.info("No possible rejoining employees found for these filters.")
    else:
        a,b=st.columns(2)
        with a:
            cat=rejoining.MATCH_METHOD.value_counts()
            fig=px.bar(x=cat.index,y=cat.values,labels={"x":"Matched Using","y":"Employees"},color_discrete_sequence=["#1e799d"])
            fig.update_layout(showlegend=False);hr_plot(fig,225)
        with b:
            cat=rejoining.REJOINING_STATUS.value_counts()
            fig=px.bar(x=cat.values,y=cat.index,orientation="h",color_discrete_sequence=["#eaa06a"])
            fig.update_layout(xaxis_title="Employees",yaxis_title=None,showlegend=False);hr_plot(fig,225)
        status=st.multiselect("Checking Status",sorted(rejoining.REJOINING_STATUS.unique()),key="hr_exec_rejoin_status")
        shown=rejoining[rejoining.REJOINING_STATUS.isin(status)] if status else rejoining
        cols=["COMPANY","EMPCODE","EMPNAME","MATCH_METHOD","AADHAAR_MASKED","PAN_MASKED","ZONE","BRANCH","DEPARTMENT","DOJ","PREVIOUS_COMPANY","PREVIOUS_EMPCODE","PREVIOUS_DOJ","PREVIOUS_LWD","DAYS_BETWEEN","REJOINING_STATUS","STATUS"]
        show_employee_table(shown[cols].sort_values("DOJ",ascending=False))
        download_csv(shown[cols],"hr_rejoining_review")
