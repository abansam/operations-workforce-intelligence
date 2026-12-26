// Generated from src/powerbi.py.

// Parameter: DataRoot
"https://raw.githubusercontent.com/abansam/operations-workforce-intelligence/main/data/"

// Function: LoadCsv
(file as text, columns as list) as table =>
let
    // DataRoot stays the static base address so scheduled refresh can validate the source.
    Raw = Csv.Document(Web.Contents(DataRoot, [RelativePath = file & ".csv"]), [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),
    Headers = Table.PromoteHeaders(Raw, [PromoteAllScalars = true]),
    Selected = Table.SelectColumns(Headers, List.Transform(columns, each _{0})),
    Blanks = Table.ReplaceValue(Selected, "", null, Replacer.ReplaceValue, Table.ColumnNames(Selected)),
    Typed = Table.TransformColumnTypes(Blanks, List.Transform(columns, each {_{0}, _{2}}), "en-CA"),
    Renamed = Table.RenameColumns(Typed, List.Transform(columns, each {_{0}, _{1}}))
in
    Renamed

// Query: Date
let
    Source = LoadCsv("dim_date", {
        {"date_key", "Date", type date},
        {"month_start", "Month", type date},
        {"month_label", "Month Label", type text},
        {"calendar_year", "Calendar Year", Int64.Type},
        {"month_no", "Month Number", Int64.Type},
        {"fiscal_year", "Fiscal Year", Int64.Type},
        {"fiscal_label", "Fiscal Label", type text},
        {"fiscal_month", "Fiscal Month", Int64.Type},
        {"fiscal_quarter", "Fiscal Quarter", type text},
        {"weekday_no", "Weekday Number", Int64.Type},
        {"weekday_name", "Weekday", type text},
        {"is_actual", "Is Actual", Int64.Type}
    })
in
    Source

// Query: Site
let
    Source = LoadCsv("dim_site", {
        {"site_id", "Site ID", type text},
        {"site_name", "Site", type text},
        {"region", "Region", type text},
        {"base_beds", "Base Beds", Int64.Type},
        {"posts_per_day", "Posts per Day", Int64.Type}
    })
in
    Source

// Query: Department
let
    Source = LoadCsv("dim_department", {
        {"department_id", "Department ID", type text},
        {"department_name", "Department", type text},
        {"position_title", "Position", type text},
        {"staff_group", "Staff Group", type text}
    })
in
    Source

// Query: Shift
let
    Source = LoadCsv("dim_shift", {
        {"shift_code", "Shift Code", type text},
        {"shift_name", "Shift", type text},
        {"start_time", "Start", type text},
        {"end_time", "End", type text}
    })
in
    Source

// Query: Account
let
    Source = LoadCsv("dim_account", {
        {"account_id", "Account ID", Int64.Type},
        {"account_name", "Account", type text},
        {"account_group", "Account Group", type text}
    })
in
    Source

// Query: Gap Reason
let
    Source = LoadCsv("dim_gap_reason", {
        {"gap_reason", "Gap Reason ID", type text},
        {"reason_name", "Reason", type text},
        {"reason_group", "Reason Group", type text},
        {"sort_order", "Sort Order", Int64.Type}
    })
in
    Source

// Query: Coverage Source
let
    Source = LoadCsv("dim_coverage_source", {
        {"coverage_source", "Coverage Source ID", type text},
        {"source_name", "Covered By", type text},
        {"sort_order", "Sort Order", Int64.Type}
    })
in
    Source

// Query: Employee
let
    Source = LoadCsv("dim_employee", {
        {"employee_id", "Employee ID", type text},
        {"site_id", "Home Site ID", type text},
        {"department_id", "Home Department ID", type text},
        {"employment_type", "Employment Type", type text},
        {"hire_date", "Hire Date", type date},
        {"end_date", "End Date", type date}
    })
in
    Source

// Query: Pay Rate
let
    Source = LoadCsv("dim_pay_rate", {
        {"department_id", "Department ID", type text},
        {"fiscal_year", "Fiscal Year", Int64.Type},
        {"pay_step", "Pay Step", Int64.Type},
        {"hourly_rate", "Hourly Rate", type number},
        {"loaded_rate", "Loaded Rate", type number}
    })
in
    Source

// Query: KPI Target
let
    Source = LoadCsv("dim_kpi_target", {
        {"kpi_id", "KPI", type text},
        {"target_value", "Target", type number}
    })
in
    Source

// Query: Shift Posts
let
    Source = LoadCsv("fact_shift", {
        {"shift_id", "Shift ID", Int64.Type},
        {"shift_date", "Shift Date", type date},
        {"site_id", "Site ID", type text},
        {"shift_code", "Shift Code", type text},
        {"department_id", "Department ID", type text},
        {"scheduled_employee_id", "Scheduled Employee ID", type text},
        {"gap_reason", "Gap Reason ID", type text},
        {"coverage_source", "Coverage Source ID", type text},
        {"worked_employee_id", "Worked Employee ID", type text},
        {"required_hours", "Required", type number},
        {"scheduled_hours", "Scheduled", type number},
        {"worked_hours", "Worked", type number},
        {"regular_cost", "Regular Cost", type number},
        {"leave_cost", "Leave Cost", type number},
        {"relief_cost", "Relief Cost", type number},
        {"overtime_cost", "Overtime Pay", type number},
        {"agency_cost", "Agency Cost", type number},
        {"premium_cost", "Premium Cost", type number},
        {"benefits_cost", "Benefits Cost", type number}
    })
in
    Source

// Query: Daily Service
let
    Source = LoadCsv("fact_daily_service", {
        {"service_date", "Service Date", type date},
        {"site_id", "Site ID", type text},
        {"beds_available", "Beds", Int64.Type},
        {"bed_nights", "Nights", Int64.Type},
        {"unmet_requests", "Unmet", Int64.Type}
    })
in
    Source

// Query: Incidents
let
    Source = LoadCsv("fact_incident", {
        {"incident_id", "Incident ID", Int64.Type},
        {"shift_date", "Shift Date", type date},
        {"site_id", "Site ID", type text},
        {"shift_code", "Shift Code", type text},
        {"reported_at", "Reported At", type datetime},
        {"reported_hour", "Reported Hour", Int64.Type},
        {"category", "Category", type text},
        {"severity", "Severity", type text},
        {"response_minutes", "Minutes", type number},
        {"within_target", "Within Target", Int64.Type}
    })
in
    Source

// Query: Ledger
let
    Source = LoadCsv("fact_ledger", {
        {"month_start", "Month Start", type date},
        {"site_id", "Site ID", type text},
        {"account_id", "Account ID", Int64.Type},
        {"amount", "Amount", type number}
    })
in
    Source

// Query: Budget
let
    Source = LoadCsv("fact_budget", {
        {"month_start", "Month Start", type date},
        {"site_id", "Site ID", type text},
        {"account_id", "Account ID", Int64.Type},
        {"amount", "Amount", type number}
    })
in
    Source

// Query: Service Plan
let
    Source = LoadCsv("fact_service_plan", {
        {"month_start", "Month Start", type date},
        {"site_id", "Site ID", type text},
        {"planned_bed_nights", "Planned Nights", Int64.Type}
    })
in
    Source
