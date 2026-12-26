"""Simulate 32 months of 24/7 shelter operations from src/assumptions.json.

Results come from the interaction of rotations, vacancies, absences and a limited
relief pool. No KPI value is set directly. Everything is synthetic.
"""
import json
import math
import random
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
A = json.loads((ROOT / "src/assumptions.json").read_text())
D0, D1 = date.fromisoformat(A["start"]), date.fromisoformat(A["end"])
DAYS = [D0 + timedelta(n) for n in range((D1 - D0).days + 1)]
WINTER, SUMMER = {11, 12, 1, 2, 3}, {7, 8}
H = A["shift_hours"]
BASE_RATE = {d["id"]: d["rate"] for d in A["departments"]}

ACCOUNTS = [
    (5100, "Regular wages", "Labour"), (5110, "Paid leave", "Labour"),
    (5120, "Relief wages", "Labour"), (5130, "Overtime", "Labour"),
    (5140, "Agency staffing", "Labour"), (5150, "Night premium", "Labour"),
    (5160, "Benefits and statutory", "Labour"), (6100, "Food", "Non-labour"),
    (6200, "Supplies and laundry", "Non-labour"), (6300, "Utilities", "Non-labour"),
    (6400, "Maintenance", "Non-labour"), (6500, "Lease and insurance", "Non-labour"),
    (6600, "Security and IT contracts", "Non-labour"),
]


def fiscal_year(d):
    """Fiscal years run April to March and take the name of the closing year."""
    return d.year + (d.month >= 4)


def pay_rate(dept, step, fy):
    return round(BASE_RATE[dept] * (1 + A["annual_wage_increase"]) ** (fy - 2025) * (1 + A["pay_step_uplift"] * step), 2)


def posts(site):
    """Minimum staffing: one post is one person required for one 12-hour shift."""
    beds, out = site["beds"], []
    for s in "DN":
        n = {"SUP": 1, "CLS": math.ceil(beds / A["beds_per_client_services_post"][s]),
             "FAC": math.ceil(beds / A["beds_per_facilities_post_day"]) if s == "D"
             else int(beds >= A["night_facilities_post_min_beds"])}
        out += [(s, dept, p) for dept, k in n.items() for p in range(1, k + 1)]
    return out


def demand(seed):
    rng, rows = np.random.default_rng(seed), []
    for site in A["sites"]:
        ar = 0.0
        for i, d in enumerate(DAYS):
            ar = 0.75 * ar + rng.normal(0, 0.028)
            season = 1 + 0.075 * math.cos(2 * math.pi * (d.timetuple().tm_yday - 20) / 365.25)
            weekday = 1.015 if d.weekday() in (4, 5) else 0.995
            level = site["base_demand"] * (1 + A["annual_demand_growth"]) ** (i / 365.25)
            requested = max(0, round(site["beds"] * level * season * weekday * (1 + ar)))
            beds = site["beds"] + (round(site["beds"] * A["winter_overflow_beds"]) if d.month in WINTER else 0)
            used = min(beds, requested)
            rows.append((d, site["id"], beds, requested, used, requested - used))
    return pd.DataFrame(rows, columns=["service_date", "site_id", "beds_available", "beds_requested", "bed_nights", "unmet_requests"])


def staffing(seed, service, extra_relief=0, float_ftes=0):
    """Fill every post for every shift. Cover order: relief, overtime, agency, then unfilled.

    extra_relief adds casual relief workers per site; float_ftes adds full-time network
    float staff on the same rotation. Both exist to test the scenario model.
    """
    r = random.Random(seed)
    staff, counter = {}, 0

    def hire(site, dept, shift, kind, d):
        nonlocal counter
        counter += 1
        e = dict(employee_id=f"E{counter:04d}", site_id=site["id"], department_id=dept, home_shift=shift, employment_type=kind,
                 hire_date=d, end_date=None, pay_step=r.choice([0, 1, 1, 2, 3]) if d == D0 else 0,
                 extra=[], sick=0, reason=None, vacation=False)
        staff[e["employee_id"]] = e
        return e

    occupancy = service.set_index(["service_date", "site_id"]).eval("bed_nights / beds_available").to_dict()
    lines, relief = {}, {}
    for site in A["sites"]:
        for s, dept, p in posts(site):
            for crew in (0, 1):
                e = hire(site, dept, s, "Full-time", D0)
                if r.random() < 0.03:
                    del staff[e["employee_id"]]
                    lines[site["id"], s, dept, p, crew] = dict(e=None, open_until=D0 + timedelta(r.randint(5, 60)))
                else:
                    lines[site["id"], s, dept, p, crew] = dict(e=e, open_until=None)
        relief[site["id"]] = [hire(site, dept, "R", "Relief", D0) for dept, n in zip(("SUP", "CLS", "FAC"), site["relief"]) for _ in range(n)]
        relief[site["id"]] += [hire(site, "CLS", "R", "Relief", D0) for _ in range(extra_relief)]

    rows, float_used, float_paid = [], 0, 0
    for i, d in enumerate(DAYS):
        fy, winter = fiscal_year(d), d.month in WINTER
        vac_p = A["vacation_block_probability"]["summer" if d.month in SUMMER else "december" if d.month == 12 else "other"]
        floats = {s: sum(1 for k in range(float_ftes) if "DN"[k % 2] == s and (i + 4 * (k // 2 % 2)) % 8 < 4 and r.random() > 0.105) for s in "DN"}
        float_paid += sum(H for k in range(float_ftes) if (i + 4 * (k // 2 % 2)) % 8 < 4)
        order = list(enumerate(A["sites"]))
        if float_ftes:  # network float staff go to a random site first, so no site is favoured
            random.Random(seed * 10_000 + i).shuffle(order)
        for si, site in order:
            sid, cycle = site["id"], (i + si) % 8
            crew_on, day_in_block = (0, cycle) if cycle < 4 else (1, cycle - 4)
            # Turnover and recruitment
            for key, line in lines.items():
                if key[0] != sid:
                    continue
                if line["e"] is None:
                    if d >= line["open_until"]:
                        line["e"], line["open_until"] = hire(site, key[2], key[1], "Full-time", d), None
                elif r.random() < A["turnover_annual"][key[1]] * site["turnover"] / 365:
                    line["e"]["end_date"] = d - timedelta(1) if d > D0 else d
                    line["e"] = None
                    line["open_until"] = d + timedelta(max(7, round(r.lognormvariate(math.log(site["days_to_fill"]), 0.4))))
            worked_today = set()
            roster = [(s, dept, p, 0) for s, dept, p in posts(site)]
            if i and occupancy[DAYS[i - 1], sid] > A["surge_occupancy"]:
                roster.append(("N", "CLS", 1 + max(p for s, dep, p in posts(site) if (s, dep) == ("N", "CLS")), 1))
            for s, dept, p, surge in roster:
                e, reason = None, "SURGE"
                if not surge:
                    e = lines[sid, s, dept, p, crew_on]["e"]
                    if e is None:
                        reason = "VACANCY"
                    else:
                        reason = None
                        if day_in_block == 0:
                            e["vacation"] = r.random() < vac_p
                        if e["vacation"]:
                            reason = "VACATION"
                        elif e["sick"] > 0:
                            e["sick"] -= 1
                            reason = e["reason"]
                        else:
                            tired = any((d - x).days <= 14 for x in e["extra"][-2:])
                            ps = A["sick_start_probability"] * site["sick"] * (A["winter_sick_factor"] if winter else 1) * (A["night_sick_factor"] if s == "N" else 1) + A["recent_overtime_sick_add"] * tired
                            u = r.random()
                            if u < A["injury_probability"]:
                                e["sick"], e["reason"] = max(4, round(r.expovariate(1 / A["injury_mean_shifts"]))), "INJURY"
                                reason = "INJURY"
                            elif u < A["injury_probability"] + ps:
                                n = 1
                                while r.random() > 1 / A["sick_mean_shifts"]:
                                    n += 1
                                e["sick"], e["reason"], reason = n - 1, "SICK", "SICK"
                            elif u < A["injury_probability"] + ps + A["personal_probability"]:
                                reason = "PERSONAL"
                source, w = "REGULAR", e
                if reason:
                    source, w = "UNFILLED", None
                    pool = [x for x in relief[sid] if x["department_id"] == dept and x["employee_id"] not in worked_today
                            and sum((d - k).days < 7 for k in x["extra"][-3:]) < A["relief_max_shifts_7_days"]
                            and not (s == "D" and x["extra"] and (d - x["extra"][-1]).days == 1 and x.get("last") == "N")]
                    r.shuffle(pool)
                    w = next((x for x in pool if r.random() < A["relief_acceptance"][s]), None)
                    if w:
                        source = "RELIEF"
                        w["last"] = s
                    elif dept != "SUP" and floats[s] > 0:
                        floats[s] -= 1
                        float_used += H
                        source = "FLOAT"
                    else:
                        # Overtime goes to the off-rotation crew on the same shift, which preserves rest between shifts.
                        off = [lines[k]["e"] for k in lines if k[0] == sid and k[1] == s and k[2] == dept and k[4] != crew_on and lines[k]["e"]]
                        off = [x for x in off if x["employee_id"] not in worked_today and x["sick"] == 0 and not x["vacation"]
                               and sum((d - k).days < 8 for k in x["extra"][-2:]) < A["overtime_max_shifts_8_days"]]
                        r.shuffle(off)
                        w = next((x for x in off if r.random() < A["overtime_acceptance"][dept]), None)
                        if w:
                            source = "OVERTIME"
                        else:
                            notice = 1 if reason in ("VACANCY", "VACATION", "INJURY") else A["short_notice_agency_factor"]
                            if dept != "SUP" and r.random() < site["agency"] * notice:
                                source = "AGENCY"
                    if w:
                        w["extra"].append(d)
                if w:
                    worked_today.add(w["employee_id"])
                hours = 0 if source == "UNFILLED" else H - (r.choice([1, 2, 2, 3, 4]) if r.random() < A["partial_shift_probability"] else 0)
                rate = pay_rate(dept, w["pay_step"], fy) if w else 0
                leave = H * pay_rate(dept, e["pay_step"], fy) if e and reason else 0
                pay = hours * rate
                regular, rel, ot = (pay * (source == k) for k in ("REGULAR", "RELIEF", "OVERTIME"))
                ot *= A["overtime_multiplier"]
                L = A["loading"]
                rows.append((d, sid, s, dept, p, surge, e["employee_id"] if e else None, reason or "NONE", source, w["employee_id"] if w else None,
                             H, 0 if surge else H, hours, H if leave else 0, round(regular, 2), round(leave, 2), round(rel, 2), round(ot, 2),
                             round(hours * A["agency_rate_per_hour"], 2) if source == "AGENCY" else 0,
                             round(hours * A["night_premium_per_hour"], 2) if s == "N" and w else 0,
                             round((regular + leave) * L["regular"] + rel * L["relief"] + ot * L["overtime"], 2)))
    cols = ["shift_date", "site_id", "shift_code", "department_id", "post_no", "is_surge", "scheduled_employee_id", "gap_reason", "coverage_source",
            "worked_employee_id", "required_hours", "scheduled_hours", "worked_hours", "paid_leave_hours", "regular_cost", "leave_cost", "relief_cost",
            "overtime_cost", "agency_cost", "premium_cost", "benefits_cost"]
    shifts = pd.DataFrame(rows, columns=cols)
    shifts.insert(0, "shift_id", range(1, len(shifts) + 1))
    keep = ["employee_id", "site_id", "department_id", "home_shift", "employment_type", "hire_date", "end_date", "pay_step"]
    employees = pd.DataFrame([{k: e[k] for k in keep} for e in staff.values()])
    return shifts, employees, dict(float_used=float_used, float_paid=float_paid)


def incidents(seed, service, shifts):
    rng, rows = np.random.default_rng(seed + 1), []
    g = shifts.groupby(["shift_date", "site_id", "shift_code"])[["required_hours", "worked_hours"]].sum()
    gap = (1 - g.worked_hours / g.required_hours).to_dict()
    w = np.array(A["incident_hour_weights"], float)
    rate = {s["id"]: s["incident_rate"] / 1000 for s in A["sites"]}
    cats, sevs = list(A["incident_mix"]), list(A["severity_mix"])
    for x in service.itertuples():
        for hour in np.repeat(range(24), rng.poisson(x.bed_nights * rate[x.site_id] * w / w.sum())):
            shift = "D" if 7 <= hour < 19 else "N"
            when = pd.Timestamp(x.service_date) + pd.Timedelta(days=int(hour < 7), hours=int(hour), minutes=int(rng.integers(60)))
            sev = rng.choice(sevs, p=list(A["severity_mix"].values()))
            minutes = A["response_median_minutes"][sev] * math.exp(rng.normal(0, 0.45)) * (1 + A["response_gap_effect"] * gap[x.service_date, x.site_id, shift])
            minutes *= A["response_handover_effect"] if hour in (7, 19) else 1
            target = A["response_target_minutes"][sev]
            rows.append((x.service_date, x.site_id, shift, when, int(hour), rng.choice(cats, p=list(A["incident_mix"].values())), sev, round(minutes, 1), target, int(round(minutes, 1) <= target)))
    out = pd.DataFrame(rows, columns=["shift_date", "site_id", "shift_code", "reported_at", "reported_hour", "category", "severity", "response_minutes", "target_minutes", "within_target"])
    out.insert(0, "incident_id", range(1, len(out) + 1))
    return out


def ledger_and_budget(seed, service, shifts):
    rng = np.random.default_rng(seed + 2)
    N, B, L = A["non_labour"], A["budget"], A["loading"]
    months = sorted({d.replace(day=1) for d in DAYS})
    # Budgets cover complete fiscal years, so the last one runs past the reporting date.
    plan_months = [date(y, m, 1) for y in range(2024, 2028) for m in range(1, 13) if date(2024, 4, 1) <= date(y, m, 1) <= date(2027, 3, 1)]
    labour = {5100: "regular_cost", 5110: "leave_cost", 5120: "relief_cost", 5130: "overtime_cost", 5140: "agency_cost", 5150: "premium_cost", 5160: "benefits_cost"}
    sums = shifts.assign(month=[d.replace(day=1) for d in shifts.shift_date]).groupby(["month", "site_id"])[list(labour.values())].sum()
    used = service.assign(month=[d.replace(day=1) for d in service.service_date]).groupby(["month", "site_id"]).bed_nights.sum()
    ledger, budget, volume = [], [], []

    def non_labour(site, m, nights, food_infl, infl):
        t = (m.year - 2024) + (m.month - 4) / 12
        heat = 1 + 0.45 * math.cos(2 * math.pi * (m.month - 1) / 12)
        return {6100: nights * N["food_per_bed_night"] * (1 + food_infl) ** t, 6200: nights * N["supplies_per_bed_night"] * (1 + infl) ** t,
                6300: site["beds"] * N["utilities_per_bed_month"] * heat * (1 + infl) ** t, 6400: site["beds"] * N["maintenance_per_bed_month"] * (1 + infl) ** t,
                6500: site["beds"] * N["occupancy_per_bed_month"] * 1.03 ** int(t), 6600: site["beds"] * N["contracts_per_bed_month"] * (1 + infl) ** t}

    for site in A["sites"]:
        for m in months:
            for acc, col in labour.items():
                ledger.append((m, site["id"], acc, round(sums.loc[(m, site["id"]), col], 2)))
            for acc, v in non_labour(site, m, used[m, site["id"]], N["actual_food_inflation"], N["actual_other_inflation"]).items():
                noise = {6100: .02, 6200: .04, 6300: .07, 6400: .16, 6500: 0, 6600: .03}[acc]
                ledger.append((m, site["id"], acc, round(v * (1 + rng.normal(0, noise)), 2)))
        for m in plan_months:
            days, fy = pd.Period(m, "M").days_in_month, fiscal_year(m)
            cost = dict.fromkeys(labour, 0.0)
            for s, dept, _ in posts(site):
                rate = pay_rate(dept, B["average_pay_step"], fy)
                hours, vac, sick, vacant = H * days, B["planned_leave_share"], B["sick_share"], B["vacancy_share"]
                surge = B["winter_surge_share"] if m.month in WINTER and dept == "CLS" else 0
                cover = hours * (vac + sick + vacant + surge)
                reg, lv = hours * (1 - vac - sick - vacant) * rate, hours * (vac + sick) * rate
                rel, ot = cover * B["cover_mix"]["relief"] * rate, cover * B["cover_mix"]["overtime"] * rate * A["overtime_multiplier"]
                for acc, v in {5100: reg, 5110: lv, 5120: rel, 5130: ot, 5140: cover * B["cover_mix"]["agency"] * A["agency_rate_per_hour"],
                               5150: hours * A["night_premium_per_hour"] if s == "N" else 0, 5160: (reg + lv) * L["regular"] + rel * L["relief"] + ot * L["overtime"]}.items():
                    cost[acc] += v
            # Planned volume uses the simulator's seasonal curve without noise, capped at available beds.
            yr = (date(m.year, m.month, 15) - D0).days / 365.25
            season = 1 + 0.075 * math.cos(2 * math.pi * (date(m.year, m.month, 15).timetuple().tm_yday - 20) / 365.25)
            beds = site["beds"] + (round(site["beds"] * A["winter_overflow_beds"]) if m.month in WINTER else 0)
            nights = round(days * min(beds, site["beds"] * site["base_demand"] * (1 + B["demand_growth"]) ** yr * season))
            volume.append((m, site["id"], nights))
            cost |= non_labour(site, m, nights, B["inflation"], B["inflation"])
            budget += [(m, site["id"], acc, round(v, 2)) for acc, v in cost.items()]
    return (pd.DataFrame(ledger, columns=["month_start", "site_id", "account_id", "amount"]),
            pd.DataFrame(budget, columns=["month_start", "site_id", "account_id", "amount"]),
            pd.DataFrame(volume, columns=["month_start", "site_id", "planned_bed_nights"]))


def dimensions():
    dates = pd.DataFrame({"date_key": [date(2024, 4, 1) + timedelta(n) for n in range((date(2027, 3, 31) - date(2024, 4, 1)).days + 1)]})
    ts = pd.to_datetime(dates.date_key)
    dates["month_start"] = ts.dt.to_period("M").dt.start_time.dt.date
    dates["month_label"] = ts.dt.strftime("%b %Y")
    dates["calendar_year"], dates["month_no"] = ts.dt.year, ts.dt.month
    dates["fiscal_year"] = [fiscal_year(d) for d in dates.date_key]
    dates["fiscal_label"] = ["FY" + str(y) for y in dates.fiscal_year]
    dates["fiscal_month"] = (ts.dt.month - 4) % 12 + 1
    dates["fiscal_quarter"] = "Q" + ((dates.fiscal_month - 1) // 3 + 1).astype(str)
    dates["weekday_no"], dates["weekday_name"] = ts.dt.day_of_week + 1, ts.dt.strftime("%a")
    dates["is_actual"] = [int(d <= D1) for d in dates.date_key]
    sites = pd.DataFrame([dict(site_id=s["id"], site_name=s["name"], region=s["region"], base_beds=s["beds"], posts_per_day=len(posts(s))) for s in A["sites"]])
    return dict(
        dim_date=dates, dim_site=sites,
        dim_department=pd.DataFrame([dict(department_id=d["id"], department_name=d["name"], position_title=d["position"], staff_group="Supervisors" if d["id"] == "SUP" else "Frontline") for d in A["departments"]]),
        dim_shift=pd.DataFrame([("D", "Day", "07:00", "19:00", H, 0.0), ("N", "Night", "19:00", "07:00", H, A["night_premium_per_hour"])],
                               columns=["shift_code", "shift_name", "start_time", "end_time", "paid_hours", "premium_per_hour"]),
        dim_account=pd.DataFrame(ACCOUNTS, columns=["account_id", "account_name", "account_group"]),
        dim_gap_reason=pd.DataFrame([("NONE", "No gap", "None", 0), ("SICK", "Sick", "Unplanned absence", 1), ("PERSONAL", "Personal", "Unplanned absence", 2),
                                     ("INJURY", "Injury", "Unplanned absence", 3), ("VACATION", "Vacation", "Planned leave", 4), ("VACANCY", "Vacant position", "Vacancy", 5),
                                     ("SURGE", "Surge post", "Demand surge", 6)], columns=["gap_reason", "reason_name", "reason_group", "sort_order"]),
        dim_coverage_source=pd.DataFrame([("REGULAR", "Regular", 1), ("RELIEF", "Relief", 2), ("OVERTIME", "Overtime", 3), ("AGENCY", "Agency", 4), ("UNFILLED", "Unfilled", 5)],
                                         columns=["coverage_source", "source_name", "sort_order"]),
        dim_pay_rate=pd.DataFrame([(d["id"], fy, k, pay_rate(d["id"], k, fy), round(pay_rate(d["id"], k, fy) * (1 + A["loading"]["regular"]), 2)) for d in A["departments"] for fy in (2025, 2026, 2027) for k in range(4)],
                                  columns=["department_id", "fiscal_year", "pay_step", "hourly_rate", "loaded_rate"]),
        dim_kpi_target=pd.DataFrame(list(A["targets"].items()), columns=["kpi_id", "target_value"]),
    )


def build(seed=A["seed"]):
    t = dimensions()
    t["fact_daily_service"] = demand(seed)
    t["fact_shift"], t["dim_employee"], _ = staffing(seed, t["fact_daily_service"])
    t["fact_incident"] = incidents(seed, t["fact_daily_service"], t["fact_shift"])
    t["fact_ledger"], t["fact_budget"], t["fact_service_plan"] = ledger_and_budget(seed, t["fact_daily_service"], t["fact_shift"])
    return t


if __name__ == "__main__":
    out = ROOT / "data"
    out.mkdir(exist_ok=True)
    for name, df in build().items():
        df.to_csv(out / f"{name}.csv", index=False, lineterminator="\n")
        print(f"{name:22}{len(df):>8,} rows")
