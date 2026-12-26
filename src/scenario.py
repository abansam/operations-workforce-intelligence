"""Driver-based staffing and cost scenarios on the trailing 12 months.

The same equations run in the dashboard (web/app.js), the Excel Scenario sheet and the
Power BI what-if measures. `python src/scenario.py --validate` checks them against full
re-runs of the simulator and writes documentation/scenario_validation.csv.
"""
import json
import sqlite3
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import date

import pandas as pd

import simulate as sim
from database import DB, ROOT

T12 = ("2025-12-01", "2026-11-30")
FTE_HOURS = 2190          # 12 hours x 4 of every 8 days x 365
FTE_AVAILABLE = 0.895     # after vacation and sick leave
SURGE_PER_DEMAND = 0.30   # extra required hours (as a share of all required hours) per unit of demand growth
LEVERS = dict(absence=0.0, vacancy=0.0, relief=0, float_ftes=0, float_use=0.80, demand=0.0, wage=0.0, budget=0.0)

GROUP_SQL = """
SELECT site_id, CASE WHEN department_id = 'SUP' THEN 'supervisors' ELSE 'frontline' END AS staff_group,
  SUM(required_hours) required, SUM(worked_hours) worked, SUM(scheduled_hours) scheduled,
  SUM(absence_hours) absence, SUM(vacancy_hours) vacancy, SUM(vacation_hours) vacation,
  SUM(regular_hours) h_regular, SUM(relief_hours) h_relief, SUM(overtime_hours) h_overtime, SUM(agency_hours) h_agency, SUM(unfilled_hours) h_unfilled,
  SUM(regular_cost) c_regular, SUM(leave_cost) c_leave, SUM(relief_cost) c_relief, SUM(overtime_cost) c_overtime, SUM(agency_cost) c_agency,
  SUM(premium_cost) c_premium, SUM(benefits_cost) c_benefits
FROM v_workforce_month WHERE month_start BETWEEN ? AND ? GROUP BY 1, 2"""


def baseline(con):
    """Additive trailing 12-month inputs: staffing by site and staff group, then site totals."""
    groups = pd.read_sql(GROUP_SQL, con, params=T12)
    staff = pd.read_sql("""SELECT site_id, CASE WHEN department_id = 'SUP' THEN 'supervisors' ELSE 'frontline' END AS staff_group, COUNT(*) relief_staff
        FROM dim_employee WHERE employment_type = 'Relief' GROUP BY 1, 2""", con)
    groups = groups.merge(staff, how="left", on=["site_id", "staff_group"]).fillna({"relief_staff": 0}).set_index(["site_id", "staff_group"])
    sites = pd.read_sql("SELECT site_id, SUM(bed_nights) nights, SUM(beds_available) beds FROM fact_daily_service WHERE service_date BETWEEN ? AND ? GROUP BY 1", con, params=T12).set_index("site_id")
    sites = sites.join(pd.read_sql("""SELECT site_id, SUM(actual) actual, SUM(budget) budget, SUM(CASE WHEN account_id IN (6100, 6200) THEN actual ELSE 0 END) variable
        FROM v_finance_month WHERE month_start BETWEEN ? AND ? GROUP BY 1""", con, params=T12).set_index("site_id"))
    return groups, sites


def staffing(b, frontline, x):
    """Staffing effect for one staff group. Added relief and float staff cover frontline posts only."""
    load = sim.A["loading"]
    unit = {  # loaded cost of one worked hour, by source
        "relief": b["c_relief"] * (1 + load["relief"]) / b["h_relief"] if b["h_relief"] else 0,
        "overtime": b["c_overtime"] * (1 + load["overtime"]) / b["h_overtime"] if b["h_overtime"] else 0,
        "agency": sim.A["agency_rate_per_hour"], "unfilled": 0.0}
    regular = b["c_regular"] * (1 + load["regular"]) / b["h_regular"]
    hours = {k: b[f"h_{k}"] for k in unit}
    gap = sum(hours.values())
    leave_share = (b["absence"] + b["vacation"]) / (b["scheduled"] - b["vacancy"])

    recruited = x["vacancy"] * b["vacancy"]
    extra_required = x["demand"] * SURGE_PER_DEMAND * b["required"] if frontline else 0
    change = -x["absence"] * b["absence"] - recruited * (1 - leave_share) + extra_required
    new = {k: v * (1 + change / gap) for k, v in hours.items()}  # avoided or added gaps keep today's cover mix

    def displace(available):
        """Take hours out of overtime, agency and unfilled in proportion to what is left."""
        pool = new["overtime"] + new["agency"] + new["unfilled"]
        moved = min(available, pool)
        for k in ("overtime", "agency", "unfilled"):
            new[k] *= 1 - moved / pool if pool else 0
        return moved

    ftes = x["float_ftes"] if frontline else 0
    if frontline:
        new["relief"] += displace(x["relief"] * b["h_relief"] / b["relief_staff"])
    float_hours = displace(ftes * FTE_HOURS * FTE_AVAILABLE * x["float_use"])
    cost = sum((new[k] - hours[k]) * unit[k] for k in unit) + recruited * regular + ftes * FTE_HOURS * regular
    return dict(cost=cost, required=b["required"] + extra_required, unfilled=new["unfilled"], lost=b["required"] - b["worked"] - b["h_unfilled"],
                overtime=new["overtime"], agency=new["agency"], relief=new["relief"], float_hours=float_hours,
                payroll=sum(b[c] for c in ("c_regular", "c_leave", "c_relief", "c_overtime", "c_premium", "c_benefits")) + cost - (new["agency"] - hours["agency"]) * unit["agency"],
                break_even=regular / (FTE_AVAILABLE * unit["overtime"]) if unit["overtime"] else None, regular=regular, unit=unit)


def evaluate(groups, site, **levers):
    """groups: {'frontline': sums, 'supervisors': sums}; site: summed site totals."""
    x = LEVERS | levers
    parts = {g: staffing(b, g == "frontline", x) for g, b in groups.items()}
    t = {k: sum(p[k] for p in parts.values()) for k in ("cost", "required", "unfilled", "lost", "overtime", "agency", "relief", "float_hours", "payroll")}
    nights = min(site["nights"] * (1 + x["demand"]), site["beds"])
    volume = (nights / site["nights"] - 1) * site["variable"]
    wages = x["wage"] * t["payroll"]
    cost, budget = site["actual"] + t["cost"] + volume + wages, site["budget"] * (1 + x["budget"])
    f = parts["frontline"]
    return dict(cost=cost, change=cost - site["actual"], staffing=t["cost"], volume=volume, wages=wages, budget=budget, variance=cost - budget,
                coverage=(t["required"] - t["unfilled"] - t["lost"]) / t["required"], overtime_hours=t["overtime"], agency_hours=t["agency"], relief_hours=t["relief"],
                unfilled_hours=t["unfilled"], float_hours=t["float_hours"], nights=nights, cost_per_night=cost / nights, break_even_use=f["break_even"],
                unit_regular=f["regular"], unit_relief=f["unit"]["relief"], unit_overtime=f["unit"]["overtime"])


def select(groups, sites, site_id=None):
    """Sum the baseline for one site or the whole network."""
    g = groups if site_id is None else groups.loc[[site_id]]
    s = sites if site_id is None else sites.loc[[site_id]]
    return {k: v.sum() for k, v in g.groupby(level="staff_group")}, s.sum()


# ---- Check the equations against the simulator -------------------------------------------------
CASES = {
    "One more relief worker per site": dict(extra_relief=1), "Two more relief workers per site": dict(extra_relief=2),
    "Four float FTEs": dict(float_ftes=4), "Sick leave starts 25% less often": dict(sick=0.75), "Vacancies filled in half the time": dict(fill=0.5),
    "Balanced plan, all three changes": dict(extra_relief=2, sick=0.87, fill=0.6),
}


def _sums(shifts):
    s = shifts[shifts.shift_date >= date(2025, 12, 1)]
    return {"frontline": _group_sums(s[s.department_id != "SUP"]), "supervisors": _group_sums(s[s.department_id == "SUP"])}


def _group_sums(s):
    src = lambda k, col: s.loc[s.coverage_source == k, col].sum()
    why = lambda v: s.loc[s.gap_reason.isin(v), "required_hours"].sum()
    b = dict(required=s.required_hours.sum(), worked=s.worked_hours.sum(), scheduled=s.scheduled_hours.sum(), absence=why(["SICK", "PERSONAL", "INJURY"]),
             vacancy=why(["VACANCY"]), vacation=why(["VACATION"]), h_unfilled=src("UNFILLED", "required_hours"))
    b |= {f"h_{k.lower()}": src(k, "worked_hours") for k in ("REGULAR", "RELIEF", "OVERTIME", "AGENCY")}
    return b | {"c_" + c[:-5]: s[c].sum() for c in ("regular_cost", "leave_cost", "relief_cost", "overtime_cost", "agency_cost", "premium_cost", "benefits_cost")}


def _trial(args):
    seed, case = args
    p = CASES.get(case, {})
    a, sick, fill = sim.A, p.get("sick", 1), p.get("fill", 1)
    saved = a["sick_start_probability"], [s["days_to_fill"] for s in a["sites"]]
    a["sick_start_probability"] *= sick
    for s in a["sites"]:
        s["days_to_fill"] *= fill
    shifts, _, fl = sim.staffing(seed, sim.demand(seed), p.get("extra_relief", 0), p.get("float_ftes", 0))
    a["sick_start_probability"] = saved[0]
    for s, d in zip(a["sites"], saved[1]):
        s["days_to_fill"] = d
    return seed, case, _sums(shifts), fl


def validate(seeds=range(100, 124)):
    staff = {"frontline": sum(sum(s["relief"][1:]) for s in sim.A["sites"]), "supervisors": sum(s["relief"][0] for s in sim.A["sites"])}
    with ProcessPoolExecutor(max_workers=8) as pool:
        runs = {(s, c): (b, fl) for s, c, b, fl in pool.map(_trial, [(s, c) for s in seeds for c in ["base", *CASES]])}
    tot = lambda z, k: sum(g[k] for g in z.values())
    cost = lambda z: sum(v for g in z.values() for k, v in g.items() if k.startswith("c_"))
    rows = []
    for case, p in CASES.items():
        for seed in seeds:
            b, (n, fl) = runs[seed, "base"][0], runs[seed, case]
            use = fl["float_used"] / (fl["float_paid"] * FTE_AVAILABLE) if fl["float_paid"] else 0.8
            lever = dict(relief=p.get("extra_relief", 0) * 6, float_ftes=p.get("float_ftes", 0), float_use=use,
                         absence=1 - tot(n, "absence") / tot(b, "absence") if "sick" in p else 0, vacancy=1 - tot(n, "vacancy") / tot(b, "vacancy") if "fill" in p else 0)
            m = evaluate({k: v | dict(relief_staff=staff[k]) for k, v in b.items()}, dict(nights=1, beds=1, actual=0, budget=1, variable=0), **lever)
            simulated = cost(n) - cost(b) + p.get("float_ftes", 0) * FTE_HOURS * m["unit_regular"]
            rows.append((case, m["staffing"], simulated, m["overtime_hours"] - tot(b, "h_overtime"), tot(n, "h_overtime") - tot(b, "h_overtime"),
                         m["unfilled_hours"] - tot(b, "h_unfilled"), tot(n, "h_unfilled") - tot(b, "h_unfilled"), use))
    cols = ["case", "model_cost", "simulated_cost", "model_overtime_hours", "simulated_overtime_hours", "model_unfilled_hours", "simulated_unfilled_hours", "float_use"]
    df = pd.DataFrame(rows, columns=cols)
    out = df.groupby("case", sort=False).mean()
    # Half-width of a 95% interval on the simulated mean across seeds.
    out["simulated_cost_ci"] = 2.07 * df.groupby("case").simulated_cost.std() / len(list(seeds)) ** 0.5
    out["seeds"] = len(list(seeds))
    out["within_interval"] = (out.model_cost - out.simulated_cost).abs() <= out.simulated_cost_ci
    return out.round(2).reset_index()


if __name__ == "__main__":
    con = sqlite3.connect(DB)
    base = select(*baseline(con))
    pd.options.display.width = 220
    pd.options.display.max_columns = 40
    print(json.dumps({k: round(float(v), 4) for k, v in evaluate(*base).items()}, indent=1))
    for lv in (dict(relief=6), dict(relief=12), dict(float_ftes=4), dict(vacancy=.5), dict(absence=.2), dict(demand=.05)):
        r = evaluate(*base, **lv)
        print(f"{lv!s:20} cost {r['change']:>10,.0f}  coverage {r['coverage']:.4f}  overtime {r['overtime_hours']:,.0f}  unfilled {r['unfilled_hours']:,.0f}")
    if "--validate" not in sys.argv:
        sys.exit()
    v = validate()
    v.to_csv(ROOT / "documentation/scenario_validation.csv", index=False)
    print(v.to_string())
