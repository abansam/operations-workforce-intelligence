"""Load the CSVs into a constrained SQLite database and run the analytical queries."""
import re
import sqlite3
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data/operations.sqlite"


def queries():
    parts = re.split(r"^-- name: (\w+)\n", (ROOT / "sql/analysis.sql").read_text(), flags=re.M)
    return dict(zip(parts[1::2], parts[2::2]))


def load():
    DB.unlink(missing_ok=True)
    con = sqlite3.connect(DB)
    con.executescript((ROOT / "sql/schema.sql").read_text())
    tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY rowid")]
    for t in tables:
        df = pd.read_csv(ROOT / f"data/{t}.csv", keep_default_na=False).replace({"": None})
        con.executemany(f"INSERT INTO {t} ({','.join(df.columns)}) VALUES ({','.join('?' * df.shape[1])})", df.astype(object).values.tolist())
    con.commit()
    broken = con.execute("PRAGMA foreign_key_check").fetchall()
    assert not broken, broken[:3]
    con.execute("VACUUM")
    return con


if __name__ == "__main__":
    con = load()
    out = ROOT / "sql/results"
    out.mkdir(exist_ok=True)
    for name, sql in queries().items():
        df = pd.read_sql(sql, con)
        df.to_csv(out / f"{name}.csv", index=False, lineterminator="\n")
        print(f"\n== {name}\n{df.to_string(index=False)}")
