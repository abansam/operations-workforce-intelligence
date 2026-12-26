# Scenario and financial impact model

The model estimates what a staffing change would do to annual cost, overtime and coverage. The same equations run in [Python](../src/scenario.py), the Excel Scenario sheet and the [dashboard](../docs/model.js). A DAX version is in the Power BI files and has not yet been run.

**All results are simulated. None is a realized saving.**

## How it works

1. Start from the 12 months to November 2026: $16,136,088 cost, 93.7% coverage and 22,243 overtime hours.
2. Change the hours that need cover. Hiring removes vacant hours, better attendance removes absence hours, and demand growth adds surge posts.
3. Fill the remaining gaps in the simulator's order: relief, float, overtime, agency, then unfilled. Extra relief workers accept the same share of offers as current ones.
4. Price each hour at the average paid for that type of cover in the baseline, including benefits.
5. Add volume costs for food and supplies, then wage changes.

Supervisors and frontline staff are calculated separately because relief and float staff mostly cover frontline posts.

## Saved scenarios

| Scenario | Change in annual cost | Coverage | Overtime hours |
|---|---:|---:|---:|
| Baseline | $0 | 93.7% | 22,243 |
| Larger relief pool: 12 more relief workers | +$39,966 | 94.9% | 17,237 |
| Faster recruitment: vacant hours down 50% | +$68,225 | 94.3% | 20,154 |
| Attendance support: unplanned absence down 15% | −$108,643 | 94.0% | 20,926 |
| **Balanced plan: 12 relief, vacancies down 40%, absence down 10%** | **+$22,117** | **95.5%** | **14,688** |
| Full-time float team: 6 staff, 80% deployed | +$155,328 | 94.8% | 17,493 |
| Demand up 5% with no response | +$221,035 | 93.5% | 23,585 |

Better coverage often costs more because an empty post is free in the ledger. That is the main lesson of the model.

## Back-test

The shift simulator can run each change directly. I ran it 24 times per case with different random seeds and compared the results. Full results are in [scenario_validation.csv](scenario_validation.csv).

| Case | Model cost | Simulated cost, 95% range | Model overtime hours | Simulated |
|---|---:|---:|---:|---:|
| One more relief worker per site | +$19,326 | +$11,613 ± 35,058 | −2,608 | −2,192 |
| Two more relief workers per site | +$38,652 | +$19,115 ± 43,203 | −5,216 | −4,583 |
| Four float FTEs | +$66,105 | +$59,260 ± 40,572 | −3,945 | −3,926 |
| Sick leave starts 25% less often | −$132,107 | −$103,725 ± 29,881 | −1,592 | −1,829 |
| Vacancies filled in half the time | +$66,606 | +$80,553 ± 33,392 | −2,114 | −1,801 |
| Balanced plan, all three changes | +$6,440 | +$6,525 ± 27,361 | −7,915 | −6,274 |

All six cost estimates fall inside the range. Two cautions follow:

- The ranges are wide. Small cost differences between options are not reliable.
- For the balanced plan, the model overstates the overtime cut by 26%. Expect a smaller drop.

The balanced back-test shows a different cost from the saved scenario because its absence and vacancy reductions come out of the simulation and are not exactly 10% and 40%.

An early version of the model treated float staff as able to cover supervisor posts. The back-test exposed the error, and splitting the staff groups fixed it.

## What it leaves out

- Spending needed to hire faster or improve attendance
- Overtime fatigue, turnover and training time
- Changes in service quality or incident response
