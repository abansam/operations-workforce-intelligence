# Validation and reconciliation

[src/reconcile.py](../src/reconcile.py) writes this file and stops if any check fails. All data are synthetic.

## One figure, four routes

Fiscal 2027 to date, April to November 2026. Each route calculates the figure on its own. A row passes when the routes agree to one part in a million.

| Measure | Raw CSV | SQL | Dashboard | Excel | Result |
|---|---:|---:|---:|---:|---|
| Operating cost | $10,813,073.60 | $10,813,073.60 | $10,813,073.60 | $10,813,073.60 | Pass |
| Budget | $10,899,585.62 | $10,899,585.62 | $10,899,585.62 | $10,899,585.62 | Pass |
| Required hours | 231,348 | 231,348 | 231,348 |  | Pass |
| Worked hours | 217,639 | 217,639 | 217,639 |  | Pass |
| Staffing coverage | 94.0743% | 94.0743% | 94.0743% | 94.0743% | Pass |
| Overtime share | 6.7929% | 6.7929% | 6.7929% | 6.7929% | Pass |
| Overtime pay | $590,268.32 | $590,268.32 | $590,268.32 |  | Pass |
| Value of unworked hours | $441,877.39 | $441,877.39 | $441,877.39 |  | Pass |
| Bed nights | 97,914 | 97,914 | 97,914 |  | Pass |
| Incidents | 1,157 | 1,157 | 1,157 |  | Pass |
| Response within target | 81.5039% | 81.5039% | 81.5039% |  | Pass |

The workbook holds the four headline figures shown here. Its own Reconciliation sheet compares 12 control totals with SQL.
Power BI is not in this table because its measures have not yet been run in Power BI. See [powerbi/README.md](../powerbi/README.md).

## Rules checked across tables

| Rule | Failures |
|---|---:|
| Labour cost in the ledger equals shift cost, by site, month and account (to $0.01) | 0 |
| Every site has one service record for every actual day | 0 |
| Nobody works two shifts on the same date | 0 |
| Nobody works outside their employment dates | 0 |
| Hours by cover source add up to worked hours | 0 |
| Every reported incident falls on a staffed shift | 0 |

The [schema](../sql/schema.sql) also enforces primary keys, foreign keys and check constraints on load. For example, bed nights plus unmet requests must equal beds requested, and a post with no cover must have zero worked hours.

## Rows loaded

| Table | Rows |
|---|---:|
| `dim_date` | 1,095 |
| `dim_site` | 6 |
| `dim_department` | 3 |
| `dim_shift` | 2 |
| `dim_account` | 13 |
| `dim_gap_reason` | 7 |
| `dim_coverage_source` | 5 |
| `dim_kpi_target` | 8 |
| `dim_pay_rate` | 36 |
| `dim_employee` | 306 |
| `fact_shift` | 76,149 |
| `fact_daily_service` | 5,844 |
| `fact_incident` | 4,597 |
| `fact_ledger` | 2,496 |
| `fact_budget` | 2,808 |
| `fact_service_plan` | 216 |
