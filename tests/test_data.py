"""Published data must be reproducible, internally consistent and identical across reporting routes."""
import io
import re

import pandas as pd
import pytest

import reconcile
import scenario
import simulate
from database import ROOT, queries


def test_same_seed_rebuilds_the_published_files():
    for name, df in simulate.build().items():
        buffer = io.StringIO()
        df.to_csv(buffer, index=False, lineterminator="\n")
        assert buffer.getvalue() == (ROOT / f"data/{name}.csv").read_text(), name


@pytest.fixture(scope="module")
def routes():
    return reconcile.compare()


def test_csv_sql_dashboard_and_excel_agree(routes):
    assert (reconcile.spread(routes) < 1e-6).all(), routes
    assert routes[["Raw CSV", "SQL", "Dashboard"]].notna().all().all()


def test_rules_across_tables():
    assert not {rule: n for rule, n in reconcile.sql_checks().items() if n}


def test_every_named_query_has_a_saved_result():
    assert set(queries()) == {p.stem for p in (ROOT / "sql/results").glob("*.csv")}


def test_no_names_or_free_text_are_published():
    employee = pd.read_csv(ROOT / "data/dim_employee.csv")
    incident = pd.read_csv(ROOT / "data/fact_incident.csv", nrows=5)
    assert not [c for c in [*employee, *incident] if re.search("name|email|phone|birth|note|description|client", c)]
    assert employee.employee_id.str.fullmatch(r"E\d{4}").all()


def test_backtest_covers_the_recommended_plan():
    v = pd.read_csv(ROOT / "documentation/scenario_validation.csv").set_index("case")
    assert set(v.index) == set(scenario.CASES)
    assert v.within_interval.all()


def test_documents_quote_current_results():
    text = (ROOT / "documentation/scenario-model.md").read_text() + (ROOT / "README.md").read_text()
    ytd = reconcile.from_sql()
    for figure in (f"{scenario.evaluate(*scenario.select(*scenario.baseline(reconcile.sqlite3.connect(reconcile.DB))), relief=12, vacancy=0.4, absence=0.1)['change']:,.0f}",
                   f"{(ytd['cost'] - ytd['budget']) / -1000:.0f}K", f"{ytd['unworked_value'] / 1000:.0f}K", f"{ytd['coverage']:.1%}", f"{ytd['required'] - ytd['worked']:,.0f}"):
        assert figure in text, figure
