"""Build the Excel management workbook: live formulas, native PivotTables and SQL control totals.

openpyxl writes the file. IronCalc calculates every formula and the results are cached in the
file, so previewers that do not calculate (GitHub, Quick Look) still show numbers.
"""
import json
import re
import shutil
import sqlite3
import zipfile
from datetime import date

import ironcalc
import pandas as pd
from openpyxl import Workbook, load_workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.formatting.rule import CellIsRule, ColorScaleRule, DataBarRule, FormulaRule
from openpyxl.pivot.cache import CacheDefinition
from openpyxl.pivot.record import RecordList
from openpyxl.pivot.table import TableDefinition
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter as L
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.xml.functions import fromstring

import scenario
from database import DB, ROOT

OUT = ROOT / "excel/Operations_Management_Workbook.xlsx"
INK, MUTED, LINE, PALE, INPUT = "1D2126", "5F6771", "D5D9DE", "F3F4F6", "FFF7DB"
GOOD, BAD = "2F7A43", "B42318"
SITES = ["Riverside", "Junction", "Northgate", "Prairie View", "Foothills", "Cedar"]
NUM, MONEY, PCT, RATE = "#,##0;-#,##0;0", '"$"#,##0;-"$"#,##0;"$"0', "0.0%;-0.0%;0.0%", '"$"#,##0.00'
WF = ["month_start", "fiscal_year", "fiscal_month", "site_name", "shift_name", "department_name", "required_hours", "scheduled_hours", "worked_hours", "regular_hours",
      "relief_hours", "overtime_hours", "agency_hours", "unfilled_hours", "absence_hours", "vacation_hours", "vacancy_hours", "surge_hours", "unworked_value",
      "regular_cost", "leave_cost", "relief_cost", "overtime_cost", "agency_cost", "premium_cost", "benefits_cost"]


def frames(con):
    wf = pd.read_sql("SELECT * FROM v_workforce_month JOIN dim_site USING (site_id) JOIN dim_shift USING (shift_code) JOIN dim_department USING (department_id) ORDER BY month_start, site_id, shift_code, department_id", con)[WF]
    fin = pd.read_sql("""SELECT month_start, fiscal_year, fiscal_month, site_name, account_name, account_group, actual, budget
        FROM v_finance_month JOIN dim_site USING (site_id) ORDER BY month_start, site_id, account_id""", con)
    svc = pd.read_sql("""SELECT p.month_start, d.fiscal_year, d.fiscal_month, site_name, s.beds_available, s.bed_nights, s.unmet_requests, planned_bed_nights, i.incidents, i.within_target
        FROM fact_service_plan p JOIN dim_date d ON d.date_key = p.month_start JOIN dim_site USING (site_id)
        LEFT JOIN (SELECT month_start, site_id, SUM(beds_available) beds_available, SUM(bed_nights) bed_nights, SUM(unmet_requests) unmet_requests
                   FROM fact_daily_service JOIN dim_date ON date_key = service_date GROUP BY 1, 2) s USING (month_start, site_id)
        LEFT JOIN (SELECT month_start, site_id, COUNT(*) incidents, SUM(within_target) within_target FROM fact_incident JOIN dim_date ON date_key = shift_date GROUP BY 1, 2) i USING (month_start, site_id)
        ORDER BY 1, site_id""", con)
    for f in (wf, fin, svc):
        f["month_start"] = [date.fromisoformat(x) for x in f.month_start]
    return wf, fin, svc


class Sheet:
    """Small wrapper so layout code reads as cell, value, style."""
    def __init__(self, wb, name, widths, tab=INK):
        self.ws = wb.create_sheet(name)
        self.ws.sheet_view.showGridLines = False
        self.ws.sheet_properties.tabColor = tab
        for i, w in enumerate(widths, 1):
            self.ws.column_dimensions[L(i)].width = w

    def put(self, ref, value, fmt=None, bold=False, color=INK, size=10, fill=None, align=None, wrap=False, top=False, italic=False, valign=None):
        c = self.ws[ref]
        c.value = value
        c.font = Font(name="Arial", size=size, bold=bold, color=color, italic=italic)
        c.alignment = Alignment(horizontal=align, vertical=valign or ("top" if wrap else "center"), wrap_text=wrap)
        if fmt:
            c.number_format = fmt
        if fill:
            c.fill = PatternFill("solid", fgColor=fill)
        if top:
            c.border = Border(top=Side("thin", color=LINE))
        return c

    def title(self, text, sub):
        self.put("B1", text, bold=True, size=18)
        self.put("B2", sub, color=MUTED)
        self.ws.row_dimensions[1].height = 30

    def header(self, row, labels, col=2):
        for i, t in enumerate(labels):
            self.put(f"{L(col + i)}{row}", t, bold=True, color="FFFFFF", fill=INK, align="left" if i == 0 else "right", wrap=True, valign="center")
        self.ws.row_dimensions[row].height = 28

    def input(self, ref, value, fmt=None):
        c = self.put(ref, value, fmt, color="1F4FA3", fill=INPUT, align="center", bold=True)
        c.border = Border(*[Side("thin", color="C9B458")] * 4)


def choose(ws, ref, formula, message):
    dv = DataValidation(type="list", formula1=formula, allow_blank=False, showErrorMessage=True, error=message, errorTitle="Not a valid choice")
    ws.add_data_validation(dv)
    dv.add(ref)


def data_sheet(wb, name, df, prefix):
    ws = wb.create_sheet(name)
    ws.sheet_properties.tabColor = "A9AFB8"
    ws.append(list(df.columns))
    for r in df.astype(object).where(df.notna(), None).itertuples(index=False):
        ws.append(list(r))
    for c in ws[1]:
        c.font, c.fill = Font(name="Arial", size=9, bold=True, color="FFFFFF"), PatternFill("solid", fgColor=INK)
    for i, col in enumerate(df.columns, 1):
        ws.column_dimensions[L(i)].width = max(12, len(col) + 2)
        wb.defined_names[f"{prefix}_{col}"] = DefinedName(f"{prefix}_{col}", attr_text=f"'{name}'!${L(i)}$2:${L(i)}${len(df) + 1}")
    for row in ws.iter_rows(min_row=2, max_col=1):
        row[0].number_format = "yyyy-mm-dd"
    ws.freeze_panes, ws.auto_filter.ref = "A2", ws.dimensions


def summary(wb):
    s = Sheet(wb, "Summary", [2, 32, 15, 15, 15, 15, 15, 17, 3, 11, 13, 13, 13, 11, 11], tab=BAD)
    ws, put = s.ws, s.put
    s.title("Operations and workforce report", "Larkfield Community Shelters is fictional. All data are synthetic. Change the yellow cells to refresh every sheet.")
    for ref, t in (("B4", "Site"), ("D4", "Fiscal year"), ("F4", "Through month")):
        put(ref, t, bold=True, align="right" if ref != "B4" else None)
    s.input("C4", "All sites")
    s.input("E4", 2027, "0")
    s.input("G4", 8, "0")
    choose(ws, "C4", "=lst_sites", "Pick a site from the list.")
    choose(ws, "E4", '"2025,2026,2027"', "Data cover fiscal 2025 to 2027.")
    choose(ws, "G4", '"1,2,3,4,5,6,7,8,9,10,11,12"', "Use 1 (April) to 12 (March).")
    put("B5", '="Reporting April to "&TEXT(DATE(sel_year-1,3+sel_month,1),"mmmm yyyy")&IF(AND(sel_year=2027,G4>8)," (actuals end in November 2026)","")', color=MUTED)
    for n, ref in dict(sel_site="$C$4", sel_year="$E$4").items():
        wb.defined_names[n] = DefinedName(n, attr_text=f"Summary!{ref}")
    s.header(7, ["Measure", "Actual", "Target or budget", "Variance", "Prior year", "Change", "Status"])

    def w(m, y="sel_year"):
        return f'SUMIFS(wf_{m},wf_site_name,sel_crit,wf_fiscal_year,{y},wf_fiscal_month,"<="&sel_month)'

    def f(m, y="sel_year", acc=""):
        return f'SUMIFS(fin_{m},fin_site_name,sel_crit,fin_fiscal_year,{y},fin_fiscal_month,"<="&sel_month{acc})'

    def v(m, y="sel_year"):
        return f'SUMIFS(svc_{m},svc_site_name,sel_crit,svc_fiscal_year,{y},svc_fiscal_month,"<="&sel_month)'

    ot = ',fin_account_name,"Overtime"'
    t = lambda k: f'_xlfn.XLOOKUP("{k}",tgt_id,tgt_value)'
    # label, formula by year, target, number format, direction (1 higher is better, -1 lower is better, 0 neutral)
    rows = [
        ("Operating cost", lambda y: f("actual", y), f("budget"), MONEY, -1),
        ("Overtime cost", lambda y: f("actual", y, ot), f("budget", acc=ot), MONEY, -1),
        ("Staffing coverage", lambda y: f"{w('worked_hours', y)}/{w('required_hours', y)}", t("coverage"), PCT, 1),
        ("Overtime share of worked hours", lambda y: f"{w('overtime_hours', y)}/{w('worked_hours', y)}", t("overtime_share"), PCT, -1),
        ("Unplanned absence rate", lambda y: f"{w('absence_hours', y)}/{w('scheduled_hours', y)}", t("absence_rate"), PCT, -1),
        ("Vacancy rate", lambda y: f"{w('vacancy_hours', y)}/{w('scheduled_hours', y)}", t("vacancy_rate"), PCT, -1),
        ("Bed occupancy", lambda y: f"{v('bed_nights', y)}/{v('beds_available', y)}", None, PCT, 0),
        ("Cost per bed night", lambda y: f"{f('actual', y)}/{v('bed_nights', y)}", f"{f('budget')}/{v('planned_bed_nights')}", RATE, -1),
        ("Incidents per 1,000 bed nights", lambda y: f"1000*{v('incidents', y)}/{v('bed_nights', y)}", None, "0.0", 0),
        ("Response within target", lambda y: f"{v('within_target', y)}/{v('incidents', y)}", t("response_within_target"), PCT, 1),
    ]
    for i, (label, fn, target, fmt, way) in enumerate(rows, 8):
        put(f"B{i}", label, top=True)
        put(f"C{i}", "=" + fn("sel_year"), fmt, bold=True, top=True)
        put(f"D{i}", "=" + target if target else "No target", fmt, top=True, align="right", color=INK if target else MUTED)
        put(f"E{i}", f"=C{i}-D{i}" if target else "", fmt, top=True)
        put(f"F{i}", f'=IFERROR({fn("sel_year-1")},"n/a")' if "/" in fn("x") else f'=IF(sel_year=2025,"n/a",{fn("sel_year-1")})', fmt, top=True, align="right")
        put(f"G{i}", f'=IFERROR(C{i}-F{i},"n/a")', fmt, top=True, align="right")
        # One status rule for all: within 1% of target counts as on target.
        status = f'=IF(ABS(E{i})<=0.01*D{i},"On target",IF(E{i}*{way}>0,"Better than target","Off target"))' if way else "Context only"
        put(f"H{i}", status, top=True, align="right", bold=bool(way), color=INK if way else MUTED)
    ws.conditional_formatting.add("H8:H17", CellIsRule(operator="equal", formula=['"Off target"'], font=Font(color=BAD, bold=True)))
    ws.conditional_formatting.add("H8:H17", CellIsRule(operator="equal", formula=['"Better than target"'], font=Font(color=GOOD, bold=True)))

    put("B20", "What the budget result hides", bold=True, size=12)
    put("B21", "Required hours not worked")
    put("C21", f"={w('required_hours')}-{w('worked_hours')}", NUM, bold=True)
    put("B22", "Value at standard pay rates")
    put("C22", f"={w('unworked_value')}", MONEY, bold=True)
    put("B23", "Budget variance if every post were filled")
    put("C23", "=E8+C22", MONEY, bold=True)
    put("D21", "Pay step 1 plus benefits, by department. An estimate of the bill avoided by leaving posts empty, not a recommendation to spend it.", color=MUTED, wrap=True)
    ws.merge_cells("D21:H23")

    put("B25", "Largest account variances", bold=True, size=12)
    s.header(26, ["Account", "Actual", "Budget", "Variance", "Variance %"])
    for i in range(27, 32):
        k = i - 26
        put(f"B{i}", f"=INDEX(Variance!$B$6:$B$18,MATCH({k},Variance!$H$6:$H$18,0))", top=True)
        for col, src, fmt in (("C", "D", MONEY), ("D", "E", MONEY), ("E", "F", MONEY), ("F", "G", PCT)):
            put(f"{col}{i}", f"=_xlfn.XLOOKUP($B{i},Variance!$B$6:$B$18,Variance!${src}$6:${src}$18)", fmt, top=True)
    ws.conditional_formatting.add("E27:F31", CellIsRule(operator="greaterThan", formula=["0"], font=Font(color=BAD)))
    ws.conditional_formatting.add("E27:F31", CellIsRule(operator="lessThan", formula=["0"], font=Font(color=GOOD)))

    # Monthly trend for the selected year
    s.header(7, ["Month", "Actual", "Budget", "Prior year", "Coverage", "Overtime %"], col=10)
    for i in range(8, 20):
        m = i - 7
        put(f"J{i}", f'=DATE(sel_year-1,3+{m},1)', "mmm yy", top=True)
        fin = lambda col, y: f'SUMIFS(fin_{col},fin_site_name,sel_crit,fin_fiscal_year,{y},fin_fiscal_month,{m})'
        wfm = lambda col: f'SUMIFS(wf_{col},wf_site_name,sel_crit,wf_fiscal_year,sel_year,wf_fiscal_month,{m})'
        put(f"K{i}", f"=IF({fin('actual', 'sel_year')}=0,NA(),{fin('actual', 'sel_year')})", MONEY, top=True)
        put(f"L{i}", f"={fin('budget', 'sel_year')}", MONEY, top=True)
        put(f"M{i}", f"=IF(sel_year=2025,NA(),{fin('actual', 'sel_year-1')})", MONEY, top=True)
        put(f"N{i}", f"=IFERROR({wfm('worked_hours')}/{wfm('required_hours')},NA())", PCT, top=True)
        put(f"O{i}", f"=IFERROR({wfm('overtime_hours')}/{wfm('worked_hours')},NA())", PCT, top=True)
    ws.conditional_formatting.add("K8:O19", FormulaRule(formula=["ISNA(K8)"], font=Font(color="FFFFFF")))
    bar = BarChart()
    bar.add_data(Reference(ws, min_col=11, min_row=7, max_row=19), titles_from_data=True)
    line = LineChart()
    line.add_data(Reference(ws, min_col=12, max_col=13, min_row=7, max_row=19), titles_from_data=True)
    bar.set_categories(Reference(ws, min_col=10, min_row=8, max_row=19))
    bar.series[0].graphicalProperties.solidFill = "3A424D"
    for ser, col, dash in zip(line.series, (BAD, "A9AFB8"), (None, "dash")):
        ser.graphicalProperties.line.solidFill, ser.graphicalProperties.line.width, ser.graphicalProperties.line.dashStyle, ser.smooth = col, 22000, dash, False
    bar += line
    style_chart(bar, "Monthly operating cost", '"$"#,##0')
    ws.add_chart(bar, "J21")
    cov = LineChart()
    cov.add_data(Reference(ws, min_col=14, max_col=15, min_row=7, max_row=19), titles_from_data=True)
    cov.set_categories(Reference(ws, min_col=10, min_row=8, max_row=19))
    for ser, col in zip(cov.series, ("3A424D", "C98500")):
        ser.graphicalProperties.line.solidFill, ser.graphicalProperties.line.width, ser.smooth = col, 22000, False
    style_chart(cov, "Coverage and overtime share", "0%")
    ws.add_chart(cov, "J37")
    ws.freeze_panes = "A6"
    ws.page_setup.orientation, ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = "landscape", 1, 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True


def style_chart(c, title, fmt):
    c.title, c.height, c.width, c.legend.position = title, 7.6, 17, "b"
    c.y_axis.number_format, c.y_axis.delete, c.x_axis.delete, c.x_axis.number_format = fmt, False, False, "mmm yy"
    c.y_axis.majorGridlines.spPr = None


def variance(wb):
    s = Sheet(wb, "Variance", [2, 28, 14, 15, 15, 15, 12, 9, 13, 15, 15, 15, 12])
    ws, put = s.ws, s.put
    s.title("Budget variance by account", "Follows the site, year and month chosen on Summary. Positive variance means spending above budget.")
    s.header(5, ["Account", "Group", "Actual", "Budget", "Variance", "Variance %", "Rank", "Status", "Prior year", "Change", "Change %"])
    fin = lambda m, i, y="sel_year": f'SUMIFS(fin_{m},fin_site_name,sel_crit,fin_fiscal_year,{y},fin_fiscal_month,"<="&sel_month,fin_account_name,$B{i})'
    accounts = scenario.sim.ACCOUNTS
    for i, (_, name, group) in enumerate(accounts, 6):
        put(f"B{i}", name, top=True)
        put(f"C{i}", group, top=True, color=MUTED)
        put(f"D{i}", "=" + fin("actual", i), MONEY, top=True)
        put(f"E{i}", "=" + fin("budget", i), MONEY, top=True)
        put(f"F{i}", f"=D{i}-E{i}", MONEY, top=True, bold=True)
        put(f"G{i}", f"=IFERROR(F{i}/E{i},0)", PCT, top=True)
        put(f"H{i}", f"=SUMPRODUCT(--($F$6:$F$18^2>F{i}^2))+COUNTIF($F$6:F{i},F{i})", "0", top=True)
        put(f"I{i}", f'=IF(ABS(G{i})<0.01,"On plan",IF(F{i}>0,"Over","Under"))', top=True, align="right")
        put(f"J{i}", f"={fin('actual', i, 'sel_year-1')}", MONEY, top=True)
        put(f"K{i}", f"=D{i}-J{i}", MONEY, top=True)
        put(f"L{i}", f'=IFERROR(K{i}/J{i},"n/a")', PCT, top=True, align="right")
    put("B19", "Total", bold=True, fill=PALE)
    for col in "CDEFGHIJKL":
        put(f"{col}19", None, fill=PALE)
    for col in "DEFJK":
        put(f"{col}19", f"=SUM({col}6:{col}18)", MONEY, bold=True, fill=PALE)
    put("G19", "=F19/E19", PCT, bold=True, fill=PALE)
    put("L19", '=IFERROR(K19/J19,"n/a")', PCT, bold=True, fill=PALE, align="right")
    ws.conditional_formatting.add("F6:F18", DataBarRule("min", None, "max", None, color="C98500"))
    ws.conditional_formatting.add("I6:I18", CellIsRule(operator="equal", formula=['"Over"'], font=Font(color=BAD, bold=True)))
    ws.conditional_formatting.add("I6:I18", CellIsRule(operator="equal", formula=['"Under"'], font=Font(color=GOOD, bold=True)))
    ws.freeze_panes = "C6"


def sites(wb):
    s = Sheet(wb, "Sites", [2, 20, 13, 13, 13, 13, 13, 15, 15, 14, 14, 15, 13])
    ws, put = s.ws, s.put
    s.title("Site scorecard", "All sites for the year and month chosen on Summary. Attention rank combines coverage, overtime and response.")
    s.header(5, ["Site", "Coverage", "Overtime %", "Vacancy", "Absence", "Occupancy", "Cost per bed night", "Incidents per 1,000", "Response in target", "Budget variance", "Hours not worked", "Attention rank"])
    per = ',{p}_fiscal_year,sel_year,{p}_fiscal_month,"<="&sel_month)'
    x = lambda p, m, i: f"SUMIFS({p}_{m},{p}_site_name,$B{i}" + per.format(p=p)
    for i, site in enumerate(SITES, 6):
        put(f"B{i}", site, bold=True, top=True)
        cells = {
            "C": (f"={x('wf', 'worked_hours', i)}/{x('wf', 'required_hours', i)}", PCT), "D": (f"={x('wf', 'overtime_hours', i)}/{x('wf', 'worked_hours', i)}", PCT),
            "E": (f"={x('wf', 'vacancy_hours', i)}/{x('wf', 'scheduled_hours', i)}", PCT), "F": (f"={x('wf', 'absence_hours', i)}/{x('wf', 'scheduled_hours', i)}", PCT),
            "G": (f"={x('svc', 'bed_nights', i)}/{x('svc', 'beds_available', i)}", PCT), "H": (f"={x('fin', 'actual', i)}/{x('svc', 'bed_nights', i)}", RATE),
            "I": (f"=1000*{x('svc', 'incidents', i)}/{x('svc', 'bed_nights', i)}", "0.0"), "J": (f"={x('svc', 'within_target', i)}/{x('svc', 'incidents', i)}", PCT),
            "K": (f"={x('fin', 'actual', i)}-{x('fin', 'budget', i)}", MONEY), "L": (f"={x('wf', 'required_hours', i)}-{x('wf', 'worked_hours', i)}", NUM),
            "M": (f"=RANK(C{i},$C$6:$C$11,1)+RANK(D{i},$D$6:$D$11,0)+RANK(J{i},$J$6:$J$11,1)", "0")}
        for col, (formula, fmt) in cells.items():
            put(f"{col}{i}", formula, fmt, top=True)
    red, white = "F2B8B0", "FFFFFF"
    for rng, lo, hi in (("C6:C11", red, white), ("J6:J11", red, white), ("M6:M11", red, white), ("D6:D11", white, red), ("E6:E11", white, red), ("F6:F11", white, red)):
        ws.conditional_formatting.add(rng, ColorScaleRule(start_type="min", start_color=lo, end_type="max", end_color=hi))
    put("B13", "A lower attention rank needs review first. Cedar and Foothills are small sites, so one open post moves their coverage by several points.", color=MUTED)
    ws.freeze_panes = "C6"


def forecast(wb):
    s = Sheet(wb, "Forecast", [2, 12, 15, 15, 15, 15, 15, 15, 15, 15])
    ws, put = s.ws, s.put
    s.title("Full-year outlook, fiscal 2027", "December to March = last year's month x year-to-date growth, by account group. Follows the site chosen on Summary.")
    fin = lambda m, y, g, mm: f'SUMIFS(fin_{m},fin_site_name,sel_crit,fin_fiscal_year,{y},fin_account_group,"{g}",fin_fiscal_month,{mm})'
    put("B4", "Growth on last year, April to November", bold=True)
    put("F4", "Labour", align="right")
    put("G4", f"={fin('actual', 2027, 'Labour', chr(34) + '<=8' + chr(34))}/{fin('actual', 2026, 'Labour', chr(34) + '<=8' + chr(34))}-1", PCT, bold=True)
    put("H4", "Non-labour", align="right")
    put("I4", f"={fin('actual', 2027, 'Non-labour', chr(34) + '<=8' + chr(34))}/{fin('actual', 2026, 'Non-labour', chr(34) + '<=8' + chr(34))}-1", PCT, bold=True)
    s.header(6, ["Month", "Labour last year", "Other last year", "Actual", "Forecast", "Outlook", "Budget", "Outlook less budget", "Cumulative"])
    for i in range(7, 19):
        m = i - 6
        put(f"B{i}", f"=DATE(2026,3+{m},1)", "mmm yy", top=True)
        put(f"C{i}", f"={fin('actual', 2026, 'Labour', m)}", MONEY, top=True, color=MUTED)
        put(f"D{i}", f"={fin('actual', 2026, 'Non-labour', m)}", MONEY, top=True, color=MUTED)
        put(f"E{i}", f"=SUMIFS(fin_actual,fin_site_name,sel_crit,fin_fiscal_year,2027,fin_fiscal_month,{m})" if m <= 8 else None, MONEY, top=True)
        put(f"F{i}", f"=C{i}*(1+$G$4)+D{i}*(1+$I$4)" if m > 8 else None, MONEY, top=True, italic=True)
        put(f"G{i}", f"=E{i}+F{i}", MONEY, top=True, bold=True)
        put(f"H{i}", f"=SUMIFS(fin_budget,fin_site_name,sel_crit,fin_fiscal_year,2027,fin_fiscal_month,{m})", MONEY, top=True)
        put(f"I{i}", f"=G{i}-H{i}", MONEY, top=True)
        put(f"J{i}", f"=SUM($I$7:I{i})", MONEY, top=True)
    put("B19", "Full year", bold=True, fill=PALE)
    for col in "CDEFGHI":
        put(f"{col}19", f"=SUM({col}7:{col}18)", MONEY, bold=True, fill=PALE)
    put("J19", None, fill=PALE)
    put("B21", "Back-test", bold=True, size=12)
    put("B22", "The same method run from November 2025 against known December 2025 to March 2026 results, for the site chosen on Summary.", color=MUTED)
    s.header(23, ["Month", "Actual", "Forecast", "Error"])
    g = lambda grp: f"{fin('actual', 2026, grp, chr(34) + '<=8' + chr(34))}/{fin('actual', 2025, grp, chr(34) + '<=8' + chr(34))}"
    for i in range(24, 28):
        m = i - 15
        put(f"B{i}", f"=DATE(2025,3+{m},1)", "mmm yy", top=True)
        put(f"C{i}", f"=C{m + 6}+D{m + 6}", MONEY, top=True)
        put(f"D{i}", f"={fin('actual', 2025, 'Labour', m)}*{g('Labour')}+{fin('actual', 2025, 'Non-labour', m)}*{g('Non-labour')}", MONEY, top=True)
        put(f"E{i}", f"=D{i}/C{i}-1", PCT, top=True)
    put("B28", "Mean absolute error", bold=True)
    put("E28", "=(ABS(E24)+ABS(E25)+ABS(E26)+ABS(E27))/4", PCT, bold=True)
    ch = BarChart()
    ch.grouping, ch.overlap = "stacked", 100
    ch.add_data(Reference(ws, min_col=5, max_col=6, min_row=6, max_row=18), titles_from_data=True)
    ch.set_categories(Reference(ws, min_col=2, min_row=7, max_row=18))
    ln = LineChart()
    ln.add_data(Reference(ws, min_col=8, min_row=6, max_row=18), titles_from_data=True)
    for ser, col in zip(ch.series, ("3A424D", "A9AFB8")):
        ser.graphicalProperties.solidFill = col
    ln.series[0].graphicalProperties.line.solidFill, ln.series[0].smooth = BAD, False
    ch += ln
    style_chart(ch, "Actual, forecast and budget", '"$"#,##0')
    ws.add_chart(ch, "F21")


def scenarios(wb, groups):
    saved = json.loads((ROOT / "src/scenarios.json").read_text())
    s = Sheet(wb, "Scenario", [2, 40, 15] + [15] * 7, tab="C98500")
    ws, put = s.ws, s.put
    s.title("Staffing and cost scenarios", "Trailing 12 months, December 2025 to November 2026. Edit the yellow column. Results are simulated estimates, not realized savings, and exclude hiring or attendance programme spending.")
    put("B4", "Site", bold=True)
    s.input("C4", "All sites")
    choose(ws, "C4", "=lst_sites", "Pick a site from the list.")
    put("D4", "Saved scenarios describe the whole network. Reduce the staff counts when you pick one site.", color=MUTED)
    ws["B5"].value = '=IF(C4="All sites","*",C4)'
    ws["B5"].font = Font(name="Arial", size=8, color="FFFFFF")
    cols = [L(4 + i) for i in range(1 + len(saved))]
    s.header(6, ["Levers", "Baseline", "Your scenario"] + [x["name"] for x in saved])
    levers = [("Unplanned absence reduced by", "absence", "0%"), ("Vacant hours reduced by", "vacancy", "0%"), ("Relief workers added", "relief", "0"), ("Full-time float staff added", "float_ftes", "0"),
              ("Float hours usefully deployed", "float_use", "0%"), ("Demand growth", "demand", "0%"), ("Wage increase", "wage", "0.0%"), ("Budget change", "budget", "0.0%")]
    yours = {"relief": 6, "vacancy": 0.25, "absence": 0.05}
    row = {}
    for i, (label, key, fmt) in enumerate(levers, 7):
        row[key] = i
        put(f"B{i}", label, top=True)
        put(f"C{i}", None, top=True)
        s.input(f"D{i}", (scenario.LEVERS | yours)[key], fmt)
        for c, x in zip(cols[1:], saved):
            put(f"{c}{i}", (scenario.LEVERS | x["levers"])[key], fmt, top=True, align="right")
    for key, hi in (("absence", 1), ("vacancy", 1), ("float_use", 1), ("relief", 60), ("float_ftes", 40), ("demand", 0.5), ("wage", 0.2)):
        dv = DataValidation(type="decimal", operator="between", formula1="0", formula2=str(hi), showErrorMessage=True, error=f"Enter a value from 0 to {hi}.")
        ws.add_data_validation(dv)
        dv.add(f"D{row[key]}")

    out0, calc0 = 17, 36   # results sit above the working so readers see them first
    base = {}

    def block(start, name, test):
        """Baseline inputs in column C and the calculation in each scenario column."""
        put(f"B{start}", name, bold=True, fill=PALE)
        for c in ["C", *cols]:
            put(f"{c}{start}", None, fill=PALE)
        r, i = {}, start + 1
        src = lambda m: f'=SUMIFS(wf_{m},wf_site_name,$B$5,wf_month_start,">="&t12_start,wf_month_start,"<="&t12_end,wf_department_name,"{test}")'
        for key, m in [("required", "required_hours"), ("worked", "worked_hours"), ("scheduled", "scheduled_hours"), ("absence", "absence_hours"), ("vacancy", "vacancy_hours"), ("vacation", "vacation_hours"),
                       ("h_regular", "regular_hours"), ("h_relief", "relief_hours"), ("h_overtime", "overtime_hours"), ("h_agency", "agency_hours"), ("h_unfilled", "unfilled_hours"),
                       ("c_regular", "regular_cost"), ("c_leave", "leave_cost"), ("c_relief", "relief_cost"), ("c_overtime", "overtime_cost"), ("c_premium", "premium_cost"), ("c_benefits", "benefits_cost")]:
            put(f"B{i}", m.replace("_", " ").capitalize(), color=MUTED)
            put(f"C{i}", src(m), MONEY if key[:2] == "c_" else NUM)
            r[key], i = f"$C${i}", i + 1
        front = name.startswith("Frontline")
        extra = {"relief_staff": (f"=SUMIFS(rel_{'frontline' if front else 'supervisors'},rel_site,$B$5)", "0"),
                 "u_regular": (f"={r['c_regular']}*(1+load_regular)/{r['h_regular']}", RATE), "u_relief": (f"=IFERROR({r['c_relief']}*(1+load_relief)/{r['h_relief']},0)", RATE),
                 "u_overtime": (f"=IFERROR({r['c_overtime']}*(1+load_overtime)/{r['h_overtime']},0)", RATE),
                 "gap": (f"={r['h_relief']}+{r['h_overtime']}+{r['h_agency']}+{r['h_unfilled']}", NUM), "leave_share": (f"=({r['absence']}+{r['vacation']})/({r['scheduled']}-{r['vacancy']})", PCT)}
        for key, (formula, fmt) in extra.items():
            put(f"B{i}", {"relief_staff": "Relief workers today", "u_regular": "Loaded regular rate", "u_relief": "Loaded relief rate", "u_overtime": "Loaded overtime rate", "gap": "Hours needing cover", "leave_share": "Leave share of staffed hours"}[key], color=MUTED)
            put(f"C{i}", formula, fmt)
            r[key], i = f"$C${i}", i + 1
        q = {}
        steps = ["Hours needing cover, factor", "Relief hours", "Overtime before added staff", "Agency before added staff", "Unfilled before added staff", "Hours taken by added relief", "Hours taken by float staff",
                 "Remaining share", "Overtime hours", "Agency hours", "Unfilled hours", "Required hours", "Staffing cost change", "Payroll subject to wage change"]
        for k, label in enumerate(steps):
            put(f"B{i + k}", label)
        for c in cols:
            lv = {k: f"{c}${n}" for k, n in row.items()}
            a = [f"{c}{i + k}" for k in range(len(steps))]
            dem = f"+{lv['demand']}*surge_per_demand*{r['required']}" if front else ""
            fl = f"{lv['float_ftes']}*fte_hours" if front else "0"
            formulas = [
                f"=1+(-{lv['absence']}*{r['absence']}-{lv['vacancy']}*{r['vacancy']}*(1-{r['leave_share']}){dem})/{r['gap']}",
                f"={r['h_relief']}*{a[0]}+{a[5]}", f"={r['h_overtime']}*{a[0]}", f"={r['h_agency']}*{a[0]}", f"={r['h_unfilled']}*{a[0]}",
                f"=MIN({lv['relief']}*{r['h_relief']}/{r['relief_staff']},SUM({a[2]}:{a[4]}))" if front else "=0",
                f"=MIN({fl}*fte_available*{lv['float_use']},SUM({a[2]}:{a[4]})-{a[5]})", f"=1-({a[5]}+{a[6]})/SUM({a[2]}:{a[4]})",
                f"={a[2]}*{a[7]}", f"={a[3]}*{a[7]}", f"={a[4]}*{a[7]}", f"={r['required']}{dem}",
                f"=({a[1]}-{r['h_relief']})*{r['u_relief']}+({a[8]}-{r['h_overtime']})*{r['u_overtime']}+({a[9]}-{r['h_agency']})*agency_rate+({lv['vacancy']}*{r['vacancy']}+{fl})*{r['u_regular']}",
                f"={r['c_regular']}+{r['c_leave']}+{r['c_relief']}+{r['c_overtime']}+{r['c_premium']}+{r['c_benefits']}+{a[12]}-({a[9]}-{r['h_agency']})*agency_rate"]
            for ref, formula, fmt in zip(a, formulas, ["0.000"] + [NUM] * 6 + ["0.000"] + [NUM] * 4 + [MONEY] * 2):
                put(ref, formula, fmt)
            q[c] = a
        base[name] = r
        return q, i + len(steps) + 1

    put(f"B{calc0 - 1}", "Working", bold=True, size=12)
    fr, nxt = block(calc0, "Frontline posts (client services, food and facilities)", "<>Shift supervision")
    su, nxt = block(nxt, "Supervisor posts (relief and float staff cannot cover these)", "Shift supervision")
    put(f"B{nxt}", "Site totals", bold=True, fill=PALE)
    dates = lambda p: f'{p}_month_start,">="&t12_start,{p}_month_start,"<="&t12_end'
    tot = {}
    for k, (key, label, formula, fmt) in enumerate([
            ("actual", "Operating cost", f"=SUMIFS(fin_actual,fin_site_name,$B$5,{dates('fin')})", MONEY), ("budget", "Budget", f"=SUMIFS(fin_budget,fin_site_name,$B$5,{dates('fin')})", MONEY),
            ("variable", "Food and supplies", f'=SUMIFS(fin_actual,fin_site_name,$B$5,{dates("fin")},fin_account_name,"Food")+SUMIFS(fin_actual,fin_site_name,$B$5,{dates("fin")},fin_account_name,"Supplies and laundry")', MONEY),
            ("nights", "Bed nights", f"=SUMIFS(svc_bed_nights,svc_site_name,$B$5,{dates('svc')})", NUM), ("beds", "Beds available", f"=SUMIFS(svc_beds_available,svc_site_name,$B$5,{dates('svc')})", NUM)], nxt + 1):
        put(f"B{k}", label, color=MUTED)
        put(f"C{k}", formula, fmt)
        tot[key] = f"$C${k}"
    F, S = list(base.values())
    lost = "+".join(f"{g['required']}-{g['worked']}-{g['h_unfilled']}" for g in (F, S))
    put(f"B{out0 - 1}", "Results", bold=True, size=12)
    o = {k: out0 + n for n, k in enumerate(["staffing", "volume", "wages", "cost", "change", "change_pct", "budget", "variance", "coverage", "overtime", "ot_change", "unfilled", "nights", "cost_night", "break_even"])}
    labels = ["Staffing cost change", "Food and supplies change", "Wage change", "Annual operating cost", "Change in annual cost", "Change %", "Budget", "Cost less budget", "Staffing coverage", "Overtime hours", "Overtime change %", "Unfilled hours", "Bed nights", "Cost per bed night", "Float use needed to beat overtime"]
    for (key, n), label in zip(o.items(), labels):
        strong = key in ("change", "coverage", "overtime")
        put(f"B{n}", label, top=True, bold=strong)
        c_base = {"cost": f"={tot['actual']}", "budget": f"={tot['budget']}", "variance": f"=C{o['cost']}-C{o['budget']}", "coverage": f"=({F['worked']}+{S['worked']})/({F['required']}+{S['required']})",
                  "overtime": f"={F['h_overtime']}+{S['h_overtime']}", "unfilled": f"={F['h_unfilled']}+{S['h_unfilled']}", "nights": f"={tot['nights']}", "cost_night": f"=C{o['cost']}/C{o['nights']}",
                  "break_even": f"={F['u_regular']}/(fte_available*{F['u_overtime']})"}
        fmt = {"change_pct": "0.00%", "coverage": PCT, "ot_change": PCT, "cost_night": RATE, "break_even": PCT, "overtime": NUM, "unfilled": NUM, "nights": NUM}.get(key, MONEY)
        put(f"C{n}", c_base.get(key), fmt, top=True, bold=strong)
        for c in cols:
            f, u = fr[c], su[c]
            formula = {"staffing": f"={f[12]}+{u[12]}", "volume": f"=({c}{o['nights']}/{tot['nights']}-1)*{tot['variable']}", "wages": f"={c}{row['wage']}*({f[13]}+{u[13]})",
                       "cost": f"={tot['actual']}+{c}{o['change']}", "change": f"=SUM({c}{o['staffing']}:{c}{o['wages']})", "change_pct": f"={c}{o['change']}/{tot['actual']}",
                       "budget": f"={tot['budget']}*(1+{c}{row['budget']})", "variance": f"={c}{o['cost']}-{c}{o['budget']}",
                       "coverage": f"=({f[11]}+{u[11]}-{f[10]}-{u[10]}-({lost}))/({f[11]}+{u[11]})", "overtime": f"={f[8]}+{u[8]}", "ot_change": f"={c}{o['overtime']}/$C{o['overtime']}-1",
                       "unfilled": f"={f[10]}+{u[10]}", "nights": f"=MIN({tot['nights']}*(1+{c}{row['demand']}),{tot['beds']})", "cost_night": f"={c}{o['cost']}/{c}{o['nights']}", "break_even": f"=$C{n}"}[key]
            put(f"{c}{n}", formula, fmt, top=True, bold=strong)
    ws.conditional_formatting.add(f"D{o['change']}:J{o['change_pct']}", CellIsRule(operator="greaterThan", formula=["0"], font=Font(color=BAD)))
    ws.conditional_formatting.add(f"D{o['change']}:J{o['change_pct']}", CellIsRule(operator="lessThan", formula=["0"], font=Font(color=GOOD)))
    ws.freeze_panes = "D7"


def pivot(ws, wb, anchor, source, df, row_field, col_field, value, caption, name, cache_id):
    """Write a native PivotTable with its cache and the matching cell values."""
    fields = list(df.columns)
    rows, cols = sorted(df[row_field].unique()), sorted(df[col_field].unique())
    esc = lambda x: str(x).replace("&", "&amp;")
    shared, recs = {row_field: rows, col_field: cols}, []
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    cf = ""
    for f in fields:
        if f in shared:
            tag = "n" if f == "fiscal_year" else "s"
            attr = 'containsSemiMixedTypes="0" containsString="0" containsNumber="1" containsInteger="1" minValue="2025" maxValue="2027"' if tag == "n" else ""
            cf += f'<cacheField name="{f}" numFmtId="0"><sharedItems {attr} count="{len(shared[f])}">' + "".join(f'<{tag} v="{esc(x)}"/>' for x in shared[f]) + "</sharedItems></cacheField>"
        elif df[f].dtype.kind in "if":
            blank = 'containsBlank="1"' if df[f].isna().any() else 'containsSemiMixedTypes="0"'
            cf += f'<cacheField name="{f}" numFmtId="0"><sharedItems {blank} containsString="0" containsNumber="1"/></cacheField>'
        else:
            shared[f] = sorted(df[f].unique())
            cf += f'<cacheField name="{f}" numFmtId="0"><sharedItems count="{len(shared[f])}">' + "".join(f'<s v="{esc(x)}"/>' for x in shared[f]) + "</sharedItems></cacheField>"
    pos = {f: {v: i for i, v in enumerate(vs)} for f, vs in shared.items()}
    for r in df.itertuples(index=False):
        recs.append("<r>" + "".join(f'<x v="{pos[f][v]}"/>' if f in pos else ("<m/>" if pd.isna(v) else f'<n v="{v}"/>') for f, v in zip(fields, r)) + "</r>")
    cache = CacheDefinition.from_tree(fromstring(
        f'<pivotCacheDefinition {ns} refreshOnLoad="1" refreshedBy="workbook.py" createdVersion="6" refreshedVersion="6" minRefreshableVersion="3" recordCount="{len(df)}">'
        f'<cacheSource type="worksheet"><worksheetSource ref="A1:{L(len(fields))}{len(df) + 1}" sheet="{source}"/></cacheSource><cacheFields count="{len(fields)}">{cf}</cacheFields></pivotCacheDefinition>'))
    cache.records = RecordList.from_tree(fromstring(f'<pivotCacheRecords {ns} count="{len(recs)}">' + "".join(recs) + "</pivotCacheRecords>"))
    c0, r0 = ws[anchor].column, ws[anchor].row
    end = f"{L(c0 + len(cols) + 1)}{r0 + len(rows) + 2}"
    items = lambda n: f'<items count="{n + 1}">' + "".join(f'<item x="{i}"/>' for i in range(n)) + '<item t="default"/></items>'
    pf = "".join('<pivotField axis="axisRow" showAll="0">' + items(len(rows)) + "</pivotField>" if f == row_field else '<pivotField axis="axisCol" showAll="0">' + items(len(cols)) + "</pivotField>" if f == col_field
                 else '<pivotField dataField="1" showAll="0"/>' if f == value else '<pivotField showAll="0"/>' for f in fields)
    axis = lambda n: '<i><x/></i>' + "".join(f'<i><x v="{i}"/></i>' for i in range(1, n)) + '<i t="grand"><x/></i>'
    table = TableDefinition.from_tree(fromstring(
        f'<pivotTableDefinition {ns} name="{name}" cacheId="{cache_id}" applyNumberFormats="0" applyBorderFormats="0" applyFontFormats="0" applyPatternFormats="0" applyAlignmentFormats="0" applyWidthHeightFormats="1" '
        f'dataCaption="Values" updatedVersion="6" minRefreshableVersion="3" useAutoFormatting="1" itemPrintTitles="1" createdVersion="6" indent="0" outline="1" outlineData="1" multipleFieldFilters="0">'
        f'<location ref="{anchor}:{end}" firstHeaderRow="1" firstDataRow="2" firstDataCol="1"/><pivotFields count="{len(fields)}">{pf}</pivotFields>'
        f'<rowFields count="1"><field x="{fields.index(row_field)}"/></rowFields><rowItems count="{len(rows) + 1}">{axis(len(rows))}</rowItems>'
        f'<colFields count="1"><field x="{fields.index(col_field)}"/></colFields><colItems count="{len(cols) + 1}">{axis(len(cols))}</colItems>'
        f'<dataFields count="1"><dataField name="{caption}" fld="{fields.index(value)}" baseField="0" baseItem="0" numFmtId="3"/></dataFields>'
        f'<pivotTableStyleInfo name="PivotStyleLight1" showRowHeaders="1" showColHeaders="1" showRowStripes="0" showColStripes="0" showLastColumn="1"/></pivotTableDefinition>'))
    table.cache = cache
    ws.add_pivot(table)
    data = df.pivot_table(index=row_field, columns=col_field, values=value, aggfunc="sum", margins=True, margins_name="Grand Total")
    ws.cell(r0, c0, caption)
    ws.cell(r0, c0 + 1, "Column Labels")
    ws.cell(r0 + 1, c0, "Row Labels")
    for j, c in enumerate(data.columns, 1):
        ws.cell(r0 + 1, c0 + j, c)
    for i, (k, r) in enumerate(data.iterrows(), 2):
        ws.cell(r0 + i, c0, k)
        for j, v in enumerate(r, 1):
            ws.cell(r0 + i, c0 + j, round(float(v), 2)).number_format = "#,##0"


def reconciliation(wb, con):
    s = Sheet(wb, "Reconciliation", [2, 46, 20, 20, 14, 12, 52])
    ws, put = s.ws, s.put
    s.title("Reconciliation to SQL", "Control totals come from the fact tables. Workbook totals are live formulas on the data sheets.")
    s.header(4, ["Control", "SQL control total", "Workbook total", "Difference", "Result", "SQL source"])
    q = lambda sql: con.execute(sql).fetchone()[0]
    checks = [("Required hours", "=SUM(wf_required_hours)", "SELECT SUM(required_hours) FROM fact_shift"), ("Worked hours", "=SUM(wf_worked_hours)", "SELECT SUM(worked_hours) FROM fact_shift"),
              ("Overtime hours", "=SUM(wf_overtime_hours)", "SELECT SUM(worked_hours) FROM fact_shift WHERE coverage_source = 'OVERTIME'"),
              ("Unfilled hours", "=SUM(wf_unfilled_hours)", "SELECT SUM(required_hours) FROM fact_shift WHERE worked_hours = 0"),
              ("Shift labour cost", "=SUM(wf_regular_cost,wf_leave_cost,wf_relief_cost,wf_overtime_cost,wf_agency_cost,wf_premium_cost,wf_benefits_cost)", "SELECT SUM(regular_cost + leave_cost + relief_cost + overtime_cost + agency_cost + premium_cost + benefits_cost) FROM fact_shift"),
              ("Ledger labour cost, same total as shifts", '=SUMIFS(fin_actual,fin_account_group,"Labour")', "SELECT SUM(regular_cost + leave_cost + relief_cost + overtime_cost + agency_cost + premium_cost + benefits_cost) FROM fact_shift"),
              ("Ledger actuals, all accounts", "=SUM(fin_actual)", "SELECT SUM(amount) FROM fact_ledger"), ("Budget, all fiscal years", "=SUM(fin_budget)", "SELECT SUM(amount) FROM fact_budget"),
              ("Bed nights", "=SUM(svc_bed_nights)", "SELECT SUM(bed_nights) FROM fact_daily_service"), ("Incidents", "=SUM(svc_incidents)", "SELECT COUNT(*) FROM fact_incident"),
              ("Incidents answered within target", "=SUM(svc_within_target)", "SELECT SUM(response_minutes <= target_minutes) FROM fact_incident"),
              ("Hour identity: regular + relief + overtime + agency = worked", "=SUM(wf_regular_hours,wf_relief_hours,wf_overtime_hours,wf_agency_hours)", "SELECT SUM(worked_hours) FROM fact_shift")]
    for i, (label, formula, sql) in enumerate(checks, 5):
        put(f"B{i}", label, top=True)
        put(f"C{i}", round(q(sql), 2), "#,##0.00", top=True)
        put(f"D{i}", formula, "#,##0.00", top=True)
        put(f"E{i}", f"=ROUND(D{i}-C{i},2)", "0.00", top=True)
        put(f"F{i}", f'=IF(ABS(E{i})<0.05,"Pass","Check")', top=True, bold=True, align="right")
        put(f"G{i}", sql, top=True, color=MUTED, size=8, wrap=True)
        ws.row_dimensions[i].height = 26
    n = 5 + len(checks)
    put(f"B{n + 1}", f'=COUNTIF(F5:F{n - 1},"Pass")&" of {len(checks)} controls pass"', bold=True, size=12)
    ws.conditional_formatting.add(f"F5:F{n}", CellIsRule(operator="equal", formula=['"Pass"'], font=Font(color=GOOD, bold=True)))
    ws.conditional_formatting.add(f"F5:F{n}", CellIsRule(operator="equal", formula=['"Check"'], font=Font(color=BAD, bold=True)))


def lists(wb, con, groups):
    ws = wb.create_sheet("Lists")
    ws.sheet_properties.tabColor = "A9AFB8"
    name = lambda n, ref: wb.defined_names.__setitem__(n, DefinedName(n, attr_text=f"Lists!{ref}"))
    ws["A1"], ws["C1"], ws["D1"], ws["F1"], ws["G1"], ws["H1"], ws["J1"], ws["K1"] = "Site choices", "KPI", "Target", "Relief staff by site", "Frontline", "Supervisors", "Parameter", "Value"
    for i, x in enumerate(["All sites"] + SITES, 2):
        ws[f"A{i}"] = x
    name("lst_sites", "$A$2:$A$8")
    targets = con.execute("SELECT kpi_id, target_value FROM dim_kpi_target").fetchall()
    for i, (k, v) in enumerate(targets, 2):
        ws[f"C{i}"], ws[f"D{i}"] = k, v
    name("tgt_id", f"$C$2:$C${len(targets) + 1}")
    name("tgt_value", f"$D$2:$D${len(targets) + 1}")
    for i, (sid, site) in enumerate(con.execute("SELECT site_id, site_name FROM dim_site ORDER BY site_id").fetchall(), 2):
        ws[f"F{i}"], ws[f"G{i}"], ws[f"H{i}"] = site, int(groups.loc[(sid, "frontline"), "relief_staff"]), int(groups.loc[(sid, "supervisors"), "relief_staff"])
    for n, col in (("rel_site", "F"), ("rel_frontline", "G"), ("rel_supervisors", "H")):
        name(n, f"${col}$2:${col}$7")
    load = scenario.sim.A["loading"]
    params = [("sel_crit", '=IF(sel_site="All sites","*",sel_site)'), ("sel_month", "=IF(sel_year=2027,MIN(Summary!G4,8),Summary!G4)"), ("t12_start", date(2025, 12, 1)), ("t12_end", date(2026, 11, 30)),
              ("load_regular", load["regular"]), ("load_relief", load["relief"]), ("load_overtime", load["overtime"]), ("agency_rate", scenario.sim.A["agency_rate_per_hour"]),
              ("fte_hours", scenario.FTE_HOURS), ("fte_available", scenario.FTE_AVAILABLE), ("surge_per_demand", scenario.SURGE_PER_DEMAND)]
    for i, (k, v) in enumerate(params, 2):
        ws[f"J{i}"], ws[f"K{i}"] = k, v
        if isinstance(v, date):
            ws[f"K{i}"].number_format = "yyyy-mm-dd"
        name(k, f"$K${i}")
    for c in ws[1]:
        c.font = Font(name="Arial", size=9, bold=True)
    for col in "ACFJ":
        ws.column_dimensions[col].width = 24


def guide(wb):
    s = Sheet(wb, "Guide", [2, 26, 96])
    s.title("How to read this workbook", "Independent portfolio project by Abansam Mammarappalli. Synthetic data only.")
    rows = [("Summary", "Pick a site, fiscal year and month. KPIs, monthly trend and the largest variances update."), ("Variance", "Every account against budget and last year, ranked by size."),
            ("Sites", "Six sites side by side with a combined attention rank."), ("Forecast", "Outlook to March 2027 with a back-test of the method."),
            ("Scenario", "Edit the yellow column to test staffing, demand, wage and budget changes. Six saved scenarios sit beside it. All working is visible below the results."),
            ("Pivots", "Two native PivotTables on the data sheets. Use Data > Refresh All after changing data."), ("Reconciliation", "Twelve control totals compared with the SQL database."),
            ("Data sheets", "Monthly extracts from the SQL views v_workforce_month and v_finance_month. Named ranges start with wf_, fin_ and svc_."),
            ("Fiscal year", "April to March. Fiscal 2027 runs from April 2026 to March 2027. Actuals end 30 November 2026."),
            ("Coverage", "Worked hours divided by required hours. A post is one person needed for one 12-hour shift."), ("Overtime share", "Overtime hours divided by all worked hours."),
            ("Unplanned absence", "Sick, personal and injury hours divided by scheduled hours. Vacation is excluded."), ("Cost per bed night", "Total operating cost divided by occupied bed nights."),
            ("Signs", "Cost variances are actual less budget, so positive means over budget."), ("Limits", "Patterns come from documented simulator assumptions. They show the method and say nothing about any real shelter.")]
    for i, (a, b) in enumerate(rows, 4):
        s.put(f"B{i}", a, bold=True, top=True, wrap=True)
        s.put(f"C{i}", b, top=True, wrap=True)
        s.ws.row_dimensions[i].height = 30


def cache_values(path):
    """Store IronCalc results beside each formula without touching charts or pivots."""
    m = ironcalc.load_from_xlsx(str(path))
    m.evaluate()
    names = load_workbook(path, read_only=True).sheetnames
    tmp, errors = path.with_suffix(".tmp"), []
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item)
            hit = re.fullmatch(r"xl/worksheets/sheet(\d+)\.xml", item.filename)
            if hit:
                idx = int(hit[1]) - 1

                def fill(c):
                    attrs, ref, formula = c[1], re.search(r'r="([A-Z]+)(\d+)"', c[1]), c[2]
                    v = m.get_cell_value(idx, int(ref[2]), ironcalc.column_number_from_name(ref[1]))
                    attrs = re.sub(r'\s+t="\w+"', "", attrs)
                    if isinstance(v, bool):
                        return f'<c{attrs} t="b"><f>{formula}</f><v>{int(v)}</v></c>'
                    if isinstance(v, (int, float)):
                        return f"<c{attrs}><f>{formula}</f><v>{v!r}</v></c>"
                    v = "" if v is None else str(v)
                    if v.startswith("#"):
                        errors.append((names[idx], ref[1] + ref[2], v))
                        return f'<c{attrs} t="e"><f>{formula}</f><v>{v}</v></c>'
                    return f'<c{attrs} t="str"><f>{formula}</f><v>{v.replace("&", "&amp;").replace("<", "&lt;")}</v></c>'
                data = re.sub(r"<c((?:\s+\w+=\"[^\"]*\")+)><f>(.*?)</f><v\s*(?:/>|></v>)</c>", fill, data.decode(), flags=re.S).encode()
            # Two openpyxl habits that the Open XML SDK validator rejects.
            if item.filename.startswith("xl/pivotTables/pivotTable"):
                data = re.sub(rb'\s+\w+:id="[^"]*"', b"", data)
            if item.filename == "xl/styles.xml":
                order = ["b", "i", "sz", "color", "name", "family", "scheme"]
                tag = lambda x: order.index(re.match(r"<(\w+)", x)[1])
                data = re.sub(r"(<font>)(.*?)(</font>)", lambda f: f[1] + "".join(sorted(re.findall(r"<\w+[^>]*/>", f[2]), key=tag)) + f[3], data.decode(), flags=re.S).encode()
            zout.writestr(item, data)
    shutil.move(tmp, path)
    return errors


def build():
    con = sqlite3.connect(DB)
    wf, fin, svc = frames(con)
    groups, _ = scenario.baseline(con)
    wb = Workbook()
    wb.remove(wb.active)
    summary(wb)
    variance(wb)
    sites(wb)
    forecast(wb)
    scenarios(wb, groups)
    pv = Sheet(wb, "Pivots", [2, 28, 14, 14, 14, 14, 4, 24, 14, 14, 14, 14])
    pv.title("PivotTables", "Click inside a table to rearrange fields in Excel. Fiscal 2027 holds eight months of actuals.")
    pivot_fin = fin.assign(month_start=[str(d) for d in fin.month_start])
    pivot_wf = wf.assign(month_start=[str(d) for d in wf.month_start])
    pivot(pv.ws, wb, "B5", "Data_Finance", pivot_fin, "account_name", "fiscal_year", "actual", "Actual cost", "AccountPivot", 101)
    pivot(pv.ws, wb, "H5", "Data_Workforce", pivot_wf, "site_name", "fiscal_year", "overtime_cost", "Overtime cost by site", "OvertimePivot", 102)
    reconciliation(wb, con)
    guide(wb)
    data_sheet(wb, "Data_Workforce", wf.assign(month_start=wf.month_start), "wf")
    data_sheet(wb, "Data_Finance", fin, "fin")
    data_sheet(wb, "Data_Service", svc, "svc")
    lists(wb, con, groups)
    wb.properties.creator, wb.properties.title = "Abansam Mammarappalli", "Operations management workbook (synthetic data)"
    wb.calculation.fullCalcOnLoad = True
    wb.save(OUT)
    return cache_values(OUT)


if __name__ == "__main__":
    errs = build()
    # #N/A is expected only for months without actuals, where it keeps the chart line from falling to zero.
    bad = [e for e in errs if not (e[0] == "Summary" and e[2] == "#N/A")]
    print(f"{OUT.name}: {OUT.stat().st_size / 1e6:.1f} MB, {len(errs)} intentional #N/A chart gaps, {len(bad)} errors {bad[:8]}")
