# KPI dictionary

Ratios are always calculated after summing hours or dollars, never by averaging site percentages. Targets are illustrative planning values stored in `dim_kpi_target`. Within 1% of a target counts as on target.

| Measure | Formula | Good | Target | Source | Owner (fictional) | DAX measure |
|---|---|---|---|---|---|---|
| Operating cost | Sum of ledger amounts | Lower | Budget | `fact_ledger` | Finance manager | `Operating Cost` |
| Budget variance | Actual − budget. Positive means over budget | Lower | 0 | `v_finance_month` | Finance manager | `Budget Variance` |
| Cost per bed night | Operating cost ÷ occupied bed nights | Lower | Budget ÷ planned bed nights | ledger, `fact_daily_service` | Finance manager | `Cost per Bed Night` |
| Staffing coverage | Worked hours ÷ required hours | Higher | 97% | `fact_shift` | Director of operations | `Coverage %` |
| Unworked hours | Required hours − worked hours | Lower | none | `fact_shift` | Director of operations | `Hours Not Worked` |
| Value of unworked hours | Unworked hours × step 1 hourly rate × 1.18 | Lower | none | `fact_shift`, `dim_pay_rate` | Finance manager | `Value Not Worked` |
| Overtime share | Overtime hours ÷ worked hours | Lower | 5% | `fact_shift` | Site managers | `Overtime Share` |
| Unplanned absence | Sick, personal and injury hours ÷ scheduled hours | Lower | 5% | `fact_shift` | Site managers | `Absence Rate` |
| Vacancy rate | Hours on unassigned positions ÷ scheduled hours | Lower | 4% | `fact_shift` | HR lead | `Vacancy Rate` |
| Overtime concentration | Share of overtime hours worked by the top fifth of overtime workers | Lower | none | `fact_shift` | Site managers | SQL only |
| Occupancy | Bed nights ÷ beds available | In range | 85 to 95% | `fact_daily_service` | Director of operations | `Occupancy` |
| Incident rate | Incidents ÷ bed nights × 1,000 | Context | none | `fact_incident` | Director of operations | `Incidents per 1,000` |
| Response within target | Incidents answered in time ÷ all incidents | Higher | 80% | `fact_incident` | Director of operations | `Response in Target` |
| Full-year outlook | Same month last year × year-to-date growth, by account group | Context | Budget | `v_finance_month` | Finance manager | `Forecast Cost` |

## Terms that people often read differently

- **Required hours** include surge posts, added on nights after occupancy passes 97%. **Scheduled hours** exclude them.
- **Overtime** is a shift worked outside the employee's own rotation, paid at 1.5 times.
- **Vacation** opens a gap but does not count as unplanned absence.
- **Value of unworked hours** is what filling them at standard pay would have cost. It is not a saving, because the work was still needed. Filling them with overtime or agency staff would cost more.
- **Fiscal year** runs April to March and takes the name of the year it ends in. Fiscal 2027 began in April 2026.
- **Response targets** are 5 minutes for high severity, 10 for medium and 30 for low.

## Limits on use

Overtime concentration describes how work is shared. It should prompt a scheduling review and never rank individual employees. A higher incident rate can also mean better reporting, so it has no target.
