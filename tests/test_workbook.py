"""Recalculate the workbook with IronCalc and compare it with SQL and the Python scenario model."""
import json
import sqlite3

import ironcalc
import openpyxl
import pandas as pd
import pytest

import scenario
from database import DB, ROOT

XLSX = ROOT / "excel/Operations_Management_Workbook.xlsx"


@pytest.fixture(scope="module")
def names():
    return openpyxl.load_workbook(XLSX, read_only=True).sheetnames


@pytest.fixture()
def model():
    m = ironcalc.load_from_xlsx(str(XLSX))
    m.evaluate()
    return m


def position(ref):
    col, row = openpyxl.utils.cell.coordinate_from_string(ref)
    return row, openpyxl.utils.column_index_from_string(col)


def cell(m, names, sheet, ref):
    return m.get_cell_value(names.index(sheet), *position(ref))


def choose(m, names, sheet, ref, value):
    m.set_user_input(names.index(sheet), *position(ref), str(value))
    m.evaluate()


def test_every_control_total_passes(model, names):
    assert [cell(model, names, "Reconciliation", f"F{i}") for i in range(5, 17)] == ["Pass"] * 12


@pytest.mark.parametrize("site,year,month", [("All sites", 2027, 8), ("Northgate", 2027, 8), ("Foothills", 2026, 12), ("Cedar", 2025, 5)])
def test_summary_matches_sql_for_any_selection(model, names, site, year, month):
    for ref, v in (("C4", site), ("E4", year), ("G4", month)):
        choose(model, names, "Summary", ref, v)
    con = sqlite3.connect(DB)
    where, args = "fiscal_year = ? AND fiscal_month <= ?" + ("" if site == "All sites" else " AND site_name = ?"), [year, month] + ([] if site == "All sites" else [site])
    cost, budget = con.execute(f"SELECT SUM(actual), SUM(budget) FROM v_finance_month JOIN dim_site USING (site_id) WHERE {where}", args).fetchone()
    cov, ot = con.execute(f"SELECT SUM(worked_hours) / SUM(required_hours), SUM(overtime_hours) / SUM(worked_hours) FROM v_workforce_month JOIN dim_site USING (site_id) WHERE {where}", args).fetchone()
    got = [cell(model, names, "Summary", r) for r in ("C8", "D8", "C10", "C11")]
    assert got == pytest.approx([cost, budget, cov, ot], rel=1e-9)
    assert cell(model, names, "Variance", "D19") == pytest.approx(cost)
    assert sorted(cell(model, names, "Variance", f"H{i}") for i in range(6, 19)) == list(range(1, 14))


@pytest.mark.parametrize("site_id,site", [(None, "All sites"), ("S03", "Northgate")])
def test_scenario_sheet_matches_python(model, names, site_id, site):
    choose(model, names, "Scenario", "C4", site)
    groups = scenario.select(*scenario.baseline(sqlite3.connect(DB)), site_id)
    for col, s in zip("EFGHIJ", json.loads((ROOT / "src/scenarios.json").read_text())):
        r = scenario.evaluate(*groups, **s["levers"])
        got = [cell(model, names, "Scenario", f"{col}{i}") for i in (20, 21, 24, 25, 26, 28, 30)]
        assert got == pytest.approx([r[k] for k in ("cost", "change", "variance", "coverage", "overtime_hours", "unfilled_hours", "cost_per_night")], rel=1e-9), s["name"]


def test_forecast_matches_sql(model, names):
    sql = pd.read_csv(ROOT / "sql/results/full_year_forecast.csv")
    assert [cell(model, names, "Forecast", f"F{i}") for i in range(15, 19)] == pytest.approx(list(sql[sql.fiscal_year == 2027].forecast), abs=1)


def test_pivots_and_cached_values_ship_in_the_file():
    wb = openpyxl.load_workbook(XLSX, data_only=True)
    assert [p.name for p in wb["Pivots"]._pivots] == ["AccountPivot", "OvertimePivot"]
    assert wb["Summary"]["C8"].value > 1e7
    errors = [(ws.title, c.coordinate, c.value) for ws in wb for row in ws.iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("#")]
    assert not [e for e in errors if e[0] != "Summary" or e[2] != "#N/A"]  # Summary uses #N/A so chart lines stop at the last actual
