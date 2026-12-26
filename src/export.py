"""Export additive monthly facts for the browser dashboard (docs/data.js).

The page sums these base measures itself, so any filter combination reconciles with SQL.
"""
import json
import sqlite3

import pandas as pd

import scenario
from database import DB, ROOT

WF = ["required_hours", "scheduled_hours", "worked_hours", "regular_hours", "relief_hours", "overtime_hours", "agency_hours", "unfilled_hours", "absence_hours",
      "vacation_hours", "vacancy_hours", "surge_hours", "unworked_value", "overtime_cost"]


def export():
    con = sqlite3.connect(DB)
    rd = lambda sql: pd.read_sql(sql, con)
    months = rd("SELECT DISTINCT month_start m, fiscal_year fy, fiscal_month fm, is_actual a FROM dim_date ORDER BY 1")
    sites = rd("SELECT site_id id, site_name name, region, base_beds beds FROM dim_site ORDER BY 1")
    depts = rd("SELECT department_id id, department_name name FROM dim_department ORDER BY department_id = 'FAC', department_id = 'CLS', 1")
    accounts = rd("SELECT account_id id, account_name name, account_group grp FROM dim_account ORDER BY 1")
    reasons = rd("SELECT gap_reason id, reason_name name FROM dim_gap_reason WHERE sort_order > 0 ORDER BY sort_order")
    mi, si, di = ({v: i for i, v in enumerate(x)} for x in (months.m, sites.id, depts.id))
    sh = {"D": 0, "N": 1}
    clean = lambda x: int(x) if float(x).is_integer() else round(float(x), 2)

    def rows(df, maps):
        return [[maps[c][v] if c in maps else clean(v) for c, v in zip(df.columns, r)] for r in df.itertuples(index=False)]

    m = dict(m=mi, s=si, sh=sh, d=di, r={v: i for i, v in enumerate(reasons.id)}, src={"RELIEF": 0, "OVERTIME": 1, "AGENCY": 2, "UNFILLED": 3},
             cat={v: i for i, v in enumerate(scenario.sim.A["incident_mix"])}, sev={"High": 0, "Medium": 1, "Low": 2})
    fin = rd("SELECT month_start m, site_id s, account_id, actual, budget FROM v_finance_month ORDER BY 1, 2, 3")
    daily = rd("SELECT shift_date, site_id s, shift_code sh, ROUND(100.0 * SUM(worked_hours) / SUM(required_hours)) c FROM fact_shift GROUP BY 1, 2, 3 ORDER BY 2, 3, 1")
    groups, totals = scenario.baseline(con)
    data = dict(
        months=[[r.m, int(r.fy), int(r.fm), int(r.a)] for r in months.itertuples()], sites=sites.values.tolist(), departments=depts.name.tolist(),
        accounts=accounts.values.tolist(), reasons=reasons.name.tolist(), categories=list(m["cat"]), measures=WF,
        targets=dict(con.execute("SELECT kpi_id, target_value FROM dim_kpi_target").fetchall()),
        workforce=rows(rd(f"SELECT month_start m, site_id s, shift_code sh, department_id d, {', '.join(WF)} FROM v_workforce_month ORDER BY 1, 2, 3, 4"), m),
        gaps=rows(rd("""SELECT month_start m, site_id s, shift_code sh, department_id d, gap_reason r, coverage_source src, SUM(required_hours) h
            FROM fact_shift JOIN dim_date ON date_key = shift_date WHERE gap_reason <> 'NONE' GROUP BY 1, 2, 3, 4, 5, 6"""), m),
        overtime=rows(rd("""SELECT month_start m, site_id s, shift_code sh, department_id d, CAST(SUBSTR(worked_employee_id, 2) AS INTEGER) e, SUM(worked_hours) h
            FROM fact_shift JOIN dim_date ON date_key = shift_date WHERE coverage_source = 'OVERTIME' GROUP BY 1, 2, 3, 4, 5"""), m),
        finance=[[mi[k[0]], si[k[1]], None if g.actual.isna().all() else [clean(v) for v in g.actual], [clean(v) for v in g.budget]] for k, g in fin.groupby(["m", "s"])],
        service=rows(rd("""SELECT month_start m, site_id s, SUM(beds_available), SUM(beds_requested), SUM(bed_nights), SUM(unmet_requests), MAX(planned_bed_nights)
            FROM fact_daily_service f JOIN dim_date ON date_key = service_date JOIN fact_service_plan USING (month_start, site_id) GROUP BY 1, 2"""), m),
        hours=rows(rd("SELECT month_start m, site_id s, reported_hour, COUNT(*), SUM(within_target) FROM fact_incident JOIN dim_date ON date_key = shift_date GROUP BY 1, 2, 3"), m),
        incidents=rows(rd("SELECT month_start m, site_id s, shift_code sh, category cat, severity sev, COUNT(*), SUM(within_target) FROM fact_incident JOIN dim_date ON date_key = shift_date GROUP BY 1, 2, 3, 4, 5"), m),
        bands=rows(rd("""WITH c AS (SELECT shift_date, site_id, shift_code, SUM(worked_hours) / SUM(required_hours) v FROM fact_shift GROUP BY 1, 2, 3)
            SELECT month_start m, site_id s, shift_code sh, CASE WHEN v >= 0.97 THEN 0 WHEN v >= 0.9 THEN 1 WHEN v >= 0.8 THEN 2 ELSE 3 END b, COUNT(*), SUM(within_target)
            FROM fact_incident JOIN c USING (shift_date, site_id, shift_code) JOIN dim_date ON date_key = shift_date GROUP BY 1, 2, 3, 4"""), m),
        first_day=str(daily.shift_date.min()), daily=[[int(v) for v in g.c] for _, g in daily.groupby(["s", "sh"])],
        scenario=dict(groups={g: {s: {k: clean(v) for k, v in groups.loc[(s, g)].items()} for s in sites.id} for g in ("frontline", "supervisors")},
                      sites={s: {k: clean(v) for k, v in totals.loc[s].items()} for s in sites.id}, loading=scenario.sim.A["loading"], agency_rate=scenario.sim.A["agency_rate_per_hour"],
                      fte_hours=scenario.FTE_HOURS, fte_available=scenario.FTE_AVAILABLE, surge_per_demand=scenario.SURGE_PER_DEMAND, defaults=scenario.LEVERS,
                      saved=json.loads((ROOT / "src/scenarios.json").read_text()), validation=pd.read_csv(ROOT / "documentation/scenario_validation.csv").to_dict("records")),
    )
    text = "const DATA = " + json.dumps(data, separators=(",", ":")) + ";\nif (typeof module !== \"undefined\") module.exports = DATA;\n"
    (ROOT / "docs/data.js").write_text(text)
    return len(text)


if __name__ == "__main__":
    print(f"docs/data.js {export() / 1e3:.0f} KB")
