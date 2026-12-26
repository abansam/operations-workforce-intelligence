/* Dashboard views. Numbers come from model.js; this file formats and draws them. */
const M = MODEL, $ = (s, e = document) => e.querySelector(s);
const MONTH = D => new Date(D + "T00:00:00Z");
const mon = (i, long) => MONTH(DATA.months[i][0]).toLocaleDateString("en-CA", { month: "short", year: long ? "numeric" : "2-digit", timeZone: "UTC" }).replace(".", "");
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const neg = (s, v) => (v < 0 ? "−" : "") + s;
const money = (v) => neg("$" + (Math.abs(v) >= 1e6 ? (Math.abs(v) / 1e6).toFixed(2) + "M" : Math.abs(v) >= 1e4 ? Math.round(Math.abs(v) / 1e3) + "K" : Math.round(Math.abs(v)).toLocaleString("en-CA")), Math.round(v));
const dollars = (v) => neg("$" + Math.abs(Math.round(v)).toLocaleString("en-CA"), Math.round(v));
const signed = (v, f) => (v > 0 ? "+" : "") + f(v);
const pct = (v, d = 1) => (v == null ? "n/a" : neg((Math.abs(v) * 100).toFixed(d) + "%", +(v * 100).toFixed(d)));
const pts = (v) => signed(v, (x) => neg(Math.abs(x * 100).toFixed(1), +(x * 100).toFixed(1))) + " pts";
const int = (v) => neg(Math.abs(Math.round(v)).toLocaleString("en-CA"), Math.round(v));
const rate = (v) => "$" + v.toFixed(2);
const T = DATA.targets, C = { relief: "var(--relief)", overtime: "var(--overtime)", agency: "var(--agency)", unfilled: "var(--bad)", slate: "var(--slate)", faint: "var(--faint)" };
const siteName = (i) => DATA.sites[i][1];

const PAGES = [["overview", "Overview", ["period", "site"]], ["workforce", "Workforce", ["period", "site", "shift", "dept"]], ["finance", "Finance", ["period", "site"]],
  ["operations", "Operations", ["period", "site", "shift"]], ["scenarios", "Scenarios", ["site"]], ["method", "Definitions and checks", []], ["report", "Executive report", ["period", "site"]]];
const part = {};
const state = { page: "overview", period: "ytd", site: null, shift: null, dept: null, levers: null };

/* ---------- drawing ---------- */
const jobs = [];
function ticks(lo, hi, n = 4) {
  const step0 = (hi - lo) / n || 1, mag = 10 ** Math.floor(Math.log10(step0)), step = [1, 2, 2.5, 5, 10].map((k) => k * mag).find((s) => s >= step0), out = [];
  for (let v = Math.floor(lo / step + 1e-9) * step; v < hi + step * 0.999; v += step) out.push(+v.toFixed(10));
  return out;
}
/** Finds a free spot for a label near its point, so close points stay readable. */
function placer(points) {
  const used = points.map(([x, y]) => ({ x: x - 9, y: y + 4, w: 18 }));
  return (x, y, w) => {
    const dy = [0, 14, -14, 28, -28, 42].find((d) => !used.some((u) => Math.abs(u.y - y - d) < 13 && x < u.x + u.w && u.x < x + w)) ?? 0;
    used.push({ x, y: y + dy, w });
    return y + dy;
  };
}
const line = (x1, y1, x2, y2, c) => `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" class="${c}"/>`;
const label = (x, y, s, a = "start", c = "") => `<text x="${x}" y="${y}" text-anchor="${a}" class="${c}">${esc(s)}</text>`;
const rect = (x, y, w, h, fill, extra = "") => `<rect x="${x}" y="${y}" width="${Math.max(0, w)}" height="${Math.max(0, h)}" fill="${fill}" ${extra}/>`;
const hit = (x, y, w, h, tip) => `<rect class="hit" x="${x}" y="${y}" width="${w}" height="${h}" data-tip="${esc(tip)}"/>`;
const HATCH = `<defs><pattern id="hatch" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="5" height="5" fill="#fff"/><rect width="1.8" height="5" fill="#3a424d"/></pattern></defs>`;
/** Column with a rounded data end and a square baseline. */
const column = (x, y, w, h, fill, extra = "") => { const r = Math.min(3, w / 2, h); return h <= 0 ? "" : `<path d="M${x} ${y + h}V${y + r}q0 ${-r} ${r} ${-r}h${w - 2 * r}q${r} 0 ${r} ${r}V${y + h}z" fill="${fill}" ${extra}/>`; };

function frame(w, h, { lo, hi, fmt, left = 46, right = 8, top = 10, bottom = 24, n = 4 }) {
  const t = ticks(lo, hi, n), a = Math.min(lo, t[0]), b = t[t.length - 1], y = (v) => top + (1 - (v - a) / (b - a)) * (h - top - bottom);
  const grid = t.map((v) => line(left, y(v), w - right, y(v), Math.abs(v) < 1e-9 ? "axis" : "gridl") + label(left - 8, y(v) + 4, fmt(v), "end")).join("");
  return { y, grid, left, right, bottom: h - bottom, plot: w - left - right, base: y(Math.max(a, 0)), a, b };
}
/** Categorical x axis: labels thin out when columns get narrow. */
function xaxis(f, labels, h, everyMin = 46) {
  const band = f.plot / labels.length, every = Math.ceil(everyMin / band);
  return { band, x: (i) => f.left + band * i, labels: labels.map((s, i) => (i % every === 0 ? label(f.left + band * (i + 0.5), h - 7, s, "middle") : "")).join("") };
}
const svg = (w, h, title, body) => `<svg class="c" viewBox="0 0 ${w} ${h}" height="${h}" role="img" aria-label="${esc(title)}">${body}</svg>`;

/** A titled chart with an optional legend and a data table for keyboard and screen-reader use. */
function chart({ title, note = "", span = "", key = [], draw, head, rows }) {
  const id = "p" + jobs.length;
  jobs.push({ id, title, draw });
  const legend = key.length ? `<div class="key">${key.map(([n, c, k = ""]) => `<span><i class="${k}" style="${k === "l" ? "border-color" : "background"}:${c}"></i>${n}</span>`).join("")}</div>` : "";
  return `<section class="block ${span}"><h2>${title}</h2>${note ? `<p>${note}</p>` : ""}${legend}<div class="plot" id="${id}"></div>${head ? `<details><summary>View as table</summary><div class="scroll">${table(head, rows)}</div></details>` : ""}</section>`;
}
const table = (head, rows, cls = "") => `<table class="${cls}"><thead><tr>${head.map((h) => `<th scope="col">${h}</th>`).join("")}</tr></thead><tbody>${rows.map((r) => (typeof r === "string" ? r : `<tr>${r.map((c) => `<td>${c}</td>`).join("")}</tr>`)).join("")}</tbody></table>`;
const block = (title, note, body, span = "") => `<section class="block ${span}"><h2>${title}</h2>${note ? `<p>${note}</p>` : ""}<div class="plot scroll">${body}</div></section>`;
const lede = (h, p) => `<header class="lede"><h1>${h}</h1><p>${p}</p></header>`;
const figures = (items) => `<dl class="figures">${items.map(([k, v, s]) => `<div><dt>${k}</dt><dd>${v}<small>${s}</small></dd></div>`).join("")}</dl>`;
const tone = (v, bad = 1) => (v * bad > 0 ? "bad" : v * bad < 0 ? "good" : "");
/** One status rule everywhere: within 1% of the target counts as on target. */
const standing = (v, t, way) => (Math.abs(v - t) <= 0.01 * t ? ["On target", ""] : (v - t) * way > 0 ? ["Better", "good"] : ["Missed", "bad"]);

function spark(vals, target) {
  const w = 128, h = 26, ok = vals.filter((v) => v != null), lo = Math.min(...ok, target ?? Infinity), hi = Math.max(...ok, target ?? -Infinity), y = (v) => 3 + (1 - (v - lo) / (hi - lo || 1)) * (h - 6), x = (i) => 2 + (i * (w - 8)) / (vals.length - 1);
  return `<svg class="spark" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true">${target != null ? `<line x1="0" x2="${w}" y1="${y(target)}" y2="${y(target)}" stroke="#a9afb8" stroke-dasharray="3 3"/>` : ""}<polyline points="${vals.map((v, i) => x(i) + "," + y(v)).join(" ")}" fill="none" stroke="#3a424d" stroke-width="1.6"/><circle cx="${x(vals.length - 1)}" cy="${y(vals.at(-1))}" r="3" fill="#c98500"/></svg>`;
}

/* ---------- shared context ---------- */
function context() {
  const p = M.PERIODS.find((x) => x.id === state.period), uses = PAGES.find((x) => x[0] === state.page)[2], pick = (k) => (uses.includes(k) ? state[k] : null);
  const f = { months: p.months, site: pick("site"), shift: pick("shift"), dept: pick("dept") }, prior = p.prior && { ...f, months: p.prior };
  return { p, f, prior, scope: f.site == null ? "The network" : siteName(f.site), last24: M.PERIODS[0].months.at(-1) - p.months.at(-1) };
}
const trailing = (end, n) => Array.from({ length: Math.min(n, end + 1) }, (_, i) => end - Math.min(n, end + 1) + 1 + i);
const vs = (now, was, f) => (was == null ? "No earlier year to compare" : `${signed(now - was, f)} on last year`);

/* ---------- pages ---------- */
function overview() {
  const { p, f, prior, scope } = context(), w = M.workforce(f), $f = M.finance(f), s = M.service(f), inc = M.incidents(f);
  const pw = prior && M.workforce(prior), pf = prior && M.finance(prior), ps = prior && M.service(prior), pi = prior && M.incidents(prior);
  const full = $f.variance + w.unworked_value, share = w.not_worked / w.required_hours, months = trailing(p.months.at(-1), 24);
  const head = $f.variance <= 0 && full > 0 ? `${scope} is ${money(-$f.variance)} under budget because ${pct(share)} of required hours went unworked.`
    : $f.variance <= 0 ? `${scope} is ${money(-$f.variance)} under budget and would stay under with every post filled.`
    : `${scope} is ${money($f.variance)} over budget, with ${pct(share)} of required hours still unworked.`;
  const sub = `Filling those ${int(w.not_worked)} hours at standard pay rates would have cost about ${money(w.unworked_value)}, which moves the result to ${money(Math.abs(full))} ${full > 0 ? "over" : "under"} budget. ${p.label}.`;

  // Difference from budget, account group by account group
  const acc = (names) => names.reduce((t, n) => { const i = DATA.accounts.findIndex((a) => a[1] === n); return t + $f.accounts.actual[i] - $f.accounts.budget[i]; }, 0);
  const steps = [["Regular wages", acc(["Regular wages"])], ["Paid leave", acc(["Paid leave"])], ["Overtime", acc(["Overtime"])], ["Relief", acc(["Relief wages"])], ["Agency", acc(["Agency staffing"])], ["Premium, benefits", acc(["Night premium", "Benefits and statutory"])],
    ["Food", acc(["Food"])], ["Other non-labour", acc(["Supplies and laundry", "Utilities", "Maintenance", "Lease and insurance", "Security and IT contracts"])], ["Result", $f.variance, "total"], ["Unworked hours", w.unworked_value, "extra"], ["If fully staffed", full, "total"]];
  const bridge = chart({ title: "How the result was built, and what it leaves out", note: "Difference from budget by cost line. Bars above zero add cost.", key: [["Over budget", "var(--bad)"], ["Under budget", "var(--good)"], ["Result", C.slate], ["Not in the ledger", C.slate, "h"]],
    head: ["Step", "Difference from budget"], rows: steps.map((x) => [x[0], signed(x[1], dollars)]),
    draw(W) {
      const small = W < 620, H = small ? 330 : 300; let run = 0;
      const bars = steps.map(([n, v, k]) => { const from = k === "total" ? 0 : run, to = k === "total" ? v : run + v; run = to; return { n, v, k, from, to }; });
      const a = frame(W, H, { lo: Math.min(0, ...bars.map((b) => b.to)), hi: Math.max(0, ...bars.map((b) => b.to)), fmt: money, bottom: small ? 74 : 40, top: 22 }), band = a.plot / bars.length, bw = Math.min(38, band * 0.62);
      return svg(W, H, this.title, HATCH + a.grid + bars.map((b, i) => {
        const x = a.left + band * i + (band - bw) / 2, y0 = a.y(Math.max(b.from, b.to)), h = Math.max(1.5, Math.abs(a.y(b.from) - a.y(b.to))), fill = b.k === "total" ? C.slate : b.k ? "url(#hatch)" : b.v > 0 ? C.unfilled : "var(--good)";
        const cx = x + bw / 2, words = b.n.split(" "), mid = Math.ceil(words.length / 2);
        const name = small ? `<text transform="translate(${cx + 4} ${a.bottom + 12}) rotate(-52)" text-anchor="end">${b.n}</text>` : label(cx, a.bottom + 16, words.slice(0, mid).join(" "), "middle", b.k ? "n" : "") + label(cx, a.bottom + 30, words.slice(mid).join(" "), "middle", b.k ? "n" : "");
        return (i < bars.length - 1 ? line(x + bw, a.y(b.to), x + band, a.y(b.to), "gridl") : "") + rect(x, y0, bw, h, fill, b.k === "extra" ? 'stroke="#3a424d"' : "") + (small && !b.k && h < 16 ? "" : label(cx, b.to >= b.from ? y0 - 6 : y0 + h + 14, small ? money(b.v) : signed(b.v, money), "middle", small ? "v xs" : "v")) + name + hit(a.left + band * i, 0, band, a.bottom, `${b.n}\n${signed(b.v, dollars)}`);
      }).join(""));
    } });

  const mSeries = (fn) => months.map((m) => fn({ ...f, months: [m] }));
  const kpi = (name, now, was, target, series, fmt, dfmt, way, tname = "Target") => {
    const [word, cls] = way ? standing(now, target, way) : ["", ""];
    return `<tr><td>${name}</td><td>${spark(series, way && tname === "Target" ? target : null)}</td><td><b>${fmt(now)}</b></td><td>${target == null ? "" : fmt(target)}</td><td>${target == null ? "" : dfmt(now - target)}</td><td>${was == null ? "" : fmt(was)}</td><td class="status ${cls}">${word}</td></tr>`;
  };
  const board = block("Scorecard", `Trend covers ${months.length} months to ${mon(months.at(-1), 1)}. The dashed line marks the target.`, table(["Measure", "Trend", "Actual", "Target or budget", "Gap", "Last year", "Status"], [
    kpi("Operating cost", $f.actual, pf?.actual, $f.budget, mSeries((x) => M.finance(x).actual), money, (v) => signed(v, money), -1, "Budget"),
    kpi("Staffing coverage", w.coverage, pw?.coverage, T.coverage, mSeries((x) => M.workforce(x).coverage), pct, pts, 1),
    kpi("Overtime share of hours", w.overtime_share, pw?.overtime_share, T.overtime_share, mSeries((x) => M.workforce(x).overtime_share), pct, pts, -1),
    kpi("Unplanned absence", w.absence_rate, pw?.absence_rate, T.absence_rate, mSeries((x) => M.workforce(x).absence_rate), pct, pts, -1),
    kpi("Vacancy rate", w.vacancy_rate, pw?.vacancy_rate, T.vacancy_rate, mSeries((x) => M.workforce(x).vacancy_rate), pct, pts, -1),
    kpi("Response within target", inc.response, pi?.response, T.response_within_target, mSeries((x) => M.incidents(x).response), pct, pts, 1),
    kpi("Bed occupancy", s.occupancy, ps?.occupancy, null, mSeries((x) => M.service(x).occupancy), pct, pts, 0),
    kpi("Cost per bed night", $f.actual / s.nights, pf && pf.actual / ps.nights, $f.budget / s.planned, mSeries((x) => M.finance(x).actual / M.service(x).nights), rate, (v) => signed(v, (z) => neg("$" + Math.abs(z).toFixed(2), z)), -1, "Budget"),
  ]), "s8");

  const all = { ...f, site: null }, bySite = DATA.sites.map((_, i) => ({ i, w: M.workforce({ ...all, site: i }) })).sort((a, b) => a.w.coverage - b.w.coverage), nw = M.workforce(all), two = bySite.slice(0, 2);
  const gapShare = M.sum(two, (x) => x.w.not_worked) / nw.not_worked, reqShare = M.sum(two, (x) => x.w.required_hours) / nw.required_hours;
  const plan = M.scenario(DATA.scenario.saved.find((x) => x.id === "balanced").levers), base = M.scenario({}), ni = M.incidents(all).hours, hand = [7, 19].reduce((t, h) => [t[0] + ni[h][0], t[1] + ni[h][1]], [0, 0]), tot = ni.reduce((t, h) => [t[0] + h[0], t[1] + h[1]], [0, 0]);
  const actions = `<section class="block s4"><h2>Recommended network actions</h2><p>Based on all sites, ${p.label}. Scenario figures are simulated.</p><ol class="actions">
    <li><div><strong>Fill ${siteName(two[0].i)} and ${siteName(two[1].i)} first</strong><p>They hold ${pct(gapShare, 0)} of unworked hours with ${pct(reqShare, 0)} of required hours.</p></div></li>
    <li><div><strong>Fund relief, recruitment and attendance together</strong><p>The balanced plan cuts overtime hours by ${pct(1 - plan.overtime / base.overtime, 0)} and lifts coverage from ${pct(base.coverage)} to ${pct(plan.coverage)} for about ${money(plan.change)} a year, before any hiring or attendance programme costs. It does not reach the ${pct(T.coverage, 0)} target.</p></div></li>
    <li><div><strong>Protect the 07:00 and 19:00 handovers</strong><p>${pct(hand[1] / hand[0], 0)} of incidents in those hours meet the response target, against ${pct((tot[1] - hand[1]) / (tot[0] - hand[0]), 0)} at other times. Test a 30-minute overlap at one site.</p></div></li></ol></section>`;

  Object.assign(part, { head, sub, bridge, board, strip: strip(f), sites: scorecard(f), base, plan, two, gapShare, reqShare, hand, tot });
  return lede(head, sub) + (part.figures = figures([
    ["Operating cost", money($f.actual), `<b class="${tone($f.variance)}">${signed($f.variance_pct, pct)}</b> against ${money($f.budget)} budget`], ["Staffing coverage", pct(w.coverage), `<b class="${tone(w.coverage - T.coverage, -1)}">${pts(w.coverage - T.coverage)}</b> against ${pct(T.coverage, 0)} target`],
    ["Overtime pay", money(w.overtime_cost), pw ? `<b class="${tone(w.overtime_cost - pw.overtime_cost)}">${signed(w.overtime_cost / pw.overtime_cost - 1, pct)}</b> on last year` : "No earlier year to compare"], ["Unworked hours", int(w.not_worked), `Worth ${money(w.unworked_value)} at standard rates`]])) +
    `<div class="grid">${bridge}${board}${actions}${part.strip}${part.sites}</div>`;
}

/** Weekly coverage for each site and shift: the shape of a 24/7 operation on one screen. */
function strip(f) {
  const ids = f.site == null ? DATA.sites.map((_, i) => i) : [f.site], weeks = ids.flatMap((s) => [0, 1].map((k) => ({ s, k, v: M.weekly(s, k, f.months) })));
  const shade = (v) => (v >= T.coverage ? "#e7eaed" : v >= 0.93 ? "#f3cfc9" : v >= 0.87 ? "#e29a90" : v >= 0.8 ? "#cb5a4c" : "#8f1a12");
  const day = (d) => d.toLocaleDateString("en-CA", { month: "short", day: "numeric", timeZone: "UTC" });
  return chart({ title: "Where coverage broke down, week by week", note: `Each cell is one week for one shift. Nights carry ${pct(M.workforce({ ...f, shift: 1 }).not_worked / M.workforce(f).not_worked, 0)} of unworked hours.`, key: [["97% or more", "#e7eaed"], ["93 to 97%", "#f3cfc9"], ["87 to 93%", "#e29a90"], ["80 to 87%", "#cb5a4c"], ["Below 80%", "#8f1a12"]],
    head: ["Site and shift", "Weeks", "Weeks on target", "Lowest week"], rows: weeks.map((r) => [`${siteName(r.s)}, ${r.k ? "night" : "day"}`, r.v.length, r.v.filter((x) => x.value >= T.coverage).length, pct(Math.min(...r.v.map((x) => x.value)))]),
    draw(W) {
      const left = W < 620 ? 88 : 128, rh = state.page === "report" ? 13 : 17, gapY = state.page === "report" ? 6 : 9, n = weeks[0].v.length, cw = (W - left) / n, H = ids.length * (rh * 2 + gapY) + 20;
      let out = "", seen = "";
      ids.forEach((s, j) => [0, 1].forEach((k) => {
        const y = j * (rh * 2 + gapY) + k * rh, r = weeks[j * 2 + k];
        out += (k ? "" : label(0, y + rh - 4, siteName(s), "start", "n")) + label(left - 8, y + rh - 4, W < 620 ? "DN"[k] : ["Day", "Night"][k], "end");
        r.v.forEach((c, i) => (out += rect(left + i * cw, y, cw - 1.5, rh - 1.5, shade(c.value), `data-tip="${esc(`${siteName(s)}, ${k ? "night" : "day"}\nWeek of ${day(c.from)}${c.days < 7 ? ` (${c.days} days)` : ""}\nCoverage ${pct(c.value)}\nWorst day ${pct(c.worst, 0)}`)}"`)));
      }));
      weeks[0].v.forEach((c, i) => { const m = c.from.toLocaleDateString("en-CA", { month: "short", timeZone: "UTC" }).replace(".", ""); if (m !== seen && (i === 0 || cw * 4 > 26)) { out += label(left + i * cw, H - 4, m); seen = m; } });
      return svg(W, H, this.title, out);
    } });
}

function scorecard(f) {
  const rows = DATA.sites.map((x, i) => { const g = { ...f, site: i, shift: null, dept: null }, w = M.workforce(g), $f = M.finance(g), s = M.service(g), n = M.incidents(g); return { i, w, $f, s, n }; }).sort((a, b) => a.w.coverage - b.w.coverage);
  const heat = (v, t, way, spread) => { const d = (v - t) * way; return d >= 0 ? "" : `style="background:rgba(180,35,24,${Math.min(0.34, 0.06 + (-d / spread) * 0.3).toFixed(2)})"`; };
  return block("Site scorecard", "Lowest coverage first. Shading marks distance from target. Select a site to filter the report.", table(["Site", "Coverage", "Overtime", "Vacancy", "Absence", "Occupancy", "Cost per bed night", "Incidents per 1,000", "Response in target", "Against budget"],
    rows.map(({ i, w, $f, s, n }) => `<tr class="pick ${state.site === i ? "on" : ""}" data-site="${i}"><td><button type="button">${siteName(i)}</button></td><td ${heat(w.coverage, T.coverage, 1, 0.11)}>${pct(w.coverage)}</td><td ${heat(w.overtime_share, T.overtime_share, -1, 0.06)}>${pct(w.overtime_share)}</td><td ${heat(w.vacancy_rate, T.vacancy_rate, -1, 0.06)}>${pct(w.vacancy_rate)}</td><td ${heat(w.absence_rate, T.absence_rate, -1, 0.06)}>${pct(w.absence_rate)}</td><td>${pct(s.occupancy)}</td><td>${rate($f.actual / s.nights)}</td><td>${((1000 * n.n) / s.nights).toFixed(1)}</td><td ${heat(n.response, T.response_within_target, 1, 0.1)}>${pct(n.response)}</td><td>${signed($f.variance_pct, pct)}</td></tr>`)));
}

function workforce() {
  const { p, f, prior, scope } = context(), w = M.workforce(f), pw = prior && M.workforce(prior), g = M.gaps(f), src = ["Relief", "Overtime", "Agency", "Unfilled"], hues = [C.relief, C.overtime, C.agency, C.unfilled];
  const byReason = DATA.reasons.map((r, i) => ({ r, v: g[i], t: M.sum(g[i], (x) => x) })).filter((x) => x.t).sort((a, b) => b.t - a.t), total = M.sum(byReason, (x) => x.t);
  const months = trailing(p.months.at(-1), 24), data = months.map((m) => { const x = M.workforce({ ...f, months: [m] }); return { m, v: [x.relief_hours, x.overtime_hours, x.agency_hours, x.unfilled_hours].map((h) => (x.required_hours ? h / x.required_hours : 0)), h: [x.relief_hours, x.overtime_hours, x.agency_hours, x.unfilled_hours] }; });
  const fifths = M.overtimeFifths(f), people = M.sum(fifths, (x) => x.people), unfilled = M.sum(g, (x) => x[3]);
  const cover = chart({ title: "How gaps were covered", note: "Share of required hours that the scheduled employee did not work, by month.", span: "s6", key: src.map((s, i) => [s, hues[i]]), head: ["Month", ...src.map((s) => s + " hours")], rows: data.map((d) => [mon(d.m, 1), ...d.h.map(int)]),
    draw(W) {
      const H = state.page === "report" ? 185 : 270, a = frame(W, H, { lo: 0, hi: Math.max(...data.map((d) => M.sum(d.v, (x) => x))), fmt: (v) => pct(v, 0) }), x = xaxis(a, data.map((d) => mon(d.m)), H), bw = Math.min(24, x.band * 0.68);
      return svg(W, H, this.title, a.grid + x.labels + data.map((d, i) => { let t = 0; const px = x.x(i) + (x.band - bw) / 2; return d.v.map((v, k) => { const y1 = a.y(t + v), hh = a.y(t) - y1; t += v; return k === 3 ? column(px, y1, bw, hh, hues[k]) : rect(px, y1 + 1.5, bw, hh - 1.5, hues[k]); }).join("") + hit(x.x(i), 0, x.band, a.bottom, `${mon(d.m, 1)}\n` + src.map((s, k) => `${s} ${pct(d.v[k])} (${int(d.h[k])} h)`).reverse().join("\n")); }).join(""));
    } });
  const causes = block("Why posts opened, and who filled them", "Hours by cause. The last column shows the share nobody covered.", table(["Cause", ...src, "Total", "Left open"], byReason.map((x) => `<tr><td>${x.r}</td>${x.v.map((v) => `<td>${int(v)}</td>`).join("")}<td><b>${int(x.t)}</b></td><td>${pct(x.v[3] / x.t, 0)}</td></tr>`)
    .concat(`<tr class="sum"><td>Total</td>${src.map((_, k) => `<td>${int(M.sum(g, (v) => v[k]))}</td>`).join("")}<td>${int(total)}</td><td>${pct(unfilled / total, 0)}</td></tr>`)), "s6");
  const cells = DATA.departments.flatMap((d, k) => [0, 1].map((s) => ({ d, s, w: M.workforce({ ...f, dept: k, shift: s }) }))).filter((x) => x.w.required_hours && (f.dept == null || DATA.departments[f.dept] === x.d) && (f.shift == null || f.shift === x.s));
  const dayNight = chart({ title: "Day and night coverage by department", note: "Worked hours as a share of required hours.", span: "s6", key: [["Day", C.faint], ["Night", C.slate]], head: ["Department", "Shift", "Coverage", "Overtime share", "Absence"], rows: cells.map((x) => [x.d, ["Day", "Night"][x.s], pct(x.w.coverage), pct(x.w.overtime_share), pct(x.w.absence_rate)]),
    draw(W) {
      const left = 150, groups = [...new Set(cells.map((x) => x.d))], H = groups.length * 58 + 34, lo = 0.7, X = (v) => left + ((Math.max(lo, v) - lo) / (1 - lo)) * (W - left - 46);
      return svg(W, H, this.title, [0.7, 0.8, 0.9, 1].map((v) => line(X(v), 0, X(v), H - 26, "gridl") + label(X(v), H - 10, pct(v, 0), "middle")).join("") + line(X(T.coverage), 0, X(T.coverage), H - 26, "ref") +
        groups.map((d, j) => label(0, j * 58 + 30, d, "start", "n") + cells.filter((x) => x.d === d).map((x) => { const y = j * 58 + (x.s ? 38 : 16); return `<line x1="${left}" x2="${X(x.w.coverage)}" y1="${y}" y2="${y}" stroke="${x.s ? "#3a424d" : "#a9afb8"}" stroke-width="2"/><circle cx="${X(x.w.coverage)}" cy="${y}" r="5.5" fill="${x.s ? "#3a424d" : "#a9afb8"}"/>` + label(X(x.w.coverage) + 11, y + 4, pct(x.w.coverage), "start", "v") + hit(0, y - 11, W, 22, `${x.d}, ${x.s ? "night" : "day"}\nCoverage ${pct(x.w.coverage)} (target ${pct(T.coverage, 0)})\nOvertime share ${pct(x.w.overtime_share)}\nAbsence ${pct(x.w.absence_rate)}`); }).join("")).join(""));
    } });
  const spread = chart({ title: "Who carries the overtime", note: `${people} people worked overtime, ranked and split into five equal groups. An even split would give each group 20%.`, span: "s6", head: ["Group", "People", "Hours", "Hours each", "Share"], rows: fifths.map((x, i) => [["Most overtime", "Second", "Third", "Fourth", "Least overtime"][i], x.people, int(x.hours), x.people ? int(x.hours / x.people) : "0", pct(x.share)]),
    draw(W) {
      const H = 208, a = frame(W, H, { lo: 0, hi: Math.max(0.4, ...fifths.map((x) => x.share)), fmt: (v) => pct(v, 0), top: 18 }), names = ["Most", "Second", "Third", "Fourth", "Least"], x = xaxis(a, names, H, 40), bw = Math.min(46, x.band * 0.6);
      return svg(W, H, this.title, a.grid + x.labels + fifths.map((d, i) => column(x.x(i) + (x.band - bw) / 2, a.y(d.share), bw, a.base - a.y(d.share), i ? C.faint : C.overtime) + label(x.x(i) + x.band / 2, a.y(d.share) - 6, pct(d.share, 0), "middle", "v") + hit(x.x(i), 0, x.band, a.bottom, `${d.people} people\n${int(d.hours)} overtime hours\n${d.people ? int(d.hours / d.people) : 0} hours each`)).join("") + line(a.left, a.y(0.2), W - a.right, a.y(0.2), "ref"));
    } });
  const spots = DATA.sites.flatMap((_, s) => [0, 1].flatMap((sh) => DATA.departments.map((d, k) => ({ s, sh, d, k, w: M.workforce({ months: f.months, site: s, shift: sh, dept: k }) })))).filter((x) => x.w.required_hours && (f.site == null || x.s === f.site) && (f.shift == null || x.sh === f.shift) && (f.dept == null || x.k === f.dept)).sort((a, b) => b.w.unfilled_hours - a.w.unfilled_hours).slice(0, 8);
  const top = M.sum(spots.slice(0, 5), (x) => x.w.unfilled_hours) / (unfilled || 1);
  const where = block("Where one more person helps most", `Teams ranked by hours nobody covered. The first five account for ${pct(top, 0)} of open hours in this view.`, table(["Team", "Shift", "Unfilled hours", "Share of open hours", "Coverage", "Vacancy", "Absence", "Overtime"],
    spots.map((x) => [`<b>${siteName(x.s)}</b>, ${x.d.toLowerCase()}`, ["Day", "Night"][x.sh], int(x.w.unfilled_hours), pct(x.w.unfilled_hours / (unfilled || 1), 0), pct(x.w.coverage), pct(x.w.vacancy_rate), pct(x.w.absence_rate), pct(x.w.overtime_share)])));
  const lead = byReason[0];
  Object.assign(part, { cover, causes, spread, where, fifths });
  const [cause, verb, share] = { Sick: ["Sick leave", "opens", "accounts"], Personal: ["Personal leave", "opens", "accounts"], Injury: ["Injuries", "open", "account"], "Vacant position": ["Vacant positions", "open", "account"], "Surge post": ["Surge posts", "open", "account"] }[lead?.r] || [lead?.r, "opens", "accounts"];
  return lede(lead ? `${cause} ${verb} the most gaps, and ${pct(unfilled / total, 0)} of all gap hours stay empty.` : "No gaps in this selection.",
    `${scope === "The network" ? "Across the network" : "At " + scope}, ${int(total)} hours needed cover. ${lead ? `${cause} ${share} for ${pct(lead.t / total, 0)} of them.` : ""} ${p.label}.`) + figures([
    ["Worked hours", int(w.worked_hours), `of ${int(w.required_hours)} required`], ["Coverage", pct(w.coverage), pw ? pts(w.coverage - pw.coverage) + " on last year" : "No earlier year to compare"], ["Overtime share", pct(w.overtime_share), `Target ${pct(T.overtime_share, 0)}`],
    ["Unplanned absence", pct(w.absence_rate), `Target ${pct(T.absence_rate, 0)}`], ["Vacancy", pct(w.vacancy_rate), `Target ${pct(T.vacancy_rate, 0)}`]]) + `<div class="grid">${cover}${causes}${dayNight}${spread}${where}</div>`;
}

function finance() {
  const { p, f, prior, scope } = context(), $f = M.finance(f), pf = prior && M.finance(prior), s = M.service(f), ps = prior && M.service(prior), o = M.outlook(f.site), ot = DATA.accounts.findIndex((a) => a[1] === "Overtime");
  const isYtd = p.id === "ytd", rows = isYtd ? o.rows : p.months.map((m) => { const x = M.finance({ ...f, months: [m] }); return { m, actual: x.actual, budget: x.budget, forecast: null }; });
  const otv = $f.accounts.actual[ot] / $f.accounts.budget[ot] - 1, rv = $f.accounts.actual[0] / $f.accounts.budget[0] - 1;
  const monthly = chart({ title: isYtd ? "Monthly cost against budget, with outlook to March" : "Monthly cost against budget", note: isYtd ? "Forecast = last year's month times year-to-date growth, by account group. Back-test error was within 1.4% each month." : "Actual ledger cost and approved budget.", span: "s7",
    key: [["Actual", C.slate], ...(isYtd ? [["Forecast", C.slate, "h"]] : []), ["Budget", C.unfilled, "l"]], head: ["Month", "Actual", "Forecast", "Budget", "Difference"], rows: rows.map((r) => [mon(r.m, 1), r.actual == null ? "" : dollars(r.actual), r.forecast == null ? "" : dollars(r.forecast), dollars(r.budget), signed((r.actual ?? r.forecast) - r.budget, dollars)]),
    draw(W) {
      const H = 280, a = frame(W, H, { lo: 0, hi: Math.max(...rows.map((r) => Math.max(r.actual ?? r.forecast, r.budget))), fmt: money, left: 52 }), x = xaxis(a, rows.map((r) => mon(r.m)), H), bw = Math.min(30, x.band * 0.58);
      return svg(W, H, this.title, HATCH + a.grid + x.labels + rows.map((r, i) => { const v = r.actual ?? r.forecast, px = x.x(i) + (x.band - bw) / 2, y = a.y(r.budget); return column(px, a.y(v), bw, a.base - a.y(v), r.actual == null ? "url(#hatch)" : C.slate, r.actual == null ? 'stroke="#3a424d"' : "") + `<line x1="${px - 5}" x2="${px + bw + 5}" y1="${y}" y2="${y}" stroke="#b42318" stroke-width="2.5"/>` + hit(x.x(i), 0, x.band, a.bottom, `${mon(r.m, 1)}\n${r.actual == null ? "Forecast" : "Actual"} ${dollars(v)}\nBudget ${dollars(r.budget)}\nDifference ${signed(v - r.budget, dollars)}`); }).join(""));
    } });
  const dr = prior && M.overtimeDrivers({ ...f, shift: null, dept: null }, p.prior);
  const drivers = dr ? chart({ title: "What changed overtime pay", note: `From ${money(dr.prior)} to ${money(dr.current)} on the same months last year. Steps are applied in this order.`, span: "s5", head: ["Driver", "Effect"], rows: [["More or fewer gaps", signed(dr.gaps, dollars)], ["More or less reliance on overtime", signed(dr.reliance, dollars)], ["Higher cost per hour", signed(dr.rate, dollars)], ["Total", signed(dr.current - dr.prior, dollars)]],
    draw(W) {
      const it = [["Gap hours", dr.gaps], ["Reliance on overtime", dr.reliance], ["Cost per hour", dr.rate], ["Total change", dr.current - dr.prior, 1]], left = 142, m = Math.max(...it.map((x) => Math.abs(x[1]))), hasNeg = it.some((x) => x[1] < 0), zero = hasNeg ? left + (W - left) / 2 : left, scale = (W - zero - 62) / m, H = 190;
      return svg(W, H, this.title, line(zero, 4, zero, H - 8, "axis") + it.map(([n, v, tot], i) => { const y = 12 + i * 44, w = Math.abs(v) * scale; return label(0, y + 16, n, "start", "n") + rect(v < 0 ? zero - w : zero, y, w, 22, tot ? C.slate : v > 0 ? C.unfilled : "var(--good)") + label(v < 0 ? zero - w - 6 : zero + w + 6, y + 16, signed(v, money), v < 0 ? "end" : "start", "v") + hit(0, y - 8, W, 40, `${n}\n${signed(v, dollars)}`); }).join(""));
    } }) : block("What changed overtime pay", "", "<p>Fiscal 2025 is the first year in the data, so there is no earlier year to compare.</p>", "s5");
  const A = DATA.accounts.map((a, i) => ({ n: a[1], g: a[2], a: $f.accounts.actual[i], b: $f.accounts.budget[i], p: pf && pf.accounts.actual[i] })), mx = Math.max(...A.map((x) => Math.abs(x.a - x.b)));
  const bar = (v) => { const w = (Math.abs(v) / mx) * 62; return `<svg width="130" height="16" aria-hidden="true"><line x1="65" x2="65" y1="0" y2="16" stroke="#1d2126"/><rect x="${v < 0 ? 65 - w : 65}" y="3" width="${w}" height="10" fill="${v > 0 ? "#b42318" : "#2f7a43"}"/></svg>`; };
  const line2 = (x, cls = "") => `<tr class="${cls}"><td>${x.n}</td><td>${dollars(x.a)}</td><td>${dollars(x.b)}</td><td>${signed(x.a - x.b, dollars)}</td><td>${cls ? "" : bar(x.a - x.b)}</td><td>${signed(x.a / x.b - 1, pct)}</td><td>${x.p ? dollars(x.p) : ""}</td><td>${x.p ? signed(x.a / x.p - 1, pct) : ""}</td></tr>`;
  const tot = (g) => A.filter((x) => !g || x.g === g).reduce((t, x) => ({ ...t, a: t.a + x.a, b: t.b + x.b, p: t.p + (x.p || 0) }), { n: g || "Total operating cost", a: 0, b: 0, p: 0 });
  const accounts = block("Account detail", "Red bars run over budget and green bars run under.", table(["Account", "Actual", "Budget", "Difference", "Over or under", "%", "Last year", "Change"], [...A.filter((x) => x.g === "Labour").map((x) => line2(x)), line2(tot("Labour"), "sum"), ...A.filter((x) => x.g !== "Labour").map((x) => line2(x)), line2(tot("Non-labour"), "sum"), line2(tot(), "sum")]));
  const unit = DATA.sites.map((_, i) => { const g = { ...f, site: i }, x = M.finance(g), v = M.service(g); return { i, a: x.actual / v.nights, b: x.budget / v.planned, beds: DATA.sites[i][3] }; }).sort((a, b) => b.a - a.a);
  const perNight = chart({ title: "Cost per bed night by site", note: "Small sites cost more per night because one post covers fewer beds. The red tick marks the budgeted rate.", key: [["Actual", C.slate], ["Budgeted rate", C.unfilled, "l"]], head: ["Site", "Beds", "Actual", "Budget", "Difference"], rows: unit.map((x) => [siteName(x.i), x.beds, rate(x.a), rate(x.b), signed(x.a - x.b, (z) => neg("$" + Math.abs(z).toFixed(2), z))]),
    draw(W) {
      const left = 92, H = unit.length * 34 + 6, m = Math.max(...unit.map((x) => Math.max(x.a, x.b))), X = (v) => left + (v / m) * (W - left - 12);
      return svg(W, H, this.title, line(left, 0, left, H, "axis") + unit.map((x, j) => { const y = j * 34 + 7, dim = f.site != null && f.site !== x.i; return label(0, y + 14, siteName(x.i), "start", "n") + rect(left, y, X(x.a) - left, 19, dim ? "#a9afb8" : C.slate) + `<line x1="${X(x.b)}" x2="${X(x.b)}" y1="${y - 4}" y2="${y + 23}" stroke="#b42318" stroke-width="2.5"/>` + label(X(x.a) - 10, y + 14, rate(x.a), "end", "w") + hit(0, y - 7, W, 34, `${siteName(x.i)}, ${x.beds} beds\nActual ${rate(x.a)}\nBudget ${rate(x.b)}`); }).join(""));
    } });
  Object.assign(part, { monthly, drivers, o, dr, otv, rv });
  return lede(`Overtime ran ${pct(Math.abs(otv), 0)} ${otv > 0 ? "over" : "under"} budget while regular wages ran ${pct(Math.abs(rv), 0)} ${rv > 0 ? "over" : "under"}.`,
    `${scope} spent ${dollars($f.actual)} against a budget of ${dollars($f.budget)}. ${isYtd ? `The outlook for the full year is ${money(o.total)}, ${pct(Math.abs(o.total / o.budget - 1))} ${o.total > o.budget ? "over" : "under"} budget if staffing stays as it is.` : ""} ${p.label}.`) + figures([
    ["Operating cost", money($f.actual), pf ? `${signed($f.actual / pf.actual - 1, pct)} on last year` : "No earlier year to compare"], ["Against budget", signed($f.variance, money), signed($f.variance_pct, pct)], ["Labour share of cost", pct($f.labour / $f.actual), pf ? pts($f.labour / $f.actual - pf.labour / pf.actual) + " on last year" : ""],
    ["Cost per bed night", rate($f.actual / s.nights), ps ? `${rate(pf.actual / ps.nights)} last year` : ""], isYtd ? ["Full-year outlook", money(o.total), `Budget ${money(o.budget)}`] : ["Overtime pay", money($f.accounts.actual[ot]), signed(otv, pct) + " against budget"]]) + `<div class="grid">${monthly}${drivers}${accounts}${perNight}</div>`;
}

function operations() {
  const { p, f, prior, scope } = context(), s = M.service(f), ps = prior && M.service(prior), n = M.incidents(f), pn = prior && M.incidents(prior), months = trailing(p.months.at(-1), 24);
  const occ = months.map((m) => { const x = M.service({ ...f, months: [m] }); return { m, v: x.occupancy, u: x.unmet }; }), peak = n.hours.reduce((b, h, i) => (h[0] > n.hours[b][0] ? i : b), 0), hh = (h) => String(h).padStart(2, "0") + ":00";
  const eve = M.sum(n.hours.slice(18, 23), (h) => h[0]) / n.n, hand = [7, 19].reduce((t, h) => [t[0] + n.hours[h][0], t[1] + n.hours[h][1]], [0, 0]);
  const occupancy = chart({ title: "Bed occupancy", note: "Shaded band is the 85 to 95% planning range. Above it, few beds are left for late requests.", span: "s6", head: ["Month", "Occupancy", "Unmet requests"], rows: occ.map((x) => [mon(x.m, 1), pct(x.v), int(x.u)]),
    draw(W) {
      const H = 250, a = frame(W, H, { lo: 0.75, hi: 1, fmt: (v) => pct(v, 0), n: 5, right: 48 }), x = xaxis(a, occ.map((d) => mon(d.m)), H), cx = (i) => x.x(i) + x.band / 2, y = (v) => a.y(Math.max(0.75, v));
      return svg(W, H, this.title, rect(a.left, a.y(T.occupancy_high), a.plot, a.y(T.occupancy_low) - a.y(T.occupancy_high), "#f5f1e6") + a.grid + x.labels + `<polyline points="${occ.map((d, i) => cx(i) + "," + y(d.v)).join(" ")}" fill="none" stroke="#3a424d" stroke-width="2" stroke-linejoin="round"/><circle cx="${cx(occ.length - 1)}" cy="${y(occ.at(-1).v)}" r="4.5" fill="#3a424d" stroke="#fff" stroke-width="2"/>` + label(cx(occ.length - 1) + 9, y(occ.at(-1).v) + 4, pct(occ.at(-1).v), "start", "v") + occ.map((d, i) => hit(x.x(i), 0, x.band, a.bottom, `${mon(d.m, 1)}\nOccupancy ${pct(d.v)}\nUnmet requests ${int(d.u)}`)).join(""));
    } });
  const hourly = chart({ title: "Incidents by hour of day", note: "Amber marks the 07:00 and 19:00 shift handovers.", span: "s6", key: [["Incidents", C.slate], ["Handover hour", C.overtime]], head: ["Hour", "Incidents", "Response in target"], rows: n.hours.map((h, i) => [hh(i), h[0], pct(M.div(h[1], h[0]), 0)]),
    draw(W) {
      const H = 250, order = Array.from({ length: 24 }, (_, i) => (i + 7) % 24), a = frame(W, H, { lo: 0, hi: Math.max(4, ...n.hours.map((h) => h[0])), fmt: int, left: 34 }), x = xaxis(a, order.map((h) => String(h).padStart(2, "0")), H, 26), bw = Math.min(22, x.band * 0.68);
      return svg(W, H, this.title, a.grid + x.labels + order.map((h, i) => column(x.x(i) + (x.band - bw) / 2, a.y(n.hours[h][0]), bw, a.base - a.y(n.hours[h][0]), h === 7 || h === 19 ? C.overtime : C.slate) + hit(x.x(i), 0, x.band, a.bottom, `${hh(h)} to ${hh((h + 1) % 24)}\n${n.hours[h][0]} incidents\n${pct(M.div(n.hours[h][1], n.hours[h][0]), 0)} within target`)).join(""));
    } });
  const names = ["97% or more", "90 to 97%", "80 to 90%", "Below 80%"];
  const bands = chart({ title: "Response slows when shifts run short", note: "Incidents grouped by staffing coverage on the shift when they happened. The simulator includes this link, so the chart shows how to test for it.", span: "s6", head: ["Shift coverage", "Incidents", "Response in target"], rows: n.bands.map((b, i) => [names[i], b[0], pct(M.div(b[1], b[0]))]),
    draw(W) {
      const H = 228, v = n.bands.map((b) => M.div(b[1], b[0]) || 0), a = frame(W, H, { lo: 0, hi: 1, fmt: (z) => pct(z, 0), top: 18 }), x = xaxis(a, names, H, 60), bw = Math.min(58, x.band * 0.56);
      return svg(W, H, this.title, a.grid + x.labels + v.map((z, i) => column(x.x(i) + (x.band - bw) / 2, a.y(z), bw, a.base - a.y(z), z < T.response_within_target ? C.unfilled : C.slate) + label(x.x(i) + x.band / 2, a.y(z) - 6, n.bands[i][0] ? pct(z, 0) : "None", "middle", "v") + hit(x.x(i), 0, x.band, a.bottom, `Coverage ${names[i]}\n${pct(z)} within target\n${n.bands[i][0]} incidents`)).join("") + line(a.left, a.y(0.8), W - a.right, a.y(0.8), "ref"));
    } });
  const sites = DATA.sites.map((_, i) => ({ i, n: M.incidents({ ...f, site: i }), s: M.service({ ...f, site: i }) })).sort((a, b) => b.n.n / b.s.nights - a.n.n / a.s.nights);
  const bySite = block("Performance by location", "Shift filters apply to incidents. Occupancy and unmet bed requests cover the whole day.", table(["Site", "Occupancy", "Unmet", "Incidents", "Per 1,000 nights", "In target"], sites.map(({ i, n: x, s: v }) => `<tr class="pick ${state.site === i ? "on" : ""}" data-site="${i}"><td><button type="button">${siteName(i)}</button></td><td>${pct(v.occupancy)}</td><td>${int(v.unmet)}</td><td>${int(x.n)}</td><td>${((1000 * x.n) / v.nights).toFixed(1)}</td><td class="${x.response < T.response_within_target ? "bad" : ""}">${pct(x.response)}</td></tr>`)), "s6");
  const kinds = block("Incident type and severity", "Counts, with the share answered within the severity target. Targets: high 5 minutes, medium 10, low 30.", table(["Type", "High", "In target", "Medium", "In target", "Low", "In target", "Total"], DATA.categories.map((c, i) => [c, ...n.cube[i].flatMap((x) => [int(x[0]), pct(M.div(x[1], x[0]), 0)]), `<b>${int(M.sum(n.cube[i], (x) => x[0]))}</b>`])));
  const few = n.n < 50;
  return lede(few ? `Only ${int(n.n)} incidents in this view, too few to read a pattern.` : `${pct(eve, 0)} of incidents arrive between 18:00 and 23:00, around the night handover.`, `${scope} recorded ${int(n.n)} incidents${few ? "" : `, with the busiest hour starting at ${hh(peak)}`}. ${!few && hand[0] ? `During the two handover hours, ${pct(hand[1] / hand[0], 0)} met the response target, against ${pct(n.response, 0)} overall.` : ""} ${p.label}.`) + figures([
    ["Bed nights", int(s.nights), ps ? signed(s.nights / ps.nights - 1, pct) + " on last year" : "No earlier year to compare"], ["Occupancy", pct(s.occupancy), ps ? pts(s.occupancy - ps.occupancy) + " on last year" : ""], ["Unmet bed requests", int(s.unmet), ps ? `${int(ps.unmet)} last year` : ""],
    ["Incidents per 1,000 bed nights", ((1000 * n.n) / s.nights).toFixed(1), pn ? `${((1000 * pn.n) / ps.nights).toFixed(1)} last year` : ""], ["Response within target", pct(n.response), `Target ${pct(T.response_within_target, 0)}`]]) + `<div class="grid">${occupancy}${hourly}${bands}${bySite}${kinds}</div>`;
}

const LEVERS = [["relief", "Relief workers added", 0, 30, 1, int], ["vacancy", "Vacant hours reduced by", 0, 0.8, 0.05, (v) => pct(v, 0)], ["absence", "Unplanned absence reduced by", 0, 0.4, 0.05, (v) => pct(v, 0)], ["float_ftes", "Full-time float staff added", 0, 20, 1, int],
  ["float_use", "Float hours usefully deployed", 0.4, 1, 0.05, (v) => pct(v, 0)], ["demand", "Demand growth", 0, 0.15, 0.01, (v) => pct(v, 0)], ["wage", "Wage increase", 0, 0.06, 0.005, (v) => pct(v)], ["budget", "Budget change", -0.05, 0.05, 0.005, (v) => signed(v, pct)]];
function scenarios() {
  const saved = DATA.scenario.saved;
  state.levers ??= { ...DATA.scenario.defaults, ...saved.find((x) => x.id === "balanced").levers };
  const site = state.site, scope = site == null ? "the network" : siteName(site), base = M.scenario({}, site);
  const best = saved.map((x) => ({ n: x.name, r: M.scenario(x.levers, site) })).sort((a, b) => b.r.coverage - a.r.coverage)[0], met = best.r.coverage >= T.coverage;
  return lede(`${met ? "" : `No saved plan reaches ${pct(T.coverage, 0)} coverage. `}The ${best.n.toLowerCase()} comes ${met ? "out highest" : "closest"} at ${pct(best.r.coverage)}, for ${money(best.r.change)} a year.`, `Test staffing, demand, wage and budget changes for ${scope}. The baseline is the 12 months from December 2025 to November 2026. Results are simulated estimates, not realized savings, and leave out any spending needed to hire faster or improve attendance.`) +
    `<div class="lab"><div class="levers"><div class="presets" role="group" aria-label="Saved scenarios">${saved.map((x) => `<button type="button" data-preset="${x.id}">${x.name}</button>`).join("")}<button type="button" data-preset="">Reset</button></div>
    ${LEVERS.map(([k, n, lo, hi, st]) => `<div class="lever"><label for="l-${k}">${n}<output id="o-${k}"></output></label><input type="range" id="l-${k}" data-lever="${k}" min="${lo}" max="${hi}" step="${st}"></div>`).join("")}</div><div id="result"></div></div>
    <div class="grid">${compare(site, base)}${tested()}</div>`;
}
function scenarioResult() {
  const site = state.site, b = M.scenario({}, site), r = M.scenario(state.levers, site);
  LEVERS.forEach(([k, , , , , f]) => { $("#l-" + k).value = state.levers[k]; $("#o-" + k).textContent = f(state.levers[k]); });
  document.querySelectorAll("[data-preset]").forEach((e) => { const s = DATA.scenario.saved.find((x) => x.id === e.dataset.preset), want = { ...DATA.scenario.defaults, ...(s ? s.levers : {}) }; e.setAttribute("aria-pressed", Object.keys(want).every((k) => Math.abs(want[k] - state.levers[k]) < 1e-9)); });
  const row = (n, x, y, f, d, bad) => `<tr><td>${n}</td><td>${f(x)}</td><td><b>${f(y)}</b></td><td class="${Math.abs(y - x) < 1e-9 ? "" : tone(y - x, bad)}">${d(y - x)}</td></tr>`, sd = (v) => signed(v, dollars), si = (v) => signed(v, int);
  const note = r.coverage >= T.coverage ? `Coverage reaches the ${pct(T.coverage, 0)} target.` : `Coverage stays ${((T.coverage - r.coverage) * 100).toFixed(1)} points below the ${pct(T.coverage, 0)} target.`;
  const cap = state.levers.demand > 0 && r.nights < b.nights * (1 + state.levers.demand) - 1 ? " Demand growth is capped by available beds." : "";
  $("#result").innerHTML = figures([["Change in annual cost", signed(r.change, money), `${signed(r.change / b.base, (v) => pct(v, 2))} of ${money(b.base)}`], ["Staffing coverage", pct(r.coverage), `${pts(r.coverage - b.coverage)} on baseline`], ["Overtime hours", int(r.overtime), `${signed(r.overtime / b.overtime - 1, pct)} on baseline`], ["Against budget", signed(r.variance, money), `Baseline ${signed(b.variance, money)}`]]) +
    `<p style="margin:16px 0 8px">${note}${cap} Full-time float staff beat overtime on cost only when at least ${pct(r.breakEven, 0)} of their hours fill real gaps.</p>` +
    `<div class="scroll">${table(["12-month result", "Baseline", "Scenario", "Change"], [row("Operating cost", b.cost, r.cost, dollars, sd, 1), `<tr><td>&nbsp;&nbsp;Staffing</td><td></td><td></td><td>${sd(r.staffing)}</td></tr>`, `<tr><td>&nbsp;&nbsp;Food and supplies</td><td></td><td></td><td>${sd(r.volume)}</td></tr>`, `<tr><td>&nbsp;&nbsp;Wage increase</td><td></td><td></td><td>${sd(r.wages)}</td></tr>`,
      row("Budget", b.budget, r.budget, dollars, sd, 0), row("Overtime hours", b.overtime, r.overtime, int, si, 1), row("Agency hours", b.agency, r.agency, int, si, 1), row("Unfilled hours", b.unfilled, r.unfilled, int, si, 1), row("Relief hours", b.relief, r.relief, int, si, 0), row("Bed nights", b.nights, r.nights, int, si, 0), row("Cost per bed night", b.costPerNight, r.costPerNight, rate, (v) => signed(v, (z) => neg("$" + Math.abs(z).toFixed(2), z)), 1)])}</div>`;
}
function compare(site, base) {
  const pts0 = [{ name: "Baseline", r: base }, ...DATA.scenario.saved.map((x) => ({ name: x.name, note: x.note, r: M.scenario(x.levers, site) }))];
  return chart({ title: "Cost and coverage of each saved scenario", note: site == null ? "Up is better coverage. Left is lower cost." : "Saved scenarios were sized for the whole network, so staff counts are large for one site.", span: "s6", head: ["Scenario", "What changes", "Annual cost", "Coverage", "Overtime hours"], rows: pts0.map((x) => [x.name, `<span style="white-space:normal">${x.note || "Current operation"}</span>`, signed(x.r.change, dollars), pct(x.r.coverage), int(x.r.overtime)]),
    draw(W) {
      const H = 330, xs = pts0.map((x) => x.r.change), ys = pts0.map((x) => x.r.coverage), a = frame(W, H, { lo: Math.min(...ys) - 0.004, hi: Math.max(T.coverage, ...ys), fmt: (v) => pct(v), bottom: 42, right: 16 }), tx = ticks(Math.min(0, ...xs), Math.max(1000, ...xs), W < 620 ? 3 : 5), X = (v) => a.left + 14 + ((v - tx[0]) / (tx.at(-1) - tx[0])) * (a.plot - 28), place = placer(pts0.map((x) => [X(x.r.change), a.y(x.r.coverage)]));
      return svg(W, H, this.title, a.grid + tx.map((v) => label(X(v), H - 24, signed(v, money), "middle")).join("") + label(a.left + a.plot / 2, H - 5, "Change in annual cost", "middle") + line(X(0), a.y(a.b), X(0), a.bottom, "axis") + line(a.left, a.y(T.coverage), W - a.right, a.y(T.coverage), "ref") + label(W - a.right, a.y(T.coverage) - 6, "Target 97%", "end") +
        pts0.map((x) => { const cx = X(x.r.change), cy = a.y(x.r.coverage), len = x.name.length * 6.6, end = cx + 14 + len > W, ly = place(end ? cx - 12 - len : cx + 12, cy + 4, len), hot = x.name === "Balanced plan"; return `<circle cx="${cx}" cy="${cy}" r="7" fill="${hot ? "#c98500" : x.name === "Baseline" ? "#fff" : "#3a424d"}" stroke="${x.name === "Baseline" ? "#3a424d" : "#fff"}" stroke-width="2"/>` + label(cx + (end ? -12 : 12), ly, x.name, end ? "end" : "start", hot ? "v" : "n") + `<circle class="hit" cx="${cx}" cy="${cy}" r="15" data-tip="${esc(`${x.name}\nCost ${signed(x.r.change, dollars)}\nCoverage ${pct(x.r.coverage)}\nOvertime ${int(x.r.overtime)} hours`)}"/>`; }).join(""));
    } });
}
function tested() {
  const v = DATA.scenario.validation, ok = v.filter((x) => x.within_interval === true || x.within_interval === "True").length;
  const plan = v.find((x) => x.case.startsWith("Balanced"));
  return block("Does the scenario model hold up?", `Each case was also run through the full shift simulator ${v[0].seeds} times. ${ok} of ${v.length} cost estimates fall inside the simulated 95% range.`, table(["Case", "Cost, model", "Cost, simulator", "95% range", "Overtime h, model", "Simulator"], v.map((x) => [`<span style="white-space:normal">${x.case}</span>`, signed(x.model_cost, money), signed(x.simulated_cost, money), "±" + money(x.simulated_cost_ci), int(x.model_overtime_hours), int(x.simulated_overtime_hours)]), "wrap") +
    `<p style="margin-top:10px;color:var(--muted);font-size:13px">Annual staffing cost and overtime hours. For the balanced plan the model overstates the overtime cut by ${pct(plan.model_overtime_hours / plan.simulated_overtime_hours - 1, 0)}. Cost ranges are wide compared with the effects, so treat small differences between options as uncertain.</p>`, "s6");
}

function method() {
  const defs = [["Staffing coverage", "Worked hours ÷ required hours", "One post is one person needed for one 12-hour shift.", "97% or more"], ["Overtime share", "Overtime hours ÷ worked hours", "Overtime is a shift picked up outside the employee's own rotation, paid at 1.5 times.", "5% or less"], ["Unplanned absence", "Sick, personal and injury hours ÷ scheduled hours", "Vacation is excluded because it is planned.", "5% or less"],
    ["Vacancy rate", "Hours on unassigned positions ÷ scheduled hours", "", "4% or less"], ["Unworked value", "Unworked hours × standard loaded rate", "Pay step 1 plus 18% benefits, by department and year. An avoided bill, not a saving.", ""], ["Budget difference", "Actual − budget", "Positive means over budget. Within 1% counts as on target.", "0"],
    ["Cost per bed night", "Operating cost ÷ occupied bed nights", "Includes labour and non-labour cost.", "Budget rate"], ["Occupancy", "Bed nights ÷ beds available", "Winter overflow adds 10% to available beds, November to March.", "85 to 95%"], ["Response within target", "Incidents answered in time ÷ incidents", "High 5 minutes, medium 10, low 30.", "80% or more"], ["Outlook", "Last year's month × year-to-date growth", "Calculated separately for labour and non-labour.", ""]];
  const ytd = M.PERIODS[0], all = { months: Array.from({ length: M.LAST + 1 }, (_, i) => i) }, w = M.workforce(all), $f = M.finance(all), s = M.service(all), n = M.incidents(all);
  return lede("Every figure traces back to one set of shift, ledger and service records.", "The browser adds up monthly facts exported from the SQL database, so any filter combination uses the same records as the Excel workbook and the PDF report.") +
    `<div class="grid">${block("Measures", "", table(["Measure", "Formula", "Notes", "Target"], defs.map((d) => `<tr>${d.map((c) => `<td class="t">${c}</td>`).join("")}</tr>`), "defs"))}
    ${block("Records behind this report", "April 2024 to November 2026. Automated tests compare these totals with SQL, Python and Excel.", table(["Fact", "Total"], [["Required hours", int(w.required_hours)], ["Worked hours", int(w.worked_hours)], ["Operating cost", dollars($f.actual)], ["Bed nights", int(s.nights)], ["Incidents", int(n.n)]]), "s5")}
    <section class="block s7"><h2>What the data can and cannot show</h2><ol class="actions"><li><div><strong>The data are simulated</strong><p>A Python model runs rotations, vacancies, sick leave, relief and overtime rules for 77 daily posts. Its assumptions are published and none come from an employer.</p></div></li><li><div><strong>Some patterns were assumed</strong><p>Evening incident peaks, slower response on short shifts and longer hiring times at Northgate and Foothills are inputs. Budget gaps, overtime, unfilled hours and their cost are results.</p></div></li><li><div><strong>Small sites move quickly</strong><p>Cedar has seven posts a day. One open position changes its coverage by several points.</p></div></li></ol></section></div>`;
}

/** Printable management report. src/report.py saves this view as a PDF. */
function report() {
  overview(); workforce(); finance();
  const saved = DATA.scenario.saved, run = (id) => M.scenario(saved.find((x) => x.id === id).levers), test = DATA.scenario.validation.find((x) => x.case.startsWith("Balanced")), { base, plan, o, dr } = part;
  const verdict = { relief: "Good coverage gain, but leaves vacancies and absence unsolved", recruit: "Steadier teams at a higher cost", attendance: "Lowers cost, with a small coverage gain", balanced: "Highest coverage and the lowest overtime of the five", float: "Highest cost, because staff are paid even when no gap needs them" };
  const options = table(["Option", "Annual cost", "Coverage", "Overtime hours", "Assessment"], ["relief", "recruit", "attendance", "balanced", "float"].map((id) => { const x = run(id); return `<tr class="${id === "balanced" ? "on" : ""}"><td>${saved.find((y) => y.id === id).name}</td><td>${signed(x.change, money)}</td><td>${pct(x.coverage)}</td><td>${int(x.overtime)}</td><td class="t">${verdict[id]}</td></tr>`; }));
  const page = (body) => `<section class="sheet">${body}</section>`, p = (t) => `<p class="say">${t}</p>`;
  return page(`<p class="kicker">Management report for the executive director, director of operations and finance manager. Prepared from data to 30 November 2026.</p><h1>${part.head}</h1><p class="stand">${part.sub}</p>${part.figures}
      <h2 class="ask">Decision requested</h2>${p(`Approve the balanced staffing plan: 12 more relief workers, vacant hours down 40% and unplanned absence down 10%, starting at ${siteName(part.two[0].i)} and ${siteName(part.two[1].i)}. The model estimates ${signed(plan.change, money)} a year (${pct(plan.change / base.base, 2)} of cost) before any hiring or attendance programme spending. Coverage would rise from ${pct(base.coverage)} to ${pct(plan.coverage)}, still below the ${pct(T.coverage, 0)} target.`)}${part.bridge}`)
    + page(`${part.board}${p(`Cost is on budget, but coverage, overtime and absence all missed their targets. ${siteName(part.two[0].i)} and ${siteName(part.two[1].i)} hold ${pct(part.gapShare, 0)} of unworked hours with ${pct(part.reqShare, 0)} of required hours.`)}${part.strip}${part.sites.replace(" Select a site to filter the report.", "")}`)
    + page(`<h1>Overtime fills gaps that steadier staffing would prevent</h1>${p(`Overtime pay rose ${money(dr.current - dr.prior)} on last year. ${money(dr.gaps)} came from more gap hours, ${money(dr.reliance)} from using overtime for a larger share of them and ${money(dr.rate)} from a higher cost per hour. One fifth of overtime workers carried ${pct(part.fifths[0].share, 0)} of the hours, which can raise fatigue and turnover.`)}<div class="two">${part.drivers}${part.spread}</div>${part.cover}${part.causes}`)
    + page(`<h1>The year should close ${pct(Math.abs(o.total / o.budget - 1))} ${o.total > o.budget ? "over" : "under"} budget if staffing stays as it is</h1>${p(`The outlook is ${dollars(o.total)} against a budget of ${dollars(o.budget)}. Filling more posts would use some or all of that room.`)}${part.monthly}<section class="block"><h2>Options compared</h2><p>Simulated change on the 12 months to November 2026: cost ${money(base.base)}, coverage ${pct(base.coverage)}, overtime ${int(base.overtime)} hours.</p><div class="plot options">${options}</div></section>${p(`<strong>How sure is this?</strong> In ${test.seeds} simulator runs of a similar plan, cost changed by ${signed(test.simulated_cost, money)} (±${money(test.simulated_cost_ci)}), close to the model. The model overstated the overtime cut by ${pct(test.model_overtime_hours / test.simulated_overtime_hours - 1, 0)}. Plan for a small cost increase, and expect less overtime relief than the table shows.`)}`)
    + page(`<h1>Recommended actions and how to judge them</h1>${table(["Action", "Owner", "By", "Success measure"], [["Hire four relief workers for " + siteName(part.two[0].i) + " and " + siteName(part.two[1].i) + ", then eight for the other sites", "Director of operations", "February 2027", "Unfilled hours down by a third in three months"], ["Post vacancies within five days and track days to fill", "HR lead", "January 2027", "Vacant hours down 40%"], ["Review absence patterns with site managers. Use team totals, not individual health details", "Site managers", "January 2027", "Unplanned absence below 7%"], ["Cap overtime at two extra shifts per person per rotation", "Site managers", "January 2027", "Top fifth carries less than 35% of overtime"], ["Test a 30-minute handover overlap at one site for 60 days", "Director of operations", "March 2027", `Handover response above ${pct(T.response_within_target, 0)} (now ${pct(part.hand[1] / part.hand[0], 0)})`], ["Report unworked hours beside every budget result", "Finance manager", "Next monthly report", "Both figures on page one"]], "plan")}
      <h2 class="ask">What this report does not settle</h2><ul><li>Hiring, training and attendance programme costs are not in the model. Finance should add quotes before approval.</li><li>The response data show slower response on short shifts. In this synthetic data set that link was built in, so it demonstrates the test and is not evidence about real shelters.</li><li>Success measures are proposed starting points for discussion.</li></ul>
      <h2 class="ask">Method</h2>${p("Shift, ledger, budget, service and incident records are loaded into a relational database with enforced keys. Unworked hours are valued at the first pay step plus 18% benefits for each department and year. The outlook multiplies each remaining month last year by year-to-date growth, separately for labour and non-labour cost. Automated tests reconcile these figures across SQL, Python, Excel and the web dashboard.")}
      <h2 class="ask">Synthetic data notice</h2>${p("Larkfield Community Shelters is fictional. All records come from a documented simulation, and all savings and costs are simulated. The report contains no information from any employer, employee or client. Prepared by Abansam Mammarappalli as an independent portfolio project.")}`);
}

/* ---------- routing and events ---------- */
const VIEWS = { overview, workforce, finance, operations, scenarios, method, report };
function paint() { for (const j of jobs) { const e = document.getElementById(j.id); if (e) e.innerHTML = j.draw(Math.max(280, Math.round(e.clientWidth))); } }
function filters() {
  const uses = PAGES.find((x) => x[0] === state.page)[2], opt = (v, n, cur) => `<option value="${v}" ${String(cur ?? "") === String(v) ? "selected" : ""}>${n}</option>`;
  const make = { period: () => `<label>Period <select name="period">${M.PERIODS.map((p) => opt(p.id, p.name, state.period)).join("")}</select></label>`, site: () => `<label>Site <select name="site">${opt("", "All sites", state.site)}${DATA.sites.map((s, i) => opt(i, s[1], state.site)).join("")}</select></label>`,
    shift: () => `<label>Shift <select name="shift">${opt("", "Day and night", state.shift)}${opt(0, "Day", state.shift)}${opt(1, "Night", state.shift)}</select></label>`, dept: () => `<label>Department <select name="dept">${opt("", "All departments", state.dept)}${DATA.departments.map((d, i) => opt(i, d, state.dept)).join("")}</select></label>` };
  $("#filters").innerHTML = uses.map((k) => make[k]()).join("") + (uses.length ? `<button type="button" id="reset">Clear filters</button>` : "") + `<span class="scope">Actuals to 30 November 2026</span>`;
}
function render() {
  jobs.length = 0;
  document.body.classList.toggle("print", state.page === "report");
  $("#nav").innerHTML = PAGES.filter((x) => x[0] !== "report").map(([id, n]) => `<a href="${href(id)}" ${id === state.page ? 'aria-current="page"' : ""}>${n}</a>`).join("");
  $("#main").innerHTML = VIEWS[state.page]();
  if (state.page === "scenarios") scenarioResult();
  document.title = PAGES.find((x) => x[0] === state.page)[1] + " | Operational Performance and Workforce Intelligence";
  paint();
}
const KEYS = ["period", "site", "shift", "dept"];
function href(page) { const q = new URLSearchParams(); if (state.period !== "ytd") q.set("period", state.period); for (const k of KEYS.slice(1)) if (state[k] != null) q.set(k, state[k]); const s = q.toString(); return `#${page}${s ? "?" + s : ""}`; }
function read() {
  const [page, q] = location.hash.slice(1).split("?"), s = new URLSearchParams(q), whole = (k, n) => { const v = s.get(k); return v !== null && /^\d$/.test(v) && +v < n ? +v : null; };
  state.page = VIEWS[page] ? page : "overview";
  state.period = M.PERIODS.some((p) => p.id === s.get("period")) ? s.get("period") : "ytd";
  state.site = whole("site", DATA.sites.length); state.shift = whole("shift", 2); state.dept = whole("dept", DATA.departments.length);
}
let shown;
function route() { read(); filters(); render(); if (shown && shown !== state.page) { scrollTo(0, 0); $("#main").focus({ preventScroll: true }); } shown = state.page; }
function set(k, v) { state[k] = v; const id = document.activeElement?.name; history.replaceState(null, "", href(state.page)); filters(); render(); if (id) $(`[name=${id}]`)?.focus(); }

addEventListener("hashchange", route);
$("#filters").addEventListener("submit", (e) => e.preventDefault());
$("#filters").addEventListener("change", (e) => set(e.target.name, e.target.name === "period" ? e.target.value : e.target.value === "" ? null : +e.target.value));
$("#filters").addEventListener("click", (e) => { if (e.target.id === "reset") { Object.assign(state, { site: null, shift: null, dept: null }); set("period", "ytd"); } });
$("#main").addEventListener("click", (e) => {
  const row = e.target.closest("[data-site]"), pre = e.target.closest("[data-preset]");
  if (row) { set("site", state.site === +row.dataset.site ? null : +row.dataset.site); scrollTo(0, 0); }
  if (pre) { const s = DATA.scenario.saved.find((x) => x.id === pre.dataset.preset); state.levers = { ...DATA.scenario.defaults, ...(s ? s.levers : {}) }; scenarioResult(); }
});
$("#main").addEventListener("input", (e) => { if (e.target.dataset.lever) { state.levers[e.target.dataset.lever] = +e.target.value; scenarioResult(); } });
const tip = $("#tip");
addEventListener("pointermove", (e) => {
  const t = e.target.closest?.("[data-tip]");
  tip.hidden = !t;
  if (!t) return;
  tip.textContent = t.dataset.tip;
  tip.style.left = Math.max(8, Math.min(innerWidth - tip.offsetWidth - 8, e.clientX + 14)) + "px";
  tip.style.top = (e.clientY + tip.offsetHeight + 22 > innerHeight ? e.clientY - tip.offsetHeight - 12 : e.clientY + 16) + "px";
});
let width = innerWidth;
addEventListener("resize", () => { if (innerWidth !== width) { width = innerWidth; paint(); } });
document.fonts?.ready.then(paint);
route();
