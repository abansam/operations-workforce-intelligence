# make setup, then make all. Uses .venv unless PY is set. Independent steps run in parallel.
PY ?= .venv/bin/python
MAKEFLAGS += -j4

all: build
	$(MAKE) test

setup:
	python3 -m venv .venv
	.venv/bin/pip install -r requirements.txt

build: powerbi reconcile report

data:
	$(PY) src/simulate.py
	$(PY) src/database.py

workbook powerbi export: data
	$(PY) src/$@.py

reconcile: workbook export
	$(PY) src/reconcile.py

report: export
	$(PY) src/report.py

test:
	$(PY) -m pytest

# Runs the shift simulator 168 times to test the scenario model (about 30 seconds).
backtest: data
	$(PY) src/scenario.py --validate

serve:
	$(PY) -m http.server 8080 -d docs

.PHONY: all setup build data workbook powerbi export reconcile report test backtest serve
