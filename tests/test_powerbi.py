"""Static checks on the Power BI source files. These do not replace a refresh in Power BI."""
import json
import re
import sqlite3

import pandas as pd
import pytest

from database import DB, ROOT

PBI = ROOT / "powerbi"
TABLES = {}
for path in (PBI / "Operations.SemanticModel/definition/tables").glob("*.tmdl"):
    text = path.read_text()
    table = re.search(r"^table (?:'([^']+)'|(\S+))", text, re.M)
    TABLES[table[1] or table[2]] = {a or b for a, b in re.findall(r"^\t(?:measure|column) (?:'([^']+)'|([^\s=]+))", text, re.M)}


def fields(node):
    if isinstance(node, dict):
        for kind in ("Column", "Measure"):
            f = node.get(kind)
            if isinstance(f, dict) and "Property" in f and "Entity" in f["Expression"].get("SourceRef", {}):
                yield f["Expression"]["SourceRef"]["Entity"], f["Property"]
        for v in node.values():
            yield from fields(v)
    elif isinstance(node, list):
        for v in node:
            yield from fields(v)


def test_every_visual_uses_a_field_that_exists():
    used = {f for p in PBI.glob("Operations.Report/definition/pages/*/visuals/*/visual.json") for f in fields(json.loads(p.read_text()))}
    assert len(used) > 30
    assert not [f for f in used if f[1] not in TABLES.get(f[0], ())]


def test_every_measure_reference_exists():
    every = set().union(*TABLES.values())
    dax = (PBI / "scripts/measures.dax").read_text() + (PBI / "scripts/check_values.dax").read_text()
    refs = set(re.findall(r"(?<![\w'\]])\[([^\]@]+)\]", dax))
    assert refs and not refs - every, refs - every


def test_expected_values_match_sql():
    expected = pd.read_csv(PBI / "scripts/expected_values.csv")
    cost, budget = sqlite3.connect(DB).execute("SELECT SUM(actual), SUM(budget) FROM v_finance_month WHERE fiscal_year = 2027 AND is_actual = 1").fetchone()
    assert [expected["Operating Cost"].sum(), expected["Budget"].sum()] == pytest.approx([cost, budget], abs=0.05)
