/* Pure calculations shared by the dashboard and the Node tests. No DOM access here. */
(function (root) {
  const D = typeof module !== "undefined" ? require("./data.js") : DATA;
  const div = (a, b) => (b ? a / b : null);
  const sum = (a, f) => a.reduce((t, x) => t + f(x), 0);
  const LAST = D.months.reduce((k, m, i) => (m[3] ? i : k), 0);

  // Each period lists month indexes and the matching months one year earlier.
  const range = (a, b) => Array.from({ length: b - a + 1 }, (_, i) => a + i);
  const PERIODS = [
    { id: "ytd", name: "Fiscal 2027 to date", label: "April to November 2026", months: range(24, LAST) },
    { id: "t12", name: "Last 12 months", label: "December 2025 to November 2026", months: range(LAST - 11, LAST) },
    { id: "latest", name: "November 2026", label: "November 2026", months: [LAST] },
    { id: "fy26", name: "Fiscal 2026", label: "April 2025 to March 2026", months: range(12, 23) },
    { id: "fy25", name: "Fiscal 2025", label: "April 2024 to March 2025", months: range(0, 11) },
  ];
  PERIODS.forEach((p) => (p.prior = p.months[0] >= 12 ? p.months.map((m) => m - 12) : null));

  // Filters: months (array), site, shift and dept are indexes or null for all.
  const match = (r, f, set) => set.has(r[0]) && (f.site == null || r[1] === f.site);
  const matchShift = (r, f, set) => match(r, f, set) && (f.shift == null || r[2] === f.shift);
  const matchPost = (r, f, set) => matchShift(r, f, set) && (f.dept == null || r[3] === f.dept);

  function workforce(f) {
    const set = new Set(f.months), t = Object.fromEntries(D.measures.map((m) => [m, 0]));
    for (const r of D.workforce) if (matchPost(r, f, set)) D.measures.forEach((m, i) => (t[m] += r[4 + i]));
    return { ...t, coverage: div(t.worked_hours, t.required_hours), overtime_share: div(t.overtime_hours, t.worked_hours), absence_rate: div(t.absence_hours, t.scheduled_hours),
      vacancy_rate: div(t.vacancy_hours, t.scheduled_hours), not_worked: t.required_hours - t.worked_hours };
  }

  function finance(f) {
    const set = new Set(f.months), actual = D.accounts.map(() => 0), budget = D.accounts.map(() => 0);
    let known = false;
    for (const r of D.finance) if (match(r, f, set)) {
      r[3].forEach((v, i) => (budget[i] += v));
      if (r[2]) { known = true; r[2].forEach((v, i) => (actual[i] += v)); }
    }
    const a = sum(actual, (x) => x), b = sum(budget, (x) => x);
    const labour = D.accounts.reduce((t, x, i) => t + (x[2] === "Labour" ? actual[i] : 0), 0);
    return { accounts: { actual, budget }, actual: known ? a : null, budget: b, variance: a - b, variance_pct: div(a - b, b), labour, other: a - labour };
  }

  function service(f) {
    const set = new Set(f.months), t = [0, 0, 0, 0, 0];
    for (const r of D.service) if (match(r, f, set)) for (let i = 0; i < 5; i++) t[i] += r[2 + i];
    return { beds: t[0], requested: t[1], nights: t[2], unmet: t[3], planned: t[4], occupancy: div(t[2], t[0]) };
  }

  function incidents(f) {
    const set = new Set(f.months);
    const cube = D.categories.map(() => [[0, 0], [0, 0], [0, 0]]);
    let n = 0, ok = 0;
    for (const r of D.incidents) if (matchShift(r, f, set)) { cube[r[3]][r[4]][0] += r[5]; cube[r[3]][r[4]][1] += r[6]; n += r[5]; ok += r[6]; }
    const hours = Array.from({ length: 24 }, () => [0, 0]);
    for (const r of D.hours) if (match(r, f, set) && (f.shift == null || (r[2] >= 7 && r[2] < 19 ? 0 : 1) === f.shift)) { hours[r[2]][0] += r[3]; hours[r[2]][1] += r[4]; }
    const bands = Array.from({ length: 4 }, () => [0, 0]);
    for (const r of D.bands) if (matchShift(r, f, set)) { bands[r[3]][0] += r[4]; bands[r[3]][1] += r[5]; }
    return { n, ok, response: div(ok, n), cube, hours, bands };
  }

  function gaps(f) {
    const set = new Set(f.months), t = D.reasons.map(() => [0, 0, 0, 0]);
    for (const r of D.gaps) if (matchPost(r, f, set)) t[r[4]][r[5]] += r[6];
    return t;
  }

  // Overtime by person, largest first, cut into five equal groups (extra people join the first groups, as SQL NTILE does).
  function overtimeFifths(f) {
    const set = new Set(f.months), by = new Map();
    for (const r of D.overtime) if (matchPost(r, f, set)) by.set(r[4], (by.get(r[4]) || 0) + r[5]);
    const h = [...by.values()].sort((a, b) => b - a), total = sum(h, (x) => x), out = [];
    for (let i = 0, k = 0; i < 5; i++) {
      const n = Math.floor(h.length / 5) + (i < h.length % 5 ? 1 : 0), part = h.slice(k, k + n);
      k += n;
      out.push({ people: n, hours: sum(part, (x) => x), share: div(sum(part, (x) => x), total) || 0 });
    }
    return out;
  }

  // Overtime cost change = more gaps + more reliance on overtime + higher rate.
  function overtimeDrivers(f, prior) {
    const part = (m) => { const w = workforce({ ...f, months: m }), gap = w.relief_hours + w.overtime_hours + w.agency_hours + w.unfilled_hours; return { gap, s: div(w.overtime_hours, gap) || 0, r: div(w.overtime_cost, w.overtime_hours) || 0, c: w.overtime_cost }; };
    const a = part(prior), b = part(f.months);
    return { prior: a.c, gaps: (b.gap - a.gap) * a.s * a.r, reliance: b.gap * (b.s - a.s) * a.r, rate: b.gap * b.s * (b.r - a.r), current: b.c };
  }

  // Fiscal 2027 outlook: last year's month x year-to-date growth, by account group.
  function outlook(site) {
    const at = (m) => finance({ months: Array.isArray(m) ? m : [m], site });
    const now = at(range(24, LAST)), was = at(range(12, LAST - 12)), gl = now.labour / was.labour, go = now.other / was.other;
    const rows = range(24, 35).map((m) => { const x = at(m), p = at(m - 12); return { m, actual: x.actual, budget: x.budget, forecast: m > LAST ? p.labour * gl + p.other * go : null }; });
    return { rows, total: sum(rows, (r) => r.actual ?? r.forecast), budget: sum(rows, (r) => r.budget) };
  }

  // Share of required hours covered for each week and shift, for one site.
  function weekly(site, shift, months) {
    const first = new Date(D.first_day + "T00:00:00Z"), start = new Date(D.months[months[0]][0] + "T00:00:00Z"), endM = D.months[months[months.length - 1] + 1];
    const a = (start - first) / 864e5, b = Math.min(endM ? (new Date(endM[0] + "T00:00:00Z") - first) / 864e5 : Infinity, D.daily[0].length), out = [];
    for (let i = a; i < b; i += 7) {
      const days = D.daily[site * 2 + shift].slice(i, Math.min(i + 7, b));
      out.push({ from: new Date(+first + i * 864e5), days: days.length, value: sum(days, (x) => x) / days.length / 100, worst: Math.min(...days) / 100 });
    }
    return out;
  }

  /* Same equations as src/scenario.py. */
  function staffing(b, frontline, x) {
    const S = D.scenario, unit = { relief: b.h_relief ? (b.c_relief * (1 + S.loading.relief)) / b.h_relief : 0, overtime: b.h_overtime ? (b.c_overtime * (1 + S.loading.overtime)) / b.h_overtime : 0, agency: S.agency_rate, unfilled: 0 };
    const regular = (b.c_regular * (1 + S.loading.regular)) / b.h_regular, keys = Object.keys(unit), gap = sum(keys, (k) => b["h_" + k]);
    const leave = (b.absence + b.vacation) / (b.scheduled - b.vacancy), recruited = x.vacancy * b.vacancy, extra = frontline ? x.demand * S.surge_per_demand * b.required : 0;
    const change = -x.absence * b.absence - recruited * (1 - leave) + extra, now = Object.fromEntries(keys.map((k) => [k, b["h_" + k] * (1 + change / gap)]));
    const displace = (available) => {
      const pool = now.overtime + now.agency + now.unfilled, moved = Math.min(available, pool);
      for (const k of ["overtime", "agency", "unfilled"]) now[k] *= pool ? 1 - moved / pool : 0;
      return moved;
    };
    const ftes = frontline ? x.float_ftes : 0;
    if (frontline) now.relief += displace((x.relief * b.h_relief) / b.relief_staff);
    displace(ftes * S.fte_hours * S.fte_available * x.float_use);
    const cost = sum(keys, (k) => (now[k] - b["h_" + k]) * unit[k]) + recruited * regular + ftes * S.fte_hours * regular;
    const paid = b.c_regular + b.c_leave + b.c_relief + b.c_overtime + b.c_premium + b.c_benefits;
    return { cost, required: b.required + extra, lost: b.required - b.worked - b.h_unfilled, ...now, payroll: paid + cost - (now.agency - b.h_agency) * unit.agency, breakEven: regular / (S.fte_available * unit.overtime) };
  }

  function scenario(levers, site) {
    const S = D.scenario, x = { ...S.defaults, ...levers }, ids = site == null ? D.sites.map((s) => s[0]) : [D.sites[site][0]];
    const add = (o) => ids.reduce((t, id) => { for (const k in o[id]) t[k] = (t[k] || 0) + o[id][k]; return t; }, {});
    const f = staffing(add(S.groups.frontline), true, x), v = staffing(add(S.groups.supervisors), false, x), s = add(S.sites), t = (k) => f[k] + v[k];
    const nights = Math.min(s.nights * (1 + x.demand), s.beds), volume = (nights / s.nights - 1) * s.variable, wages = x.wage * t("payroll");
    const cost = s.actual + t("cost") + volume + wages, budget = s.budget * (1 + x.budget);
    return { cost, change: cost - s.actual, staffing: t("cost"), volume, wages, budget, variance: cost - budget, coverage: (t("required") - t("unfilled") - t("lost")) / t("required"),
      overtime: t("overtime"), agency: t("agency"), relief: t("relief"), unfilled: t("unfilled"), nights, costPerNight: cost / nights, breakEven: f.breakEven, base: s.actual };
  }

  const M = { PERIODS, LAST, workforce, finance, service, incidents, gaps, overtimeFifths, overtimeDrivers, outlook, weekly, scenario, div, sum };
  if (typeof module !== "undefined") module.exports = M;
  else root.MODEL = M;
})(typeof window !== "undefined" ? window : globalThis);
