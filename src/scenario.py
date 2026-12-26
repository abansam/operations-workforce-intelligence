"""Driver-based staffing and cost scenarios on the trailing 12 months.

The same equations run in the dashboard (web/app.js), the Excel Scenario sheet and the
Power BI what-if measures. `python src/scenario.py` checks them against full
re-runs of the simulator and writes docs/scenario_validation.csv.
"""
import json
import sqlite3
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

BASE_SQL = """
SELECT site_id, SUM(required_hours) required, SUM(worked_hours) worked, SUM(scheduled_hours) scheduled,
  SUM(absence_hours) absence, SUM(vacancy_hours) vacancy, SUM(vacation_hours) vacation,
  SUM(regular_hours) h_regular, SUM(relief_hours) h_relief, SUM(overtime_hours) h_overtime, SUM(agency_hours) h_agency, SUM(unfilled_hours) h_unfilled,
  SUM(regular_cost) c_regular, SUM(leave_cost) c_leave, SUM(relief_cost) c_relief, SUM(overtime_cost) c_overtime, SUM(agency_cost) c_agency,
  SUM(premium_cost) c_premium, SUM(benefits_cost) c_benefits
FROM v_workforce_month WHERE month_start BETWEEN ? AND ? GROUP BY 1"""


def baseline(con):
    b = pd.read_sql(BASE_SQL, con, params=T12).set_index("site_id")
    b = b.join(pd.read_sql("SELECT site_id, SUM(bed_nights) nights, SUM(beds_available) beds FROM fact_daily_service WHERE service_date BETWEEN ? AND ? GROUP BY 1", con, params=T12).set_index("site_id"))
    b = b.join(pd.read_sql("""SELECT site_id, SUM(actual) actual, SUM(budget) budget, SUM(CASE WHEN account_id IN (6100, 6200) THEN actual ELSE 0 END) variable
        FROM v_finance_month WHERE month_start BETWEEN ? AND ? GROUP BY 1""", con, params=T12).set_index("site_id"))
    return b.join(pd.read_sql("SELECT site_id, COUNT(*) relief_staff FROM dim_employee WHERE employment_type = 'Relief' GROUP BY 1", con).set_index("site_id"))


def evaluate(b, **levers):
    """b: additive baseline sums for one site or any group of sites."""
    x = LEVERS | levers
    load = sim.A["loading"]
    unit = {  # loaded cost of one worked hour, by source
        "relief": b["c_relief"] * (1 + load["relief"]) / b["h_relief"], "overtime": b["c_overtime"] * (1 + load["overtime"]) / b["h_overtime"],
        "agency": sim.A["agency_rate_per_hour"], "unfilled": 0.0}
    regular = b["c_regular"] * (1 + load["regular"]) / b["h_regular"]
    hours = {k: b[f"h_{k}"] for k in unit}
    gap = sum(hours.values())
    mix = {k: v / gap for k, v in hours.items()}
    leave_share = (b["absence"] + b["vacation"]) / (b["scheduled"] - b["vacancy"])

    recruited = x["vacancy"] * b["vacancy"]
    extra_required = x["demand"] * SURGE_PER_DEMAND * b["required"]
    change = -x["absence"] * b["absence"] - recruited * (1 - leave_share) + extra_required
    new = {k: hours[k] + change * mix[k] for k in hours}

    def displace(available):
        """Move hours out of overtime, agency and unfilled in proportion to what is left."""
        pool = new["overtime"] + new["agency"] + new["unfilled"]
        moved = min(available, pool)
        for k in ("overtime", "agency", "unfilled"):
            new[k] -= moved * new[k] / pool if pool else 0
        return moved

    relief_added = displace(x["relief"] * b["h_relief"] / b["relief_staff"])
    new["relief"] += relief_added
    float_worked = displace(x["float_ftes"] * FTE_HOURS * FTE_AVAILABLE * x["float_use"])

    staffing = sum((new[k] - hours[k]) * unit[k] for k in unit) + recruited * regular + x["float_ftes"] * FTE_HOURS * regular
    nights = min(b["nights"] * (1 + x["demand"]), b["beds"])
    volume = (nights / b["nights"] - 1) * b["variable"]
    paid = sum(b[c] for c in ("c_regular", "c_leave", "c_relief", "c_overtime", "c_premium", "c_benefits"))
    payroll = paid + staffing - (new["agency"] - hours["agency"]) * unit["agency"]
    wages = x["wage"] * payroll
    required = b["required"] + extra_required
    lost = b["required"] - b["worked"] - b["h_unfilled"]  # late starts and early finishes
    cost = b["actual"] + staffing + volume + wages
    budget = b["budget"] * (1 + x["budget"])
    return dict(cost=cost, change=cost - b["actual"], staffing=staffing, volume=volume, wages=wages, budget=budget, variance=cost - budget,
                coverage=(required - new["unfilled"] - lost) / required, overtime_hours=new["overtime"], agency_hours=new["agency"], relief_hours=new["relief"],
                unfilled_hours=new["unfilled"], float_hours=float_worked, nights=nights, cost_per_night=cost / nights,
                break_even_use=regular / (FTE_AVAILABLE * unit["overtime"]), unit_regular=regular, unit_relief=unit["relief"], unit_overtime=unit["overtime"])


# ---- Check the equations against the simulator -------------------------------------------------
CASES = {
    "One more relief worker per site": dict(extra_relief=1), "Two more relief workers per site": dict(extra_relief=2),
    "Four float FTEs": dict(float_ftes=4), "Sick leave starts 25% less often": dict(sick=0.75), "Vacancies filled in half the time": dict(fill=0.5),
}


def _sums(shifts):
    s = shifts[(shifts.shift_date >= date(2025, 12, 1))]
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
    relief_staff = sum(sum(s["relief"]) for s in sim.A["sites"])
    with ProcessPoolExecutor(max_workers=8) as pool:
        runs = {(s, c): (b, fl) for s, c, b, fl in pool.map(_trial, [(s, c) for s in seeds for c in ["base", *CASES]])}
    rows = []
    for case, p in CASES.items():
        for seed in seeds:
            b, (n, fl) = runs[seed, "base"][0], runs[seed, case]
            full = b | dict(nights=1, beds=1, actual=0, budget=1, variable=0, relief_staff=relief_staff)
            use = fl["float_used"] / (fl["float_paid"] * FTE_AVAILABLE) if fl["float_paid"] else 0.8
            lever = dict(relief=p.get("extra_relief", 0) * 6, float_ftes=p.get("float_ftes", 0), float_use=use,
                         absence=1 - n["absence"] / b["absence"] if "sick" in p else 0, vacancy=1 - n["vacancy"] / b["vacancy"] if "fill" in p else 0)
            m = evaluate(full, **lever)
            cost = lambda z: sum(v for k, v in z.items() if k.startswith("c_"))
            simulated = cost(n) - cost(b) + p.get("float_ftes", 0) * FTE_HOURS * m["unit_regular"]
            rows.append((case, m["staffing"], simulated, m["overtime_hours"] - b["h_overtime"], n["h_overtime"] - b["h_overtime"],
                         m["unfilled_hours"] - b["h_unfilled"], n["h_unfilled"] - b["h_unfilled"], use))
    cols = ["case", "model_cost", "simulated_cost", "model_overtime_hours", "simulated_overtime_hours", "model_unfilled_hours", "simulated_unfilled_hours", "float_use"]
    df = pd.DataFrame(rows, columns=cols)
    out = df.groupby("case", sort=False).mean()
    # Half-width of a 95% interval on the simulated mean across seeds.
    out["simulated_cost_ci"] = 2.07 * df.groupby("case").simulated_cost.std() / len(list(seeds)) ** 0.5
    out["seeds"] = len(list(seeds))
    return out.round(2).reset_index()


if __name__ == "__main__":
    con = sqlite3.connect(DB)
    b = baseline(con)
    total = b.sum()
    pd.options.display.width = 220
    pd.options.display.max_columns = 40
    print(json.dumps({k: round(float(v), 4) for k, v in evaluate(total).items()}, indent=1))
    for name, lv in {"6 relief": dict(relief=6), "4 float": dict(float_ftes=4), "vacancy -50%": dict(vacancy=.5), "absence -20%": dict(absence=.2), "demand +5%": dict(demand=.05)}.items():
        r = evaluate(total, **lv)
        print(f"{name:14} cost {r['change']:>10,.0f}  coverage {r['coverage']:.4f}  OT {r['overtime_hours']:,.0f}  unfilled {r['unfilled_hours']:,.0f}")
    v = validate()
    v.to_csv(ROOT / "docs/scenario_validation.csv", index=False)
    print(v.to_string())
