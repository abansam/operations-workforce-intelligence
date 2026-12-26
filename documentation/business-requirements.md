# Business requirements

Larkfield Community Shelters is fictional. I wrote these requirements from general experience of supervising 24/7 shelter shifts. No employer was interviewed, and no employer's data, figures or documents were used.

## Business problem

Larkfield runs six shelters, day and night, with 420 regular beds. Finance reports cost against budget each month. Operations tracks open shifts in a separate schedule. Nobody sees both together, so leaders cannot answer a basic question: **did we stay on budget because we ran well, or because shifts went unfilled?**

## Stakeholders and decisions

| Stakeholder (fictional role) | Decision they make | What they need |
|---|---|---|
| Executive director | Approve staffing plans and report to the board | One page with result, risk and a recommendation |
| Director of operations | Move staff and set site priorities | Coverage by site, shift and week, with causes |
| Finance manager | Explain variances and set the outlook | Account detail, overtime drivers, year-end forecast |
| Site managers | Fill shifts and manage overtime | Their own site's gaps, overtime spread and response times |
| Reporting analyst | Keep the numbers right | Definitions, reconciliation and a repeatable build |

## Requirements

| ID | Requirement | Priority | Delivered in |
|---|---|---|---|
| R1 | Show cost against budget and staffing coverage together | Must | Overview page, workbook Summary |
| R2 | Put a dollar value on required hours nobody worked | Must | Overview chart, `hidden_shortfall` query |
| R3 | Break variances down by account, site and month | Must | Finance page, workbook Variance |
| R4 | Show why posts open and who fills them | Must | Workforce page, `gap_root_cause` query |
| R5 | Split overtime growth into volume, reliance and rate | Must | Finance page, `overtime_drivers` query |
| R6 | Compare incident response with staffing and time of day | Should | Operations page |
| R7 | Test staffing, demand, wage and budget changes before approval | Must | Scenarios page, workbook Scenario |
| R8 | Forecast year-end cost and show the method's past error | Should | Finance page, workbook Forecast |
| R9 | Define every measure once | Must | [KPI dictionary](kpi-dictionary.md) |
| R10 | Reconcile every report to source records | Must | [Reconciliation](reconciliation.md), automated tests |
| R11 | Give managers a file they can edit without code | Should | Excel workbook |
| R12 | Contain no personal or client information | Must | Simulated data only, no names, incident text or health details |

Out of scope: live scheduling, payroll processing, client case records and individual performance ratings.

## Acceptance checks

- The same period gives the same cost, budget and coverage in SQL, Excel and the dashboard.
- A manager can name the site that needs help first within 30 seconds of opening the Overview.
- Every scenario result states that it is simulated and what it leaves out.

The first check is automated. The second has not been tested with users.

## Project options considered

| Option | Fit with reporting role | Uses real shift experience | Fills gaps from earlier projects | Decision |
|---|---|---|---|---|
| Single-shelter staffing dashboard | Medium | High | Medium: no multi-site finance | Rejected |
| Oilfield crew and contractor cost model | High | Low: I have not worked in the field | High | Rejected |
| **Multi-site 24/7 network with finance, staffing and service** | **High** | **High** | **High** | **Chosen** |

The four-days-on, four-days-off, 12-hour rotation is common in 24/7 field and plant operations too, so the methods carry over.
