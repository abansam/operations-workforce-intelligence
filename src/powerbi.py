"""Write the Power BI project (PBIP): a TMDL semantic model and a PBIR report.

Power BI Desktop does not run on macOS, so the project is generated as source files and checked
with Microsoft's TMDL parser and PBIR validator. See powerbi/README.md for what that does and does not prove.
"""
import hashlib
import json
import shutil
import sqlite3
import uuid

import pandas as pd

import scenario
from database import DB, ROOT

OUT = ROOT / "powerbi"
MODEL, REPORT = OUT / "Operations.SemanticModel/definition", OUT / "Operations.Report"
DATA_ROOT = "https://raw.githubusercontent.com/abansam/operations-workforce-intelligence/main/data/"
KM = "Key Measures"
INK, MUTED, LINE, BLUE, AMBER, VIOLET, RED, GREEN = "#1D2126", "#5F6771", "#D5D9DE", "#2F7FC1", "#C98500", "#8A63D2", "#B42318", "#2F7A43"
uid = lambda text: str(uuid.uuid5(uuid.NAMESPACE_URL, "larkfield/" + text))
q = lambda name: f"'{name}'" if not name.replace("_", "").isalnum() else name

# ---------------------------------------------------------------- semantic model
# table: (csv, [(csv column, model column, type, flags)]); flags: k key, h hidden, f format
T, I, N, D, TS = "text", "int", "number", "date", "datetime"
TABLES = {
    "Date": ("dim_date", [("date_key", "Date", D, "k"), ("month_start", "Month", D, ""), ("month_label", "Month Label", T, "s:Month"), ("calendar_year", "Calendar Year", I, ""), ("month_no", "Month Number", I, "h"),
                          ("fiscal_year", "Fiscal Year", I, "h"), ("fiscal_label", "Fiscal Label", T, "s:Fiscal Year"), ("fiscal_month", "Fiscal Month", I, ""), ("fiscal_quarter", "Fiscal Quarter", T, ""),
                          ("weekday_no", "Weekday Number", I, "h"), ("weekday_name", "Weekday", T, "s:Weekday Number"), ("is_actual", "Is Actual", I, "h")]),
    "Site": ("dim_site", [("site_id", "Site ID", T, "kh"), ("site_name", "Site", T, ""), ("region", "Region", T, ""), ("base_beds", "Base Beds", I, ""), ("posts_per_day", "Posts per Day", I, "")]),
    "Department": ("dim_department", [("department_id", "Department ID", T, "kh"), ("department_name", "Department", T, ""), ("position_title", "Position", T, ""), ("staff_group", "Staff Group", T, "")]),
    "Shift": ("dim_shift", [("shift_code", "Shift Code", T, "kh"), ("shift_name", "Shift", T, ""), ("start_time", "Start", T, ""), ("end_time", "End", T, "")]),
    "Account": ("dim_account", [("account_id", "Account ID", I, "kh"), ("account_name", "Account", T, "s:Account ID"), ("account_group", "Account Group", T, "")]),
    "Gap Reason": ("dim_gap_reason", [("gap_reason", "Gap Reason ID", T, "kh"), ("reason_name", "Reason", T, "s:Sort Order"), ("reason_group", "Reason Group", T, ""), ("sort_order", "Sort Order", I, "h")]),
    "Coverage Source": ("dim_coverage_source", [("coverage_source", "Coverage Source ID", T, "kh"), ("source_name", "Covered By", T, "s:Sort Order"), ("sort_order", "Sort Order", I, "h")]),
    "Employee": ("dim_employee", [("employee_id", "Employee ID", T, "k"), ("site_id", "Home Site ID", T, "h"), ("department_id", "Home Department ID", T, "h"), ("employment_type", "Employment Type", T, ""), ("hire_date", "Hire Date", D, ""), ("end_date", "End Date", D, "")]),
    "Pay Rate": ("dim_pay_rate", [("department_id", "Department ID", T, ""), ("fiscal_year", "Fiscal Year", I, ""), ("pay_step", "Pay Step", I, ""), ("hourly_rate", "Hourly Rate", N, "f:$0.00"), ("loaded_rate", "Loaded Rate", N, "f:$0.00")]),
    "KPI Target": ("dim_kpi_target", [("kpi_id", "KPI", T, "k"), ("target_value", "Target", N, "")]),
    "Shift Posts": ("fact_shift", [("shift_id", "Shift ID", I, "kh"), ("shift_date", "Shift Date", D, "h"), ("site_id", "Site ID", T, "h"), ("shift_code", "Shift Code", T, "h"), ("department_id", "Department ID", T, "h"),
                                   ("scheduled_employee_id", "Scheduled Employee ID", T, "h"), ("gap_reason", "Gap Reason ID", T, "h"), ("coverage_source", "Coverage Source ID", T, "h"), ("worked_employee_id", "Worked Employee ID", T, "h"),
                                   ("required_hours", "Required", N, "h"), ("scheduled_hours", "Scheduled", N, "h"), ("worked_hours", "Worked", N, "h"), ("regular_cost", "Regular Cost", N, "h"), ("leave_cost", "Leave Cost", N, "h"),
                                   ("relief_cost", "Relief Cost", N, "h"), ("overtime_cost", "Overtime Pay", N, "h"), ("agency_cost", "Agency Cost", N, "h"), ("premium_cost", "Premium Cost", N, "h"), ("benefits_cost", "Benefits Cost", N, "h")]),
    "Daily Service": ("fact_daily_service", [("service_date", "Service Date", D, "h"), ("site_id", "Site ID", T, "h"), ("beds_available", "Beds", I, "h"), ("bed_nights", "Nights", I, "h"), ("unmet_requests", "Unmet", I, "h")]),
    "Incidents": ("fact_incident", [("incident_id", "Incident ID", I, "kh"), ("shift_date", "Shift Date", D, "h"), ("site_id", "Site ID", T, "h"), ("shift_code", "Shift Code", T, "h"), ("reported_at", "Reported At", TS, ""), ("reported_hour", "Reported Hour", I, ""),
                                    ("category", "Category", T, ""), ("severity", "Severity", T, ""), ("response_minutes", "Minutes", N, "h"), ("within_target", "Within Target", I, "h")]),
    "Ledger": ("fact_ledger", [("month_start", "Month Start", D, "h"), ("site_id", "Site ID", T, "h"), ("account_id", "Account ID", I, "h"), ("amount", "Amount", N, "h")]),
    "Budget": ("fact_budget", [("month_start", "Month Start", D, "h"), ("site_id", "Site ID", T, "h"), ("account_id", "Account ID", I, "h"), ("amount", "Amount", N, "h")]),
    "Service Plan": ("fact_service_plan", [("month_start", "Month Start", D, "h"), ("site_id", "Site ID", T, "h"), ("planned_bed_nights", "Planned Nights", I, "h")]),
}
RELATIONSHIPS = [("Shift Posts", "Shift Date", "Date", "Date"), ("Shift Posts", "Site ID", "Site", "Site ID"), ("Shift Posts", "Shift Code", "Shift", "Shift Code"), ("Shift Posts", "Department ID", "Department", "Department ID"),
                 ("Shift Posts", "Gap Reason ID", "Gap Reason", "Gap Reason ID"), ("Shift Posts", "Coverage Source ID", "Coverage Source", "Coverage Source ID"), ("Shift Posts", "Worked Employee ID", "Employee", "Employee ID"),
                 ("Shift Posts", "Scheduled Employee ID", "Employee", "Employee ID", False),
                 ("Daily Service", "Service Date", "Date", "Date"), ("Daily Service", "Site ID", "Site", "Site ID"), ("Incidents", "Shift Date", "Date", "Date"), ("Incidents", "Site ID", "Site", "Site ID"), ("Incidents", "Shift Code", "Shift", "Shift Code"),
                 ("Ledger", "Month Start", "Date", "Date"), ("Ledger", "Site ID", "Site", "Site ID"), ("Ledger", "Account ID", "Account", "Account ID"),
                 ("Budget", "Month Start", "Date", "Date"), ("Budget", "Site ID", "Site", "Site ID"), ("Budget", "Account ID", "Account", "Account ID"), ("Service Plan", "Month Start", "Date", "Date"), ("Service Plan", "Site ID", "Site", "Site ID")]

HOURS, MONEY, PCT, RATE = "#,0", "$#,0;-$#,0;$0", "0.0%;-0.0%;0.0%", "$#,0.00"
source_hours = lambda s: f"CALCULATE([Worked Hours], KEEPFILTERS('Coverage Source'[Coverage Source ID] = \"{s}\"))"
gap_hours = lambda column, v: f"CALCULATE([Required Hours], KEEPFILTERS('Gap Reason'[{column}] = \"{v}\"))"
target = lambda k: f"LOOKUPVALUE('KPI Target'[Target], 'KPI Target'[KPI], \"{k}\")"
# Prior year compares only dates that have actuals, so a part-finished fiscal year meets the same months last year.
prior = lambda m: f"CALCULATE(\n    [{m}],\n    SAMEPERIODLASTYEAR(CALCULATETABLE(VALUES('Date'[Date]), KEEPFILTERS('Date'[Is Actual] = 1)))\n)"

SCENARIO_VARS = """VAR LastDay = [Last Actual Date]
VAR Months12 = CALCULATETABLE(VALUES('Date'[Date]), REMOVEFILTERS('Date'), 'Date'[Date] > EDATE(LastDay, -12), 'Date'[Date] <= LastDay)
VAR ReliefAdded = [Relief Workers Added Value]
VAR VacancyCut = [Vacancy Reduction Value]
VAR AbsenceCut = [Absence Reduction Value]
RETURN
SUMX(
    VALUES('Department'[Staff Group]),
    VAR IsFrontline = 'Department'[Staff Group] = "Frontline"
    VAR HRelief = CALCULATE([Relief Hours], Months12)
    VAR HOvertime = CALCULATE([Overtime Hours], Months12)
    VAR HAgency = CALCULATE([Agency Hours], Months12)
    VAR HUnfilled = CALCULATE([Unfilled Hours], Months12)
    VAR HVacancy = CALCULATE([Vacancy Hours], Months12)
    VAR HAbsence = CALCULATE([Absence Hours], Months12)
    VAR HVacation = CALCULATE([Vacation Hours], Months12)
    VAR HScheduled = CALCULATE([Scheduled Hours], Months12)
    VAR LeaveShare = DIVIDE(HAbsence + HVacation, HScheduled - HVacancy)
    -- Avoided gaps shrink every source of cover in today's proportions
    VAR Factor = 1 + DIVIDE(-AbsenceCut * HAbsence - VacancyCut * HVacancy * (1 - LeaveShare), HRelief + HOvertime + HAgency + HUnfilled)
    VAR Pool = (HOvertime + HAgency + HUnfilled) * Factor
    -- Added relief workers cover frontline posts only and match the hours existing relief workers accept
    VAR Moved = IF(IsFrontline, MIN(ReliefAdded * DIVIDE(HRelief, [Relief Staff]), Pool), 0)
    VAR Remaining = Factor * (1 - DIVIDE(Moved, Pool))
    RETURN
"""
RATES = """        VAR RegularRate = DIVIDE(CALCULATE(SUM('Shift Posts'[Regular Cost]), Months12), CALCULATE([Regular Hours], Months12)) * 1.18
        VAR ReliefRate = DIVIDE(CALCULATE(SUM('Shift Posts'[Relief Cost]), Months12), HRelief) * 1.13
        VAR OvertimeRate = DIVIDE(CALCULATE([Overtime Cost], Months12), HOvertime) * 1.09
        RETURN
            (HRelief * Factor + Moved - HRelief) * ReliefRate
                + HOvertime * (Remaining - 1) * OvertimeRate
                + HAgency * (Remaining - 1) * 46
                + VacancyCut * HVacancy * RegularRate
)"""

# name: (folder, expression, format, description)
MEASURES = {
    "Required Hours": ("Workforce", "SUM('Shift Posts'[Required])", HOURS, "Hours needed to fill every post."),
    "Scheduled Hours": ("Workforce", "SUM('Shift Posts'[Scheduled])", HOURS, "Hours on the standing rotation. Excludes surge posts."),
    "Worked Hours": ("Workforce", "SUM('Shift Posts'[Worked])", HOURS, "Hours worked by any staff, including agency."),
    "Coverage %": ("Workforce", "DIVIDE([Worked Hours], [Required Hours])", PCT, "Worked hours divided by required hours."),
    "Coverage vs Target": ("Workforce", f"[Coverage %] - {target('coverage')}", PCT, "Coverage less its target, in percentage points."),
    "Regular Hours": ("Workforce", source_hours("REGULAR"), HOURS, "Hours worked by the scheduled employee."),
    "Relief Hours": ("Workforce", source_hours("RELIEF"), HOURS, "Hours worked by casual relief staff at straight time."),
    "Overtime Hours": ("Workforce", source_hours("OVERTIME"), HOURS, "Hours worked by off-rotation staff at 1.5 times pay."),
    "Agency Hours": ("Workforce", source_hours("AGENCY"), HOURS, "Hours worked by agency staff."),
    "Unfilled Hours": ("Workforce", "CALCULATE([Required Hours], KEEPFILTERS('Coverage Source'[Coverage Source ID] = \"UNFILLED\"))", HOURS, "Hours on posts nobody covered."),
    "Hours Not Worked": ("Workforce", "[Required Hours] - [Worked Hours]", HOURS, "Unfilled posts plus late starts and early finishes."),
    "Overtime Share": ("Workforce", "DIVIDE([Overtime Hours], [Worked Hours])", PCT, "Overtime hours divided by worked hours."),
    "Absence Hours": ("Workforce", gap_hours("Reason Group", "Unplanned absence"), HOURS, "Sick, personal and injury hours."),
    "Vacation Hours": ("Workforce", gap_hours("Reason Group", "Planned leave"), HOURS, "Vacation hours."),
    "Vacancy Hours": ("Workforce", gap_hours("Reason Group", "Vacancy"), HOURS, "Scheduled hours with no employee assigned."),
    "Gap Hours": ("Workforce", "CALCULATE([Required Hours], KEEPFILTERS('Gap Reason'[Gap Reason ID] <> \"NONE\"))", HOURS, "Hours that needed cover for any reason."),
    "Absence Rate": ("Workforce", "DIVIDE([Absence Hours], [Scheduled Hours])", PCT, "Unplanned absence divided by scheduled hours."),
    "Vacancy Rate": ("Workforce", "DIVIDE([Vacancy Hours], [Scheduled Hours])", PCT, "Vacant hours divided by scheduled hours."),
    "Relief Staff": ("Workforce", "CALCULATE(\n    COUNTROWS('Employee'),\n    'Employee'[Employment Type] = \"Relief\",\n    TREATAS(VALUES('Site'[Site ID]), 'Employee'[Home Site ID]),\n    TREATAS(VALUES('Department'[Department ID]), 'Employee'[Home Department ID])\n)", HOURS, "Relief workers on the roster of the selected sites and departments."),
    "Site Coverage Rank": ("Workforce", "IF(\n    HASONEVALUE('Site'[Site]),\n    RANKX(ALLSELECTED('Site'[Site]), [Coverage %], , ASC, Dense)\n)", "0", "1 is the site with the lowest coverage."),
    "Coverage 3-Month Average": ("Workforce", "VAR LastDay = MIN(MAX('Date'[Date]), [Last Actual Date])\nRETURN CALCULATE([Coverage %], DATESINPERIOD('Date'[Date], LastDay, -3, MONTH))", PCT, "Rolling three-month coverage, weighted by hours."),
    "Coverage PY": ("Workforce", prior("Coverage %"), PCT, "Coverage in the same months last year."),
    "Overtime Share PY": ("Workforce", prior("Overtime Share"), PCT, "Overtime share in the same months last year."),
    "Operating Cost": ("Finance", "SUM('Ledger'[Amount])", MONEY, "Actual operating expenditure from the ledger."),
    "Budget": ("Finance", "CALCULATE(SUM('Budget'[Amount]), KEEPFILTERS('Date'[Is Actual] = 1))", MONEY, "Budget for months that have actuals."),
    "Full-Year Budget": ("Finance", "SUM('Budget'[Amount])", MONEY, "Budget for every month in the selection."),
    "Budget Variance": ("Finance", "[Operating Cost] - [Budget]", MONEY, "Actual less budget. Positive means over budget."),
    "Budget Variance %": ("Finance", "DIVIDE([Budget Variance], [Budget])", PCT, "Budget variance as a share of budget."),
    "Labour Cost": ("Finance", "CALCULATE([Operating Cost], KEEPFILTERS('Account'[Account Group] = \"Labour\"))", MONEY, "All staffing accounts, including benefits and agency."),
    "Overtime Cost": ("Finance", "SUM('Shift Posts'[Overtime Pay])", MONEY, "Overtime pay before statutory loading. Matches ledger account 5130."),
    "Operating Cost PY": ("Finance", prior("Operating Cost"), MONEY, "Operating cost in the same months last year."),
    "Operating Cost YoY %": ("Finance", "DIVIDE([Operating Cost] - [Operating Cost PY], [Operating Cost PY])", PCT, "Change on the same months last year."),
    "Operating Cost MoM %": ("Finance", "VAR PreviousMonth = CALCULATE([Operating Cost], DATEADD('Date'[Date], -1, MONTH))\nRETURN IF(NOT ISBLANK([Operating Cost]), DIVIDE([Operating Cost] - PreviousMonth, PreviousMonth))", PCT, "Change on the previous month. Use with months on the axis."),
    "Operating Cost FYTD": ("Finance", "IF(\n    MIN('Date'[Date]) <= [Last Actual Date],\n    TOTALYTD([Operating Cost], 'Date'[Date], \"03-31\")\n)", MONEY, "Fiscal year-to-date cost. The fiscal year ends 31 March."),
    "Budget FYTD": ("Finance", "TOTALYTD([Full-Year Budget], 'Date'[Date], \"03-31\")", MONEY, "Fiscal year-to-date budget."),
    "Cost per Bed Night": ("Finance", "DIVIDE([Operating Cost], [Bed Nights])", RATE, "Operating cost divided by occupied bed nights."),
    "Value Not Worked": ("Finance", "SUMX(\n    SUMMARIZE('Shift Posts', 'Department'[Department ID], 'Date'[Fiscal Year]),\n    [Hours Not Worked]\n        * LOOKUPVALUE(\n            'Pay Rate'[Loaded Rate],\n            'Pay Rate'[Department ID], 'Department'[Department ID],\n            'Pay Rate'[Fiscal Year], 'Date'[Fiscal Year],\n            'Pay Rate'[Pay Step], 1\n        )\n)", MONEY, "Hours not worked at the standard loaded rate. An avoided bill, not a saving."),
    "Variance If Fully Staffed": ("Finance", "[Budget Variance] + [Value Not Worked]", MONEY, "Budget variance had every required hour been worked."),
    "Forecast Cost": ("Finance", """VAR LastDay = [Last Actual Date]
VAR CurrentYear = YEAR(LastDay) + IF(MONTH(LastDay) >= 4, 1, 0)
VAR ActualMonths = MOD(MONTH(LastDay) - 4, 12) + 1
RETURN
SUMX(
    VALUES('Account'[Account Group]),
    VAR ThisYear = CALCULATE([Operating Cost], REMOVEFILTERS('Date'), 'Date'[Fiscal Year] = CurrentYear, 'Date'[Fiscal Month] <= ActualMonths)
    VAR LastYear = CALCULATE([Operating Cost], REMOVEFILTERS('Date'), 'Date'[Fiscal Year] = CurrentYear - 1, 'Date'[Fiscal Month] <= ActualMonths)
    VAR SameMonthsLastYear = CALCULATE([Operating Cost], SAMEPERIODLASTYEAR(CALCULATETABLE(VALUES('Date'[Date]), KEEPFILTERS('Date'[Is Actual] = 0))))
    RETURN SameMonthsLastYear * DIVIDE(ThisYear, LastYear)
)""", MONEY, "Months without actuals: last year's month times year-to-date growth, by account group."),
    "Outlook": ("Finance", "[Operating Cost] + [Forecast Cost]", MONEY, "Actual cost to date plus forecast for remaining months."),
    "Bed Nights": ("Service", "SUM('Daily Service'[Nights])", HOURS, "Occupied beds, counted once per night."),
    "Occupancy": ("Service", "DIVIDE([Bed Nights], SUM('Daily Service'[Beds]))", PCT, "Bed nights divided by beds available, including winter overflow."),
    "Unmet Requests": ("Service", "SUM('Daily Service'[Unmet])", HOURS, "Requests above available beds."),
    "Incident Count": ("Service", "COUNTROWS('Incidents')", HOURS, "Reported incidents."),
    "Incidents per 1,000": ("Service", "DIVIDE(1000 * [Incident Count], [Bed Nights])", "0.0", "Incidents per 1,000 bed nights."),
    "Response in Target": ("Service", "DIVIDE(SUM('Incidents'[Within Target]), [Incident Count])", PCT, "Share of incidents answered within the severity target."),
    "Median Response Minutes": ("Service", "MEDIAN('Incidents'[Minutes])", "0.0", "Median minutes to respond."),
    "Scenario Staffing Change": ("Scenario", SCENARIO_VARS + RATES, MONEY, "Simulated change in annual staffing cost for the chosen levers. Not a realized saving."),
    "Scenario Overtime Hours": ("Scenario", SCENARIO_VARS + "        HOvertime * Remaining\n)", HOURS, "Overtime hours over 12 months under the chosen levers."),
    "Scenario Unfilled Hours": ("Scenario", SCENARIO_VARS + "        HUnfilled * Remaining\n)", HOURS, "Unfilled hours over 12 months under the chosen levers."),
    "Baseline Overtime Hours": ("Scenario", "VAR LastDay = [Last Actual Date]\nRETURN CALCULATE([Overtime Hours], REMOVEFILTERS('Date'), 'Date'[Date] > EDATE(LastDay, -12), 'Date'[Date] <= LastDay)", HOURS, "Overtime hours in the trailing 12 months."),
    "Scenario Coverage": ("Scenario", """VAR LastDay = [Last Actual Date]
VAR Months12 = CALCULATETABLE(VALUES('Date'[Date]), REMOVEFILTERS('Date'), 'Date'[Date] > EDATE(LastDay, -12), 'Date'[Date] <= LastDay)
VAR Required = CALCULATE([Required Hours], Months12)
VAR Filled = CALCULATE([Unfilled Hours], Months12) - [Scenario Unfilled Hours]
RETURN DIVIDE(CALCULATE([Worked Hours], Months12) + Filled, Required)""", PCT, "Coverage over 12 months under the chosen levers."),
    "Last Actual Date": ("Support", "CALCULATE(MAX('Shift Posts'[Shift Date]), REMOVEFILTERS())", "yyyy-mm-dd", "Last day with recorded shifts."),
    "Coverage Colour": ("Support", f"IF([Coverage %] >= {target('coverage')}, \"{GREEN}\", \"{RED}\")", None, "Font colour for coverage."),
    "Variance Colour": ("Support", f"SWITCH(TRUE(), [Budget Variance %] > 0.01, \"{RED}\", [Budget Variance %] < -0.01, \"{GREEN}\", \"{INK}\")", None, "Font colour for budget variance. Within 1% is neutral."),
    "Report Period": ("Support", "\"Actuals to \" & FORMAT([Last Actual Date], \"d mmmm yyyy\") & \". Synthetic data.\"", None, "Subtitle text."),
}
WHAT_IF = {"Relief Workers Added": ("GENERATESERIES(0, 24, 1)", "0"), "Vacancy Reduction": ("GENERATESERIES(0, 1, 0.05)", "0%"), "Absence Reduction": ("GENERATESERIES(0, 0.5, 0.05)", "0%")}

LOAD = """(file as text, columns as list) as table =>
let
    // DataRoot stays the static base address so scheduled refresh can validate the source.
    Raw = Csv.Document(Web.Contents(DataRoot, [RelativePath = file & ".csv"]), [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),
    Headers = Table.PromoteHeaders(Raw, [PromoteAllScalars = true]),
    Selected = Table.SelectColumns(Headers, List.Transform(columns, each _{0})),
    Blanks = Table.ReplaceValue(Selected, "", null, Replacer.ReplaceValue, Table.ColumnNames(Selected)),
    Typed = Table.TransformColumnTypes(Blanks, List.Transform(columns, each {_{0}, _{2}}), "en-CA"),
    Renamed = Table.RenameColumns(Typed, List.Transform(columns, each {_{0}, _{1}}))
in
    Renamed"""


def indent(text, tabs):
    return "\n".join("\t" * tabs + line if line else "" for line in text.split("\n"))


def m_source(csv, cols):
    m = {T: "type text", I: "Int64.Type", N: "type number", D: "type date", TS: "type datetime"}
    rows = ",\n".join(f'        {{"{c}", "{n}", {m[t]}}}' for c, n, t, _ in cols)
    return f'let\n    Source = LoadCsv("{csv}", {{\n{rows}\n    }})\nin\n    Source'


def table_tmdl(name, csv, cols):
    kinds = {T: "string", I: "int64", N: "double", D: "dateTime", TS: "dateTime"}
    out = [f"table {q(name)}", f"\tlineageTag: {uid(name)}"] + (["\tdataCategory: Time"] if name == "Date" else []) + [""]
    for _, col, kind, flags in cols:
        flag, _, extra = flags.partition(":")
        sort, fmt = (extra if flag.endswith("s") else None), (extra if flag.endswith("f") else None)
        out += [f"\tcolumn {q(col)}", f"\t\tdataType: {kinds[kind]}"]
        out += ["\t\tisHidden"] if "h" in flag else []
        out += ["\t\tisKey"] if "k" in flag else []
        fmt = fmt or {D: "yyyy-mm-dd", TS: "yyyy-mm-dd hh:nn", I: "0"}.get(kind)
        out += [f"\t\tformatString: {fmt}"] if fmt else []
        out += [f"\t\tlineageTag: {uid(name + col)}", "\t\tsummarizeBy: none", f"\t\tsourceColumn: {col}"]
        out += [f"\t\tsortByColumn: {q(sort)}"] if sort else []
        out += ["", "\t\tannotation SummarizationSetBy = User", ""]
    if name == "Date":
        out += ["\thierarchy 'Fiscal Calendar'", f"\t\tlineageTag: {uid('fiscal')}", ""]
        for lvl in ("Fiscal Label", "Fiscal Quarter", "Month Label"):
            out += [f"\t\tlevel '{lvl}'", f"\t\t\tlineageTag: {uid('lvl' + lvl)}", f"\t\t\tcolumn: '{lvl}'", ""]
    out += [f"\tpartition {q(name)} = m", "\t\tmode: import", "\t\tsource =", indent(m_source(csv, cols), 4), ""]
    return "\n".join(out)


def write_model():
    (MODEL / "tables").mkdir(parents=True)
    w = lambda p, t: p.write_text(t.rstrip() + "\n")
    w(MODEL.parent / "definition.pbism", json.dumps({"$schema": "https://developer.microsoft.com/json-schemas/fabric/item/semanticModel/definitionProperties/1.0.0/schema.json", "version": "4.2", "settings": {}}, indent=2))
    w(MODEL / "database.tmdl", "database\n\tcompatibilityLevel: 1601")
    names = [*TABLES, *WHAT_IF, KM]
    w(MODEL / "model.tmdl", "model Model\n\tculture: en-CA\n\tdefaultPowerBIDataSourceVersion: powerBI_V3\n\tdiscourageImplicitMeasures\n\tsourceQueryCulture: en-CA\n\n\tannotation __PBI_TimeIntelligenceEnabled = 0\n\n"
      + "\n".join(f"ref table {q(n)}" for n in names))
    w(MODEL / "expressions.tmdl", f'/// Address of the CSV folder. Point this at a local web server to test before publishing.\nexpression DataRoot = "{DATA_ROOT}" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]\n\tlineageTag: {uid("DataRoot")}\n\n'
      + f"/// Load, type and rename one CSV.\nexpression LoadCsv =\n{indent(LOAD, 2)}\n\tlineageTag: {uid('LoadCsv')}")
    rel = []
    for r in RELATIONSHIPS:
        rel += [f"relationship {uid('rel' + r[0] + r[1] + r[2])}"] + (["\tisActive: false"] if len(r) > 4 else []) + [f"\tfromColumn: {q(r[0])}.{q(r[1])}", f"\ttoColumn: {q(r[2])}.{q(r[3])}", ""]
    w(MODEL / "relationships.tmdl", "\n".join(rel))
    for name, (csv, cols) in TABLES.items():
        w(MODEL / f"tables/{name}.tmdl", table_tmdl(name, csv, cols))
    for name, (series, fmt) in WHAT_IF.items():
        w(MODEL / f"tables/{name}.tmdl", f"""/// What-if parameter.
table {q(name)}
	lineageTag: {uid(name)}

	measure {q(name + ' Value')} = SELECTEDVALUE({q(name)}[{name}], 0)
		formatString: {fmt}
		lineageTag: {uid(name + 'v')}

	column {q(name)}
		formatString: {fmt}
		lineageTag: {uid(name + 'c')}
		summarizeBy: none
		sourceColumn: [Value]

		extendedProperty ParameterMetadata =
				{{
				  "version": 0
				}}

		annotation SummarizationSetBy = User

	partition {q(name)} = calculated
		mode: import
		source = {series}
""")
    km = [f"table '{KM}'", f"\tlineageTag: {uid(KM)}", ""]
    for name, (folder, dax, fmt, note) in MEASURES.items():
        km += [f"\t/// {note}"]
        km += [f"\tmeasure {q(name)} = {dax}"] if "\n" not in dax else [f"\tmeasure {q(name)} =", indent(dax, 3)]
        km += [f"\t\tformatString: {fmt}"] if fmt else []
        km += [f"\t\tdisplayFolder: {folder}", f"\t\tlineageTag: {uid('m' + name)}", ""]
    km += ["\tcolumn Placeholder", "\t\tisHidden", f"\t\tlineageTag: {uid('ph')}", "\t\tsummarizeBy: none", "\t\tsourceColumn: [Placeholder]", "", f"\tpartition '{KM}' = calculated", "\t\tmode: import", '\t\tsource = ROW("Placeholder", BLANK())']
    w(MODEL / f"tables/{KM}.tmdl", "\n".join(km))


# ---------------------------------------------------------------- report
BASE = "https://developer.microsoft.com/json-schemas/fabric/item/report/"
lit = lambda v: {"expr": {"Literal": {"Value": v}}}
text = lambda v: lit("'" + v.replace("'", "''") + "'")
color = lambda v: {"solid": {"color": text(v)}}
num = lambda v: lit(f"{v}D")
yes, no = lit("true"), lit("false")
hexid = lambda s, n=20: hashlib.sha256(s.encode()).hexdigest()[:n]


def save(path, obj, schema):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"$schema": BASE + schema + "/schema.json", **obj}, indent=2, ensure_ascii=False) + "\n")


def field(ref):
    """'Table.Column' for a column, or a bare measure name."""
    table, _, col = ref.partition(".")
    if col:
        assert col in [c[1] for c in TABLES[table][1]] if table in TABLES else table in WHAT_IF, ref
        return {"Column": {"Expression": {"SourceRef": {"Entity": table}}, "Property": col}}, ref
    home = next((t for t in WHAT_IF if ref == t + " Value"), KM)
    assert home != KM or ref in MEASURES, ref
    return {"Measure": {"Expression": {"SourceRef": {"Entity": home}}, "Property": ref}}, f"{home}.{ref}"


class Page:
    def __init__(self, order, title, drill=None):
        self.id, self.n, self.title = hexid("page" + title), 0, title
        page = {"name": self.id, "displayName": title, "displayOption": "FitToPage", "height": 720, "width": 1280,
                "objects": {"background": [{"properties": {"color": color("#FFFFFF"), "transparency": num(0)}}]}}
        if drill:
            f, name = field(drill)[0], "Filter" + hexid("drill" + title, 24)
            page |= {"visibility": "HiddenInViewMode", "filterConfig": {"filters": [{"name": name, "field": f, "type": "Categorical", "howCreated": "Drillthrough"}]},
                     "pageBinding": {"name": "Pod", "type": "Drillthrough", "parameters": [{"name": "Param_" + name, "boundFilter": name, "fieldExpr": f}]}}
        self.dir = REPORT / f"definition/pages/{self.id}"
        save(self.dir / "page.json", page, "definition/page/2.1.0")
        self.textbox(title, 24, 14, 520, 50, 20, True)

    def visual(self, kind, x, y, w, h, roles=None, title=None, sort=None, objects=None, extra=None, container=None, **top):
        self.n += 1
        name = hexid(f"{self.title}{self.n}{kind}")
        v = {"visualType": kind}
        if roles:
            state = {}
            for role, refs in roles.items():
                proj = []
                for r in refs:
                    f, ref = field(r)
                    proj.append({"field": f, "queryRef": ref, "nativeQueryRef": ref.split(".", 1)[1]} | ({"active": True} if role in ("Category", "Rows") else {}))
                state[role] = {"projections": proj}
            v["query"] = {"queryState": state}
            if sort:
                v["query"]["sortDefinition"] = {"sort": [{"field": field(sort[0])[0], "direction": sort[1]}]}
        if objects:
            v["objects"] = objects
        box = {"title": [{"properties": {"show": yes, "text": text(title)}}]} if title else {"title": [{"properties": {"show": no}}]}
        v["visualContainerObjects"] = box | (container or {})
        v |= extra or {}
        v["drillFilterOtherVisuals"] = True
        save(self.dir / f"visuals/{name}/visual.json", {"name": name, "position": {"x": x, "y": y, "z": self.n * 1000, "height": h, "width": w, "tabOrder": self.n * 1000}, "visual": v, **top}, "definition/visualContainer/2.9.0")
        return name

    def textbox(self, value, x, y, w, h, size, bold=False, tone=INK):
        run = {"value": value, "textStyle": {"fontSize": f"{size}pt", "fontWeight": "bold" if bold else "normal", "color": tone}}
        self.visual("textbox", x, y, w, h, objects={"general": [{"properties": {"paragraphs": [{"textRuns": [run]}]}}]})

    def slicers(self):
        for k, (ref, label, default) in enumerate([("Date.Fiscal Label", "Fiscal year", "FY2027"), ("Site.Site", "Site", None), ("Shift.Shift", "Shift", None)]):
            table, col = ref.split(".")
            objects = {"data": [{"properties": {"mode": text("Dropdown")}}], "header": [{"properties": {"show": yes, "text": text(label)}}]}
            if default:
                objects["general"] = [{"properties": {"filter": {"filter": {"Version": 2, "From": [{"Name": "d", "Entity": table, "Type": 0}], "Where": [{"Condition": {"In": {
                    "Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "d"}}, "Property": col}}], "Values": [[{"Literal": {"Value": f"'{default}'"}}]]}}}]}}}}]
            self.visual("slicer", 800 + k * 156, 4, 148, 78, {"Values": [ref]}, objects=objects, extra={"syncGroup": {"groupName": col, "fieldChanges": True, "filterChanges": True}})

    def cards(self, measures, y=84, h=86):
        self.visual("cardVisual", 24, y, 1232, h, {"Data": measures}, objects={"value": [{"properties": {"fontSize": num(22)}, "selector": {"id": "default"}}], "label": [{"properties": {"fontSize": num(10)}, "selector": {"id": "default"}}]})


def paint(measure, driver):
    """Font colour of a table column driven by a DAX measure that returns a hex code."""
    return {"properties": {"fontColor": {"solid": {"color": {"expr": field(driver)[0]}}}}, "selector": {"data": [{"dataViewWildcard": {"matchingOption": 1}}], "metadata": f"{KM}.{measure}"}}


def series(measure, hue):
    return {"properties": {"fill": color(hue)}, "selector": {"metadata": f"{KM}.{measure}"}}


def write_report():
    save(REPORT / "definition.pbir", {"version": "4.0", "datasetReference": {"byPath": {"path": "../Operations.SemanticModel"}}}, "definitionProperties/2.0.0")
    save(REPORT / "definition/version.json", {"version": "2.0.0"}, "definition/versionMetadata/1.0.0")
    theme = "LarkfieldOperations-3f7a21c4.json"
    themes = REPORT / "StaticResources/RegisteredResources"
    themes.mkdir(parents=True)
    (themes / theme).write_text(json.dumps({
        "name": theme, "dataColors": ["#3A424D", BLUE, AMBER, VIOLET, RED, "#A9AFB8", GREEN, MUTED], "foreground": INK, "background": "#FFFFFF", "tableAccent": INK, "good": GREEN, "bad": RED, "neutral": MUTED,
        "textClasses": {"title": {"fontFace": "Segoe UI Semibold", "fontSize": 11, "color": INK}, "label": {"fontFace": "Segoe UI", "fontSize": 9, "color": MUTED}, "callout": {"fontFace": "Segoe UI Semibold", "fontSize": 22, "color": INK}},
        "visualStyles": {"*": {"*": {"border": [{"show": False}], "background": [{"show": True, "color": {"solid": {"color": "#FFFFFF"}}, "transparency": 0}]}}}}, indent=2) + "\n")
    save(REPORT / "definition/report.json", {
        "themeCollection": {"baseTheme": {"name": "CY24SU10", "reportVersionAtImport": {"visual": "1.8.95", "report": "2.0.95", "page": "1.3.95"}, "type": "SharedResources"},
                            "customTheme": {"name": theme, "reportVersionAtImport": {"visual": "2.9.0", "report": "3.3.0", "page": "2.1.0"}, "type": "RegisteredResources"}},
        "resourcePackages": [{"name": "RegisteredResources", "type": "RegisteredResources", "items": [{"name": theme, "path": theme, "type": "CustomTheme"}]}],
        "settings": {"useStylableVisualContainerHeader": True, "defaultDrillFilterOtherVisuals": True}}, "definition/report/3.3.0")
    month = "Date.Month"
    p1 = Page(0, "Executive overview")
    p1.slicers()
    p1.cards(["Operating Cost", "Budget Variance %", "Coverage %", "Overtime Share", "Occupancy", "Response in Target"])
    p1.visual("lineClusteredColumnComboChart", 24, 176, 610, 250, {"Category": [month], "Y": ["Operating Cost"], "Y2": ["Budget"]}, "Monthly operating cost and budget", (month, "Ascending"),
              {"dataPoint": [series("Operating Cost", "#3A424D"), series("Budget", RED)]})
    p1.visual("lineChart", 646, 176, 610, 250, {"Category": [month], "Y": ["Coverage %", "Coverage 3-Month Average"]}, "Staffing coverage by month", (month, "Ascending"),
              {"dataPoint": [series("Coverage %", "#A9AFB8"), series("Coverage 3-Month Average", "#3A424D")]})
    p1.visual("pivotTable", 24, 438, 850, 262, {"Rows": ["Site.Site"], "Values": ["Coverage %", "Overtime Share", "Vacancy Rate", "Cost per Bed Night", "Response in Target", "Budget Variance %"]}, "Site scorecard. Right-click a site to drill through.",
              objects={"values": [paint("Coverage %", "Coverage Colour"), paint("Budget Variance %", "Variance Colour")]})
    p1.visual("cardVisual", 886, 438, 370, 262, {"Data": ["Budget Variance", "Value Not Worked", "Variance If Fully Staffed"]}, "What the budget result hides")
    p2 = Page(1, "Workforce")
    p2.slicers()
    p2.cards(["Required Hours", "Worked Hours", "Coverage vs Target", "Absence Rate", "Vacancy Rate", "Unfilled Hours"])
    p2.visual("columnChart", 24, 176, 740, 262, {"Category": [month], "Y": ["Relief Hours", "Overtime Hours", "Agency Hours", "Unfilled Hours"]}, "How gaps were covered", (month, "Ascending"),
              {"dataPoint": [series("Relief Hours", BLUE), series("Overtime Hours", AMBER), series("Agency Hours", VIOLET), series("Unfilled Hours", RED)]})
    p2.visual("clusteredBarChart", 776, 176, 480, 262, {"Category": ["Gap Reason.Reason"], "Y": ["Gap Hours"]}, "Why posts opened", ("Gap Hours", "Descending"))
    p2.visual("pivotTable", 24, 450, 740, 250, {"Rows": ["Department.Department"], "Columns": ["Shift.Shift"], "Values": ["Coverage %", "Overtime Share", "Absence Rate"]}, "Day and night by department", objects={"values": [paint("Coverage %", "Coverage Colour")]})
    p2.visual("tableEx", 776, 450, 480, 250, {"Values": ["Employee.Employee ID", "Overtime Hours", "Overtime Cost"]}, "Overtime by employee (synthetic IDs)", ("Overtime Hours", "Descending"))
    p3 = Page(2, "Financial performance")
    p3.slicers()
    p3.cards(["Operating Cost", "Budget", "Budget Variance", "Operating Cost YoY %", "Cost per Bed Night", "Overtime Cost"])
    p3.visual("waterfallChart", 24, 176, 740, 262, {"Category": ["Account.Account"], "Y": ["Budget Variance"]}, "Budget variance by account")
    p3.visual("lineChart", 776, 176, 480, 262, {"Category": [month], "Y": ["Operating Cost FYTD", "Budget FYTD"]}, "Fiscal year to date", (month, "Ascending"), {"dataPoint": [series("Operating Cost FYTD", "#3A424D"), series("Budget FYTD", RED)]})
    p3.visual("pivotTable", 24, 450, 740, 250, {"Rows": ["Account.Account Group", "Account.Account"], "Values": ["Operating Cost", "Budget", "Budget Variance", "Budget Variance %", "Operating Cost PY"]}, "Account detail", objects={"values": [paint("Budget Variance %", "Variance Colour")]})
    p3.visual("lineClusteredColumnComboChart", 776, 450, 480, 250, {"Category": [month], "Y": ["Outlook"], "Y2": ["Full-Year Budget"]}, "Outlook and full-year budget", (month, "Ascending"), {"dataPoint": [series("Outlook", "#3A424D"), series("Full-Year Budget", RED)]})
    p4 = Page(3, "Operations")
    p4.slicers()
    p4.cards(["Bed Nights", "Occupancy", "Unmet Requests", "Incidents per 1,000", "Response in Target", "Median Response Minutes"])
    p4.visual("lineChart", 24, 176, 610, 262, {"Category": [month], "Series": ["Site.Site"], "Y": ["Occupancy"]}, "Occupancy by site", (month, "Ascending"))
    p4.visual("columnChart", 646, 176, 610, 262, {"Category": ["Incidents.Reported Hour"], "Y": ["Incident Count"]}, "Incidents by hour reported", ("Incidents.Reported Hour", "Ascending"))
    p4.visual("pivotTable", 24, 450, 610, 250, {"Rows": ["Incidents.Category"], "Columns": ["Incidents.Severity"], "Values": ["Incident Count"]}, "Incident category and severity")
    p4.visual("clusteredBarChart", 646, 450, 610, 250, {"Category": ["Site.Site"], "Y": ["Response in Target"]}, "Response within target by site", ("Response in Target", "Ascending"))
    p5 = Page(4, "Scenario planning")
    p5.textbox("Simulated estimates on the trailing 12 months. These are not realized savings.", 24, 58, 900, 38, 11, tone=MUTED)
    for k, name in enumerate(WHAT_IF):
        p5.visual("slicer", 24 + k * 412, 96, 400, 96, {"Values": [f"{name}.{name}"]}, name, objects={"data": [{"properties": {"mode": text("Single")}}]})
    p5.cards(["Scenario Staffing Change", "Scenario Coverage", "Baseline Overtime Hours", "Scenario Overtime Hours", "Scenario Unfilled Hours"], 208, 110)
    p5.visual("clusteredBarChart", 24, 334, 610, 366, {"Category": ["Site.Site"], "Y": ["Baseline Overtime Hours", "Scenario Overtime Hours"]}, "Overtime hours before and after", objects={"dataPoint": [series("Baseline Overtime Hours", "#A9AFB8"), series("Scenario Overtime Hours", AMBER)]})
    p5.visual("pivotTable", 646, 334, 610, 366, {"Rows": ["Department.Staff Group"], "Values": ["Baseline Overtime Hours", "Scenario Overtime Hours", "Scenario Unfilled Hours", "Scenario Staffing Change"]}, "Effect by staff group")
    p6 = Page(5, "Site detail", drill="Site.Site")
    p6.visual("actionButton", 1140, 14, 116, 36, objects={"text": [{"properties": {"show": yes}}, {"properties": {"text": text("Back")}, "selector": {"id": "default"}}], "icon": [{"properties": {"show": no}}]},
              container={"visualLink": [{"properties": {"show": yes, "type": text("Back")}}]}, howCreated="InsertVisualButton")
    p6.cards(["Coverage %", "Overtime Share", "Vacancy Rate", "Absence Rate", "Cost per Bed Night", "Response in Target"])
    p6.visual("lineChart", 24, 176, 610, 262, {"Category": [month], "Y": ["Coverage %", "Coverage PY"]}, "Coverage against last year", (month, "Ascending"), {"dataPoint": [series("Coverage %", "#3A424D"), series("Coverage PY", "#A9AFB8")]})
    p6.visual("clusteredBarChart", 646, 176, 610, 262, {"Category": ["Gap Reason.Reason"], "Y": ["Gap Hours"]}, "Why posts opened", ("Gap Hours", "Descending"))
    p6.visual("pivotTable", 24, 450, 1232, 250, {"Rows": ["Account.Account"], "Values": ["Operating Cost", "Budget", "Budget Variance", "Budget Variance %"]}, "Account detail", objects={"values": [paint("Budget Variance %", "Variance Colour")]})
    pages = [p1, p2, p3, p4, p5, p6]
    save(REPORT / "definition/pages/pages.json", {"pageOrder": [p.id for p in pages], "activePageName": p1.id}, "definition/pagesMetadata/1.0.0")
    (OUT / "Operations.pbip").write_text(json.dumps({"$schema": "https://developer.microsoft.com/json-schemas/fabric/pbip/pbipProperties/1.0.0/schema.json", "version": "1.0", "artifacts": [{"report": {"path": "Operations.Report"}}], "settings": {"enableAutoRecovery": True}}, indent=2) + "\n")
    for folder, kind in ((REPORT, "Report"), (MODEL.parent, "SemanticModel")):
        (folder / ".platform").write_text(json.dumps({"$schema": "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json", "metadata": {"type": kind, "displayName": "Operations"}, "config": {"version": "2.0", "logicalId": uid(kind)}}, indent=2) + "\n")


def write_scripts():
    """Readable copies for reviewers, plus a DAX query and the SQL values it should return."""
    s = OUT / "scripts"
    s.mkdir()
    (s / "measures.dax").write_text("// Generated from src/powerbi.py. Every measure in the model, by folder.\n\n" + "\n\n".join(f"// {f} | {note}\n[{n}] =\n{dax}" for n, (f, dax, _, note) in MEASURES.items()) + "\n")
    (s / "power_query.pq").write_text(f"// Generated from src/powerbi.py.\n\n// Parameter: DataRoot\n\"{DATA_ROOT}\"\n\n// Function: LoadCsv\n{LOAD}\n\n" + "\n\n".join(f"// Query: {n}\n{m_source(c, cols)}" for n, (c, cols) in TABLES.items()) + "\n")
    checked = ["Operating Cost", "Budget", "Coverage %", "Overtime Share", "Overtime Cost", "Absence Rate", "Vacancy Rate", "Occupancy", "Cost per Bed Night", "Response in Target", "Value Not Worked", "Operating Cost PY"]
    pairs = ",\n    ".join(f'"{m}", [{m}]' for m in checked)
    (s / "check_values.dax").write_text(f"""// Paste into DAX query view, run, and compare with expected_values.csv.
EVALUATE
SUMMARIZECOLUMNS(
    'Site'[Site],
    TREATAS({{"FY2027"}}, 'Date'[Fiscal Label]),
    {pairs}
)
ORDER BY 'Site'[Site]

// Scenario check: relief +12, vacancy -40%, absence -10%
EVALUATE
CALCULATETABLE(
    ROW("Staffing change", [Scenario Staffing Change], "Overtime hours", [Scenario Overtime Hours], "Unfilled hours", [Scenario Unfilled Hours], "Coverage", [Scenario Coverage]),
    TREATAS({{12}}, 'Relief Workers Added'[Relief Workers Added]),
    TREATAS({{0.4}}, 'Vacancy Reduction'[Vacancy Reduction]),
    TREATAS({{0.1}}, 'Absence Reduction'[Absence Reduction])
)
""")
    con = sqlite3.connect(DB)
    df = pd.read_sql("""
        WITH w AS (SELECT site_id, SUM(worked_hours) / SUM(required_hours) c, SUM(overtime_hours) / SUM(worked_hours) o, SUM(overtime_cost) oc, SUM(absence_hours) / SUM(scheduled_hours) a,
                     SUM(vacancy_hours) / SUM(scheduled_hours) v, SUM(unworked_value) u FROM v_workforce_month WHERE fiscal_year = 2027 GROUP BY 1),
        f AS (SELECT site_id, SUM(actual) actual, SUM(budget) budget FROM v_finance_month WHERE fiscal_year = 2027 AND is_actual = 1 GROUP BY 1),
        p AS (SELECT site_id, SUM(actual) py FROM v_finance_month WHERE fiscal_year = 2026 AND fiscal_month <= 8 GROUP BY 1),
        d AS (SELECT site_id, SUM(bed_nights) n, 1.0 * SUM(bed_nights) / SUM(beds_available) occ FROM fact_daily_service JOIN dim_date ON date_key = service_date WHERE fiscal_year = 2027 GROUP BY 1),
        i AS (SELECT site_id, AVG(1.0 * within_target) r FROM fact_incident JOIN dim_date ON date_key = shift_date WHERE fiscal_year = 2027 GROUP BY 1)
        SELECT site_name, actual, budget, c, o, oc, a, v, occ, actual / n, r, u, py FROM w JOIN f USING (site_id) JOIN p USING (site_id) JOIN d USING (site_id) JOIN i USING (site_id) JOIN dim_site USING (site_id) ORDER BY 1""", con)
    df.columns = ["Site"] + checked
    df.round(6).to_csv(s / "expected_values.csv", index=False, lineterminator="\n")
    r = scenario.evaluate(*scenario.select(*scenario.baseline(con)), relief=12, vacancy=0.4, absence=0.1)
    pd.DataFrame([{"Staffing change": r["staffing"], "Overtime hours": r["overtime_hours"], "Unfilled hours": r["unfilled_hours"], "Coverage": r["coverage"]}]).round(6).to_csv(s / "expected_scenario.csv", index=False, lineterminator="\n")


if __name__ == "__main__":
    for d in ("Operations.SemanticModel", "Operations.Report", "scripts"):
        shutil.rmtree(OUT / d, ignore_errors=True)
    write_model()
    write_report()
    write_scripts()
    print(f"{len(TABLES)} source tables, {len(RELATIONSHIPS)} relationships, {len(MEASURES) + len(WHAT_IF)} measures")
