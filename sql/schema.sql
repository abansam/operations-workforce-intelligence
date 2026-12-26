-- Star schema for 24/7 operations reporting (SQLite). Four conformed dimensions join every fact.
PRAGMA foreign_keys = ON;

CREATE TABLE dim_date (
  date_key TEXT PRIMARY KEY, month_start TEXT NOT NULL, month_label TEXT NOT NULL, calendar_year INTEGER NOT NULL,
  month_no INTEGER NOT NULL CHECK (month_no BETWEEN 1 AND 12), fiscal_year INTEGER NOT NULL, fiscal_label TEXT NOT NULL,
  fiscal_month INTEGER NOT NULL CHECK (fiscal_month BETWEEN 1 AND 12), fiscal_quarter TEXT NOT NULL,
  weekday_no INTEGER NOT NULL, weekday_name TEXT NOT NULL, is_actual INTEGER NOT NULL CHECK (is_actual IN (0, 1)));
CREATE TABLE dim_site (
  site_id TEXT PRIMARY KEY, site_name TEXT NOT NULL UNIQUE, region TEXT NOT NULL,
  base_beds INTEGER NOT NULL CHECK (base_beds > 0), posts_per_day INTEGER NOT NULL);
CREATE TABLE dim_department (department_id TEXT PRIMARY KEY, department_name TEXT NOT NULL, position_title TEXT NOT NULL,
  staff_group TEXT NOT NULL CHECK (staff_group IN ('Frontline', 'Supervisors')));
CREATE TABLE dim_shift (
  shift_code TEXT PRIMARY KEY, shift_name TEXT NOT NULL, start_time TEXT NOT NULL, end_time TEXT NOT NULL,
  paid_hours REAL NOT NULL, premium_per_hour REAL NOT NULL);
CREATE TABLE dim_account (account_id INTEGER PRIMARY KEY, account_name TEXT NOT NULL, account_group TEXT NOT NULL CHECK (account_group IN ('Labour', 'Non-labour')));
CREATE TABLE dim_gap_reason (gap_reason TEXT PRIMARY KEY, reason_name TEXT NOT NULL, reason_group TEXT NOT NULL, sort_order INTEGER NOT NULL);
CREATE TABLE dim_coverage_source (coverage_source TEXT PRIMARY KEY, source_name TEXT NOT NULL, sort_order INTEGER NOT NULL);
CREATE TABLE dim_kpi_target (kpi_id TEXT PRIMARY KEY, target_value REAL NOT NULL);
CREATE TABLE dim_pay_rate (
  department_id TEXT NOT NULL REFERENCES dim_department, fiscal_year INTEGER NOT NULL, pay_step INTEGER NOT NULL,
  hourly_rate REAL NOT NULL CHECK (hourly_rate > 0),
  loaded_rate REAL NOT NULL CHECK (loaded_rate > hourly_rate), PRIMARY KEY (department_id, fiscal_year, pay_step));
CREATE TABLE dim_employee (
  employee_id TEXT PRIMARY KEY, site_id TEXT NOT NULL REFERENCES dim_site, department_id TEXT NOT NULL REFERENCES dim_department,
  home_shift TEXT NOT NULL CHECK (home_shift IN ('D', 'N', 'R')), employment_type TEXT NOT NULL CHECK (employment_type IN ('Full-time', 'Relief')),
  hire_date TEXT NOT NULL, end_date TEXT, pay_step INTEGER NOT NULL, CHECK (end_date IS NULL OR end_date >= hire_date));

-- Grain: one required post on one 12-hour shift.
CREATE TABLE fact_shift (
  shift_id INTEGER PRIMARY KEY, shift_date TEXT NOT NULL REFERENCES dim_date, site_id TEXT NOT NULL REFERENCES dim_site,
  shift_code TEXT NOT NULL REFERENCES dim_shift, department_id TEXT NOT NULL REFERENCES dim_department, post_no INTEGER NOT NULL,
  is_surge INTEGER NOT NULL CHECK (is_surge IN (0, 1)), scheduled_employee_id TEXT REFERENCES dim_employee,
  gap_reason TEXT NOT NULL REFERENCES dim_gap_reason, coverage_source TEXT NOT NULL REFERENCES dim_coverage_source,
  worked_employee_id TEXT REFERENCES dim_employee, required_hours REAL NOT NULL CHECK (required_hours > 0),
  scheduled_hours REAL NOT NULL, worked_hours REAL NOT NULL, paid_leave_hours REAL NOT NULL,
  regular_cost REAL NOT NULL, leave_cost REAL NOT NULL, relief_cost REAL NOT NULL, overtime_cost REAL NOT NULL,
  agency_cost REAL NOT NULL, premium_cost REAL NOT NULL, benefits_cost REAL NOT NULL,
  UNIQUE (shift_date, site_id, shift_code, department_id, post_no),
  CHECK (worked_hours BETWEEN 0 AND required_hours),
  CHECK ((coverage_source = 'UNFILLED') = (worked_hours = 0)),
  CHECK ((gap_reason = 'NONE') = (coverage_source = 'REGULAR')));
-- Grain: one site on one service day.
CREATE TABLE fact_daily_service (
  service_date TEXT NOT NULL REFERENCES dim_date, site_id TEXT NOT NULL REFERENCES dim_site, beds_available INTEGER NOT NULL,
  beds_requested INTEGER NOT NULL, bed_nights INTEGER NOT NULL, unmet_requests INTEGER NOT NULL, PRIMARY KEY (service_date, site_id),
  CHECK (bed_nights <= beds_available), CHECK (bed_nights + unmet_requests = beds_requested));
-- Grain: one reported incident. No personal information is modelled.
CREATE TABLE fact_incident (
  incident_id INTEGER PRIMARY KEY, shift_date TEXT NOT NULL REFERENCES dim_date, site_id TEXT NOT NULL REFERENCES dim_site,
  shift_code TEXT NOT NULL REFERENCES dim_shift, reported_at TEXT NOT NULL, reported_hour INTEGER NOT NULL CHECK (reported_hour BETWEEN 0 AND 23),
  category TEXT NOT NULL, severity TEXT NOT NULL CHECK (severity IN ('High', 'Medium', 'Low')), response_minutes REAL NOT NULL CHECK (response_minutes >= 0),
  target_minutes REAL NOT NULL, within_target INTEGER NOT NULL CHECK (within_target = (response_minutes <= target_minutes)));
-- Grain: one account at one site for one month. Budgets run to the end of the fiscal year.
CREATE TABLE fact_ledger (
  month_start TEXT NOT NULL REFERENCES dim_date, site_id TEXT NOT NULL REFERENCES dim_site, account_id INTEGER NOT NULL REFERENCES dim_account,
  amount REAL NOT NULL, PRIMARY KEY (month_start, site_id, account_id));
CREATE TABLE fact_budget (
  month_start TEXT NOT NULL REFERENCES dim_date, site_id TEXT NOT NULL REFERENCES dim_site, account_id INTEGER NOT NULL REFERENCES dim_account,
  amount REAL NOT NULL, PRIMARY KEY (month_start, site_id, account_id));
CREATE TABLE fact_service_plan (
  month_start TEXT NOT NULL REFERENCES dim_date, site_id TEXT NOT NULL REFERENCES dim_site, planned_bed_nights INTEGER NOT NULL,
  PRIMARY KEY (month_start, site_id));

CREATE INDEX ix_shift_site_date ON fact_shift (site_id, shift_date);
CREATE INDEX ix_incident_site_date ON fact_incident (site_id, shift_date);

-- Additive base measures. Ratios are always calculated after summing, never averaged.
CREATE VIEW v_workforce_month AS
SELECT d.month_start, d.fiscal_year, d.fiscal_month, f.site_id, f.shift_code, f.department_id,
  SUM(required_hours) AS required_hours, SUM(scheduled_hours) AS scheduled_hours, SUM(worked_hours) AS worked_hours,
  SUM(CASE WHEN coverage_source = 'REGULAR'  THEN worked_hours ELSE 0 END) AS regular_hours,
  SUM(CASE WHEN coverage_source = 'RELIEF'   THEN worked_hours ELSE 0 END) AS relief_hours,
  SUM(CASE WHEN coverage_source = 'OVERTIME' THEN worked_hours ELSE 0 END) AS overtime_hours,
  SUM(CASE WHEN coverage_source = 'AGENCY'   THEN worked_hours ELSE 0 END) AS agency_hours,
  SUM(CASE WHEN coverage_source = 'UNFILLED' THEN required_hours ELSE 0 END) AS unfilled_hours,
  SUM(CASE WHEN g.reason_group = 'Unplanned absence' THEN required_hours ELSE 0 END) AS absence_hours,
  SUM(CASE WHEN gap_reason = 'VACATION' THEN required_hours ELSE 0 END) AS vacation_hours,
  SUM(CASE WHEN gap_reason = 'VACANCY'  THEN required_hours ELSE 0 END) AS vacancy_hours,
  SUM(CASE WHEN gap_reason = 'SURGE'    THEN required_hours ELSE 0 END) AS surge_hours,
  SUM(paid_leave_hours) AS paid_leave_hours,
  -- Hours nobody worked, priced at the standard rate (pay step 1 plus benefits) so every report shows one value.
  SUM((required_hours - worked_hours) * p.loaded_rate) AS unworked_value,
  SUM(regular_cost) AS regular_cost, SUM(leave_cost) AS leave_cost, SUM(relief_cost) AS relief_cost, SUM(overtime_cost) AS overtime_cost,
  SUM(agency_cost) AS agency_cost, SUM(premium_cost) AS premium_cost, SUM(benefits_cost) AS benefits_cost
FROM fact_shift f JOIN dim_date d ON d.date_key = f.shift_date JOIN dim_gap_reason g USING (gap_reason)
JOIN dim_pay_rate p ON p.department_id = f.department_id AND p.fiscal_year = d.fiscal_year AND p.pay_step = 1
GROUP BY 1, 2, 3, 4, 5, 6;

CREATE VIEW v_finance_month AS
SELECT b.month_start, d.fiscal_year, d.fiscal_month, d.is_actual, b.site_id, b.account_id, a.account_name, a.account_group,
  l.amount AS actual, b.amount AS budget
FROM fact_budget b JOIN dim_date d ON d.date_key = b.month_start JOIN dim_account a USING (account_id)
LEFT JOIN fact_ledger l USING (month_start, site_id, account_id);
