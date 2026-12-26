-- Management questions answered in SQL. Each "-- name:" block runs independently.
-- Reporting period: FY2027 year to date (April to November 2026) unless stated.

-- name: executive_kpis
-- Where do we stand against target and against the same months last year?
WITH ops AS (
  SELECT fiscal_year, SUM(worked_hours) / SUM(required_hours) AS coverage, SUM(overtime_hours) / SUM(worked_hours) AS overtime_share,
    SUM(absence_hours) / SUM(scheduled_hours) AS absence_rate, SUM(vacancy_hours) / SUM(scheduled_hours) AS vacancy_rate,
    SUM(worked_hours) AS worked_hours
  FROM v_workforce_month WHERE fiscal_month <= 8 GROUP BY 1),
fin AS (SELECT fiscal_year, SUM(actual) AS actual, SUM(budget) AS budget FROM v_finance_month WHERE fiscal_month <= 8 GROUP BY 1),
svc AS (
  SELECT d.fiscal_year, SUM(bed_nights) AS bed_nights, 1.0 * SUM(bed_nights) / SUM(beds_available) AS occupancy
  FROM fact_daily_service s JOIN dim_date d ON d.date_key = s.service_date WHERE d.fiscal_month <= 8 GROUP BY 1),
inc AS (
  SELECT d.fiscal_year, COUNT(*) AS incidents, AVG(1.0 * within_target) AS response_within_target
  FROM fact_incident i JOIN dim_date d ON d.date_key = i.shift_date WHERE d.fiscal_month <= 8 GROUP BY 1),
k AS (
  SELECT fiscal_year, actual, budget, actual / budget - 1 AS budget_variance, coverage, overtime_share, absence_rate, vacancy_rate,
    occupancy, actual / bed_nights AS cost_per_bed_night, 1000.0 * incidents / bed_nights AS incidents_per_1000, response_within_target,
    worked_hours / bed_nights AS hours_per_bed_night
  FROM ops JOIN fin USING (fiscal_year) JOIN svc USING (fiscal_year) JOIN inc USING (fiscal_year)),
long AS (
  SELECT fiscal_year, 'operating_cost' AS kpi_id, actual AS value FROM k UNION ALL SELECT fiscal_year, 'budget_variance', budget_variance FROM k
  UNION ALL SELECT fiscal_year, 'coverage', coverage FROM k UNION ALL SELECT fiscal_year, 'overtime_share', overtime_share FROM k
  UNION ALL SELECT fiscal_year, 'absence_rate', absence_rate FROM k UNION ALL SELECT fiscal_year, 'vacancy_rate', vacancy_rate FROM k
  UNION ALL SELECT fiscal_year, 'occupancy', occupancy FROM k UNION ALL SELECT fiscal_year, 'cost_per_bed_night', cost_per_bed_night FROM k
  UNION ALL SELECT fiscal_year, 'incidents_per_1000', incidents_per_1000 FROM k
  UNION ALL SELECT fiscal_year, 'response_within_target', response_within_target FROM k
  UNION ALL SELECT fiscal_year, 'hours_per_bed_night', hours_per_bed_night FROM k)
SELECT c.kpi_id, ROUND(c.value, 5) AS current_value, ROUND(p.value, 5) AS prior_year_value, ROUND(c.value - p.value, 5) AS change, t.target_value
FROM long c JOIN long p ON p.kpi_id = c.kpi_id AND p.fiscal_year = 2026 LEFT JOIN dim_kpi_target t ON t.kpi_id = c.kpi_id
WHERE c.fiscal_year = 2027;

-- name: hidden_shortfall
-- We are under budget. How much of that is work that never happened?
WITH rate AS (
  SELECT f.site_id, f.department_id, SUM(regular_cost) / SUM(worked_hours) * 1.18 AS loaded_rate
  FROM fact_shift f JOIN dim_date d ON d.date_key = f.shift_date WHERE d.fiscal_year = 2027 AND coverage_source = 'REGULAR' GROUP BY 1, 2),
gap AS (
  SELECT site_id, department_id, SUM(required_hours) AS required_hours, SUM(required_hours - worked_hours) AS hours_not_worked
  FROM v_workforce_month WHERE fiscal_year = 2027 GROUP BY 1, 2),
valued AS (
  SELECT site_id, SUM(required_hours) AS required_hours, SUM(hours_not_worked) AS hours_not_worked, SUM(hours_not_worked * loaded_rate) AS value_not_worked
  FROM gap JOIN rate USING (site_id, department_id) GROUP BY 1),
fin AS (SELECT site_id, SUM(actual) - SUM(budget) AS variance FROM v_finance_month WHERE fiscal_year = 2027 AND is_actual = 1 GROUP BY 1)
SELECT COALESCE(s.site_name, 'Network') AS site, ROUND(SUM(variance)) AS budget_variance, ROUND(SUM(hours_not_worked)) AS hours_not_worked,
  ROUND(SUM(hours_not_worked) / SUM(required_hours), 4) AS share_not_worked, ROUND(SUM(value_not_worked)) AS value_at_regular_rate,
  ROUND(SUM(variance) + SUM(value_not_worked)) AS variance_if_fully_staffed
FROM (SELECT site_id, * FROM valued JOIN fin USING (site_id) UNION ALL SELECT 'ALL', * FROM valued JOIN fin USING (site_id)) x
LEFT JOIN dim_site s ON s.site_id = x.site_id GROUP BY x.site_id ORDER BY x.site_id = 'ALL', budget_variance DESC;

-- name: budget_variance
-- Which accounts move the result, and in which direction?
WITH v AS (
  SELECT account_group, account_name, SUM(actual) AS actual, SUM(budget) AS budget FROM v_finance_month
  WHERE fiscal_year = 2027 AND is_actual = 1 GROUP BY 1, 2)
SELECT account_group, account_name, ROUND(actual) AS actual, ROUND(budget) AS budget, ROUND(actual - budget) AS variance,
  ROUND(actual / budget - 1, 4) AS variance_pct, CASE WHEN ABS(actual / budget - 1) < 0.01 THEN 'On plan' WHEN actual > budget THEN 'Over' ELSE 'Under' END AS status,
  RANK() OVER (ORDER BY ABS(actual - budget) DESC) AS impact_rank, ROUND(SUM(actual - budget) OVER (), 0) AS net_variance
FROM v ORDER BY impact_rank;

-- name: monthly_trend
-- Is performance improving once seasonality is considered?
WITH m AS (
  SELECT month_start, SUM(required_hours) AS req, SUM(worked_hours) AS wrk, SUM(overtime_hours) AS ot, SUM(overtime_cost) AS ot_cost
  FROM v_workforce_month GROUP BY 1),
f AS (SELECT month_start, SUM(actual) AS actual, SUM(budget) AS budget FROM v_finance_month WHERE is_actual = 1 GROUP BY 1)
SELECT month_start, ROUND(wrk / req, 4) AS coverage,
  ROUND(SUM(wrk) OVER w3 / SUM(req) OVER w3, 4) AS coverage_3m, ROUND(ot / wrk, 4) AS overtime_share, ROUND(ot_cost) AS overtime_cost,
  ROUND(ot_cost / LAG(ot_cost) OVER o - 1, 4) AS overtime_mom, ROUND(ot_cost / LAG(ot_cost, 12) OVER o - 1, 4) AS overtime_yoy,
  ROUND(actual) AS actual, ROUND(budget) AS budget, ROUND(actual / budget - 1, 4) AS variance_pct, ROUND(actual / LAG(actual) OVER o - 1, 4) AS cost_mom
FROM m JOIN f USING (month_start)
WINDOW o AS (ORDER BY month_start), w3 AS (ORDER BY month_start ROWS BETWEEN 2 PRECEDING AND CURRENT ROW) ORDER BY 1;

-- name: site_scorecard
-- Which sites need attention first? Ranks combine coverage, overtime and response.
WITH ops AS (
  SELECT site_id, SUM(worked_hours) / SUM(required_hours) AS coverage, SUM(overtime_hours) / SUM(worked_hours) AS overtime_share,
    SUM(vacancy_hours) / SUM(scheduled_hours) AS vacancy_rate, SUM(absence_hours) / SUM(scheduled_hours) AS absence_rate
  FROM v_workforce_month WHERE fiscal_year = 2027 GROUP BY 1),
svc AS (
  SELECT site_id, SUM(bed_nights) AS nights, 1.0 * SUM(bed_nights) / SUM(beds_available) AS occupancy
  FROM fact_daily_service JOIN dim_date ON date_key = service_date WHERE fiscal_year = 2027 GROUP BY 1),
inc AS (
  SELECT site_id, COUNT(*) AS n, AVG(1.0 * within_target) AS response FROM fact_incident JOIN dim_date ON date_key = shift_date
  WHERE fiscal_year = 2027 GROUP BY 1),
fin AS (SELECT site_id, SUM(actual) AS actual, SUM(budget) AS budget FROM v_finance_month WHERE fiscal_year = 2027 AND is_actual = 1 GROUP BY 1)
SELECT site_name, ROUND(coverage, 4) AS coverage, ROUND(overtime_share, 4) AS overtime_share, ROUND(vacancy_rate, 4) AS vacancy_rate,
  ROUND(absence_rate, 4) AS absence_rate, ROUND(occupancy, 4) AS occupancy, ROUND(actual / nights, 2) AS cost_per_bed_night,
  ROUND(1000.0 * n / nights, 2) AS incidents_per_1000, ROUND(response, 4) AS response_within_target, ROUND(actual / budget - 1, 4) AS budget_variance,
  RANK() OVER (ORDER BY coverage) + RANK() OVER (ORDER BY overtime_share DESC) + RANK() OVER (ORDER BY response) AS attention_score
FROM ops JOIN svc USING (site_id) JOIN inc USING (site_id) JOIN fin USING (site_id) JOIN dim_site USING (site_id) ORDER BY attention_score, coverage;

-- name: gap_root_cause
-- Why do posts open up, and who fills them?
WITH g AS (
  SELECT s.site_name, r.reason_group, SUM(required_hours) AS gap_hours,
    SUM(CASE WHEN coverage_source = 'OVERTIME' THEN required_hours ELSE 0 END) AS overtime_hours,
    SUM(CASE WHEN coverage_source = 'UNFILLED' THEN required_hours ELSE 0 END) AS unfilled_hours
  FROM fact_shift f JOIN dim_date d ON d.date_key = f.shift_date JOIN dim_gap_reason r USING (gap_reason) JOIN dim_site s USING (site_id)
  WHERE d.fiscal_year = 2027 AND gap_reason <> 'NONE' GROUP BY 1, 2)
SELECT site_name, reason_group, gap_hours, ROUND(gap_hours / SUM(gap_hours) OVER s, 4) AS share_of_site_gaps,
  ROUND(SUM(gap_hours) OVER (s ORDER BY gap_hours DESC ROWS UNBOUNDED PRECEDING) / SUM(gap_hours) OVER s, 4) AS cumulative_share,
  ROUND(overtime_hours / gap_hours, 4) AS filled_by_overtime, ROUND(unfilled_hours / gap_hours, 4) AS left_unfilled,
  ROW_NUMBER() OVER (s ORDER BY gap_hours DESC) AS cause_rank
FROM g WINDOW s AS (PARTITION BY site_name) ORDER BY site_name, cause_rank;

-- name: overtime_drivers
-- What changed overtime cost year over year: more gaps, more reliance on overtime, or a higher rate?
-- Sequential decomposition: cost = gap hours x overtime share of gaps x cost per overtime hour.
WITH y AS (
  SELECT fiscal_year, SUM(relief_hours + overtime_hours + agency_hours + unfilled_hours) AS gap, SUM(overtime_hours) AS ot, SUM(overtime_cost) AS cost
  FROM v_workforce_month WHERE fiscal_month <= 8 AND fiscal_year IN (2026, 2027) GROUP BY 1),
p AS (
  SELECT a.gap AS g0, b.gap AS g1, a.ot / a.gap AS s0, b.ot / b.gap AS s1, a.cost / a.ot AS r0, b.cost / b.ot AS r1, a.cost AS c0, b.cost AS c1
  FROM y a JOIN y b ON a.fiscal_year = 2026 AND b.fiscal_year = 2027)
SELECT ROUND(c0) AS prior_cost, ROUND((g1 - g0) * s0 * r0) AS more_gaps, ROUND(g1 * (s1 - s0) * r0) AS more_reliance,
  ROUND(g1 * s1 * (r1 - r0)) AS higher_rate, ROUND(c1) AS current_cost, ROUND(c1 - c0) AS total_change FROM p;

-- name: overtime_concentration
-- Is overtime shared or carried by a few people?
WITH e AS (
  SELECT f.worked_employee_id, SUM(worked_hours) AS hours FROM fact_shift f JOIN dim_date d ON d.date_key = f.shift_date
  WHERE coverage_source = 'OVERTIME' AND d.fiscal_year = 2027 GROUP BY 1),
q AS (SELECT hours, NTILE(5) OVER (ORDER BY hours DESC) AS fifth FROM e)
SELECT fifth, COUNT(*) AS employees, SUM(hours) AS overtime_hours, ROUND(SUM(hours) / SUM(SUM(hours)) OVER (), 4) AS share, ROUND(AVG(hours), 1) AS hours_per_person
FROM q GROUP BY fifth ORDER BY fifth;

-- name: hourly_incident_profile
-- When do incidents peak, and does response hold up at shift change?
SELECT reported_hour, COUNT(*) AS incidents, ROUND(1.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 4) AS share, ROUND(AVG(1.0 * within_target), 4) AS response_within_target,
  ROUND(AVG(COUNT(*)) OVER (ORDER BY reported_hour ROWS BETWEEN 1 PRECEDING AND 1 FOLLOWING), 1) AS smoothed,
  CASE WHEN reported_hour IN (7, 19) THEN 'Handover' WHEN reported_hour BETWEEN 8 AND 18 THEN 'Day' ELSE 'Night' END AS part_of_day
FROM fact_incident JOIN dim_date ON date_key = shift_date WHERE fiscal_year = 2027 GROUP BY 1 ORDER BY 1;

-- name: response_by_coverage
-- Do thinly staffed shifts respond more slowly?
WITH c AS (
  SELECT shift_date, site_id, shift_code, SUM(worked_hours) / SUM(required_hours) AS coverage FROM fact_shift GROUP BY 1, 2, 3),
b AS (
  SELECT CASE WHEN coverage >= 0.97 THEN '1. 97% or more' WHEN coverage >= 0.90 THEN '2. 90% to 97%' WHEN coverage >= 0.80 THEN '3. 80% to 90%' ELSE '4. Below 80%' END AS band, i.*
  FROM fact_incident i JOIN c USING (shift_date, site_id, shift_code))
SELECT band, COUNT(*) AS incidents, ROUND(AVG(1.0 * within_target), 4) AS response_within_target,
  ROUND(AVG(CASE WHEN severity = 'High' THEN response_minutes END), 2) AS high_severity_minutes FROM b GROUP BY band ORDER BY band;

-- name: longest_short_staffed_runs
-- Gaps-and-islands: longest run of consecutive nights below 90% coverage at each site since April 2024.
WITH n AS (
  SELECT site_id, shift_date, SUM(worked_hours) / SUM(required_hours) AS coverage FROM fact_shift WHERE shift_code = 'N' GROUP BY 1, 2),
i AS (
  SELECT *, julianday(shift_date) - ROW_NUMBER() OVER (PARTITION BY site_id ORDER BY shift_date) AS island FROM n WHERE coverage < 0.90),
r AS (SELECT site_id, MIN(shift_date) AS first_night, MAX(shift_date) AS last_night, COUNT(*) AS nights, AVG(coverage) AS coverage FROM i GROUP BY site_id, island),
k AS (SELECT *, ROW_NUMBER() OVER (PARTITION BY site_id ORDER BY nights DESC, first_night DESC) AS rn FROM r)
SELECT site_name, first_night, last_night, nights, ROUND(coverage, 4) AS average_coverage FROM k JOIN dim_site USING (site_id) WHERE rn = 1 ORDER BY nights DESC;

-- name: full_year_forecast
-- Seasonal run-rate: last year's month x (this year to date / last year to date), per account group.
-- The 2026 rows repeat the method from November 2025 to measure its error against known results.
WITH m AS (SELECT fiscal_year, fiscal_month, month_start, account_group, SUM(actual) AS actual, SUM(budget) AS budget FROM v_finance_month GROUP BY 1, 2, 3, 4),
g AS (
  SELECT c.fiscal_year, c.account_group, SUM(c.actual) / SUM(p.actual) AS growth FROM m c
  JOIN m p ON p.fiscal_year = c.fiscal_year - 1 AND p.fiscal_month = c.fiscal_month AND p.account_group = c.account_group
  WHERE c.fiscal_month <= 8 GROUP BY 1, 2)
SELECT m.fiscal_year, m.month_start, ROUND(SUM(m.actual)) AS actual, ROUND(SUM(m.budget)) AS budget, ROUND(SUM(p.actual * g.growth)) AS forecast,
  ROUND(SUM(p.actual * g.growth) / SUM(m.actual) - 1, 4) AS forecast_error
FROM m JOIN m p ON p.fiscal_year = m.fiscal_year - 1 AND p.fiscal_month = m.fiscal_month AND p.account_group = m.account_group
JOIN g ON g.fiscal_year = m.fiscal_year AND g.account_group = m.account_group WHERE m.fiscal_month > 8 GROUP BY 1, 2 ORDER BY 2;
