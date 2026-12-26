"""Compare the dashboard's JavaScript with SQL and Python, then drive the page in a real browser."""
import json
import sqlite3
import subprocess

import pytest
from playwright.sync_api import sync_playwright

import export
import report
import scenario
from database import DB, ROOT

SITES = ["S01", "S02", "S03", "S04", "S05", "S06"]


def node(code):
    out = subprocess.run(["node", "-e", f"const M=require('./docs/model.js');console.log(JSON.stringify({code}))"], cwd=ROOT, capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


@pytest.mark.parametrize("period,where", [("ytd", "fiscal_year = 2027"), ("latest", "month_start = '2026-11-01'"), ("fy26", "fiscal_year = 2026"), ("t12", "month_start BETWEEN '2025-12-01' AND '2026-11-01'")])
@pytest.mark.parametrize("site,shift,dept", [(None, None, None), (4, 1, None), (2, None, 1)])
def test_filters_match_sql(period, where, site, shift, dept):
    f = f"{{months:M.PERIODS.find(p=>p.id==='{period}').months,site:{json.dumps(site)},shift:{json.dumps(shift)},dept:{json.dumps(dept)}}}"
    got = node(f"(()=>{{const w=M.workforce({f}),a=M.finance({f}),s=M.service({f});return [w.required_hours,w.worked_hours,w.overtime_hours,w.overtime_cost,w.unworked_value,a.actual,a.budget,s.nights]}})()")
    con, at = sqlite3.connect(DB), "" if site is None else f" AND site_id = '{SITES[site]}'"
    more = ("" if shift is None else f" AND shift_code = '{'DN'[shift]}'") + ("" if dept is None else f" AND department_id = '{['SUP', 'CLS', 'FAC'][dept]}'")
    want = con.execute(f"SELECT SUM(required_hours), SUM(worked_hours), SUM(overtime_hours), SUM(overtime_cost), SUM(unworked_value) FROM v_workforce_month WHERE {where}{at}{more}").fetchone()
    want += con.execute(f"SELECT SUM(actual), SUM(budget) FROM v_finance_month WHERE {where}{at} AND is_actual = 1").fetchone()
    want += con.execute(f"SELECT SUM(bed_nights) FROM fact_daily_service JOIN dim_date ON date_key = service_date WHERE {where}{at}").fetchone()
    assert got == pytest.approx(want, rel=1e-6)


@pytest.mark.parametrize("site", [None, 2])
def test_scenarios_match_python(site):
    base = scenario.select(*scenario.baseline(sqlite3.connect(DB)), None if site is None else SITES[site])
    for s in json.loads((ROOT / "src/scenarios.json").read_text()):
        js, py = node(f"M.scenario({json.dumps(s['levers'])},{json.dumps(site)})"), scenario.evaluate(*base, **s["levers"])
        assert [js["change"], js["coverage"], js["overtime"], js["unfilled"]] == pytest.approx([py["change"], py["coverage"], py["overtime_hours"], py["unfilled_hours"]], rel=1e-5, abs=0.5), s["name"]


def test_exported_data_is_current():
    path = ROOT / "docs/data.js"
    before = path.read_text()
    export.export()
    after = path.read_text()
    path.write_text(before)
    assert before == after


@pytest.fixture(scope="module")
def browser():
    url, server = report.serve()
    with sync_playwright() as p:
        b = report.launch(p)
        yield b, url
        b.close()
    server.shutdown()


@pytest.fixture()
def page(browser):
    b, url = browser
    pg = b.new_page(viewport={"width": 1440, "height": 900})
    pg.errors = []
    pg.on("pageerror", lambda e: pg.errors.append(str(e)))
    pg.on("console", lambda m: pg.errors.append(m.text) if m.type == "error" else None)
    pg.base = url
    yield pg
    assert not pg.errors
    pg.close()


def test_every_page_and_filter_renders(page):
    for width in (1440, 900, 390):
        page.set_viewport_size({"width": width, "height": 900})
        for view in ("overview", "workforce?site=4&shift=1&dept=0", "finance?period=fy25&site=5", "operations?period=latest&site=5&shift=0", "scenarios?site=3", "method", "report"):
            page.goto("about:blank")
            page.goto(f"{page.base}#{view}")
            page.evaluate("document.fonts.ready")
            text = page.inner_text("main")
            assert not [bad for bad in ("NaN", "undefined", "Infinity", "null") if bad in text], (width, view)
            assert "NaN" not in page.inner_html("main"), (width, view)
            assert page.locator("main svg, main table").count(), view
            if view != "report":
                assert page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0, (width, view)


def test_headline_and_site_filter(page):
    page.goto(page.base)
    assert page.inner_text("h1") == "The network is $87K under budget because 5.9% of required hours went unworked."
    page.click("text=Foothills >> nth=-1")
    assert page.inner_text("h1").startswith("Foothills is $44K under budget")
    assert "site=4" in page.url
    page.reload()
    assert page.input_value("[name=site]") == "4"
    page.click("#reset")
    assert page.inner_text("h1").startswith("The network")


def test_scenario_controls_work_from_the_keyboard(page):
    page.goto(page.base + "#scenarios")
    assert "+$22K" in page.inner_text("#result")
    page.click("text=Reset")
    assert page.inner_text("#result dd >> nth=0").startswith("$0")
    page.focus("#l-relief")
    page.keyboard.press("ArrowRight")
    assert page.inner_text("#o-relief") == "1"
    assert page.inner_text("#result dd >> nth=0").startswith("+$")


def test_hash_input_is_not_trusted(page):
    page.goto(page.base + "#overview?site=99&period=<img src=x onerror=alert(1)>")
    assert page.input_value("[name=site]") == "" and page.input_value("[name=period]") == "ytd"


def test_charts_have_names_and_tables(page):
    for view in ("overview", "workforce", "finance", "operations", "scenarios"):
        page.goto(f"{page.base}#{view}")
        page.wait_for_function(f"document.querySelector('nav [aria-current]').hash.startsWith('#{view}')")
        assert page.eval_on_selector_all("svg[role=img]", "e => e.every(x => x.getAttribute('aria-label'))")
        assert page.eval_on_selector_all("svg[role=img]", "e => e.every(x => x.closest('.block').querySelector('details table'))")
