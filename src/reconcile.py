"""Calculate the same year-to-date figures by four separate routes and write documentation/reconciliation.md.

Routes: pandas on the raw CSV files, SQL views, the Excel workbook's stored results and the dashboard's JavaScript (needs Node).
"""
import json
import sqlite3
import subprocess

import openpyxl
import pandas as pd

from database import DB, ROOT

FIRST, LAST = "2026-04-01", "2026-11-30"
JS = """const M=require('./docs/model.js'),f={months:M.PERIODS[0].months},w=M.workforce(f),a=M.finance(f),s=M.service(f),n=M.incidents(f);
console.log(JSON.stringify({cost:a.actual,budget:a.budget,required:w.required_hours,worked:w.worked_hours,coverage:w.coverage,overtime_share:w.overtime_share,
overtime_cost:w.overtime_cost,unworked_value:w.unworked_value,bed_nights:s.nights,incidents:n.n,response:n.response}))"""
LABELS = {"cost": "Operating cost", "budget": "Budget", "required": "Required hours", "worked": "Worked hours", "coverage": "Staffing coverage", "overtime_share": "Overtime share",
          "overtime_cost": "Overtime pay", "unworked_value": "Value of unworked hours", "bed_nights": "Bed nights", "incidents": "Incidents", "response": "Response within target"}


def from_csv():
    read = lambda name, col: pd.read_csv(ROOT / f"data/{name}.csv").loc[lambda d: d[col].between(FIRST, LAST)]
    s, inc = read("fact_shift", "shift_date"), read("fact_incident", "shift_date")
    rate = pd.read_csv(ROOT / "data/dim_pay_rate.csv").query("fiscal_year == 2027 and pay_step == 1").set_index("department_id").loaded_rate
    ot = s.loc[s.coverage_source == "OVERTIME", "worked_hours"].sum()
    return {"cost": read("fact_ledger", "month_start").amount.sum(), "budget": read("fact_budget", "month_start").amount.sum(), "required": s.required_hours.sum(), "worked": s.worked_hours.sum(),
            "coverage": s.worked_hours.sum() / s.required_hours.sum(), "overtime_share": ot / s.worked_hours.sum(), "overtime_cost": s.overtime_cost.sum(),
            "unworked_value": ((s.required_hours - s.worked_hours) * s.department_id.map(rate)).sum(), "bed_nights": read("fact_daily_service", "service_date").bed_nights.sum(),
            "incidents": len(inc), "response": inc.within_target.mean()}


def from_sql():
    con = sqlite3.connect(DB)
    one = lambda q: con.execute(q).fetchone()
    where = f"BETWEEN '{FIRST}' AND '{LAST}'"
    cost, budget = one(f"SELECT SUM(actual), SUM(budget) FROM v_finance_month WHERE month_start {where}")
    r, w, o, oc, u = one(f"SELECT SUM(required_hours), SUM(worked_hours), SUM(overtime_hours), SUM(overtime_cost), SUM(unworked_value) FROM v_workforce_month WHERE month_start {where}")
    n, t = one(f"SELECT COUNT(*), AVG(within_target) FROM fact_incident WHERE shift_date {where}")
    return {"cost": cost, "budget": budget, "required": r, "worked": w, "coverage": w / r, "overtime_share": o / w, "overtime_cost": oc, "unworked_value": u,
            "bed_nights": one(f"SELECT SUM(bed_nights) FROM fact_daily_service WHERE service_date {where}")[0], "incidents": n, "response": t}


def from_excel():
    ws = openpyxl.load_workbook(ROOT / "excel/Operations_Management_Workbook.xlsx", data_only=True)["Summary"]
    return {"cost": ws["C8"].value, "budget": ws["D8"].value, "coverage": ws["C10"].value, "overtime_share": ws["C11"].value}


def from_browser():
    return json.loads(subprocess.run(["node", "-e", JS], cwd=ROOT, capture_output=True, text=True, check=True).stdout)


def compare():
    return pd.DataFrame({"Raw CSV": from_csv(), "SQL": from_sql(), "Dashboard": from_browser(), "Excel": from_excel()}).loc[list(LABELS)]


def spread(df):
    """Largest relative difference between any two routes, per measure."""
    return (df.max(axis=1) - df.min(axis=1)) / df.max(axis=1)


def sql_checks():
    """Rules that span tables, so no single constraint can enforce them. Each returns the number of failures."""
    con = sqlite3.connect(DB)
    checks = {
        "Labour cost in the ledger equals shift cost, by site, month and account (to $0.01)": """
          WITH shift AS (SELECT month_start, site_id, 1 AS k, SUM(regular_cost) v FROM v_workforce_month GROUP BY 1, 2 UNION ALL SELECT month_start, site_id, 2, SUM(leave_cost) FROM v_workforce_month GROUP BY 1, 2
            UNION ALL SELECT month_start, site_id, 3, SUM(relief_cost) FROM v_workforce_month GROUP BY 1, 2 UNION ALL SELECT month_start, site_id, 4, SUM(overtime_cost) FROM v_workforce_month GROUP BY 1, 2
            UNION ALL SELECT month_start, site_id, 5, SUM(agency_cost) FROM v_workforce_month GROUP BY 1, 2 UNION ALL SELECT month_start, site_id, 6, SUM(premium_cost) FROM v_workforce_month GROUP BY 1, 2
            UNION ALL SELECT month_start, site_id, 7, SUM(benefits_cost) FROM v_workforce_month GROUP BY 1, 2),
          name(k, account_name) AS (VALUES (1, 'Regular wages'), (2, 'Paid leave'), (3, 'Relief wages'), (4, 'Overtime'), (5, 'Agency staffing'), (6, 'Night premium'), (7, 'Benefits and statutory'))
          SELECT COUNT(*) FROM shift JOIN name USING (k) JOIN dim_account USING (account_name) LEFT JOIN fact_ledger l USING (month_start, site_id, account_id) WHERE l.amount IS NULL OR ABS(l.amount - v) > 0.0101""",
        "Every site has one service record for every actual day": "SELECT COUNT(*) FROM dim_site CROSS JOIN dim_date LEFT JOIN fact_daily_service v ON v.site_id = dim_site.site_id AND service_date = date_key WHERE is_actual = 1 AND bed_nights IS NULL",
        "Nobody works two shifts on the same date": "SELECT COUNT(*) FROM (SELECT 1 FROM fact_shift WHERE worked_employee_id IS NOT NULL GROUP BY worked_employee_id, shift_date HAVING COUNT(*) > 1)",
        "Nobody works outside their employment dates": "SELECT COUNT(*) FROM fact_shift f JOIN dim_employee e ON e.employee_id = f.worked_employee_id WHERE f.shift_date < e.hire_date OR f.shift_date > COALESCE(e.end_date, '9999')",
        "Hours by cover source add up to worked hours": "SELECT COUNT(*) FROM v_workforce_month WHERE ABS(regular_hours + relief_hours + overtime_hours + agency_hours - worked_hours) > 0.001",
        "Every reported incident falls on a staffed shift": "SELECT COUNT(*) FROM fact_incident i WHERE NOT EXISTS (SELECT 1 FROM fact_shift f WHERE f.shift_date = i.shift_date AND f.site_id = i.site_id AND f.shift_code = i.shift_code)",
    }
    return {name: con.execute(q).fetchone()[0] for name, q in checks.items()}


if __name__ == "__main__":
    df, checks = compare(), sql_checks()
    diff = spread(df)
    assert (diff < 1e-6).all(), diff
    assert not any(checks.values()), checks
    fmt = lambda k, v: "" if pd.isna(v) else f"{v:.4%}" if k in ("coverage", "overtime_share", "response") else f"${v:,.2f}" if k in ("cost", "budget", "overtime_cost", "unworked_value") else f"{v:,.0f}"
    rows = [f"| {LABELS[k]} | " + " | ".join(fmt(k, v) for v in r) + " | Pass |" for k, r in zip(df.index, df.values)]
    con = sqlite3.connect(DB)
    tables = [t for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY rowid")]
    counts = "\n".join(f"| `{t}` | {con.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]:,} |" for t in tables)
    (ROOT / "documentation/reconciliation.md").write_text(f"""# Validation and reconciliation

[src/reconcile.py](../src/reconcile.py) writes this file and stops if any check fails. All data are synthetic.

## One figure, four routes

Fiscal 2027 to date, April to November 2026. Each route calculates the figure on its own. A row passes when the routes agree to one part in a million.

| Measure | {" | ".join(df.columns)} | Result |
|---|{"---:|" * len(df.columns)}---|
{chr(10).join(rows)}

The workbook holds the four headline figures shown here. Its own Reconciliation sheet compares 12 control totals with SQL.
Power BI is not in this table because its measures have not yet been run in Power BI. See [powerbi/README.md](../powerbi/README.md).

## Rules checked across tables

| Rule | Failures |
|---|---:|
{chr(10).join(f"| {k} | {v} |" for k, v in checks.items())}

The [schema](../sql/schema.sql) also enforces primary keys, foreign keys and check constraints on load. For example, bed nights plus unmet requests must equal beds requested, and a post with no cover must have zero worked hours.

## Rows loaded

| Table | Rows |
|---|---:|
{counts}
""")
    print(df.to_string(), "\n", checks)
