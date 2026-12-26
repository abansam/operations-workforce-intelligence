# Assumptions and limits

## Where the data come from

[src/simulate.py](../src/simulate.py) creates every record from the values in [src/assumptions.json](../src/assumptions.json). I chose those values to look plausible for a mid-sized shelter network. None came from an employer, a payroll system or a client record. The same seed always produces the same files.

The simulator does not write findings directly. It runs a roster day by day:

- 77 posts a day are staffed by two crews on 12-hour shifts, four days on and four days off.
- Positions become vacant at random and take time to fill. Staff take vacation, fall sick or get injured.
- Each gap is offered to relief staff, then to off-rotation staff as overtime, then to an agency. If nobody accepts, the post stays empty.
- Recent overtime slightly raises the chance of sick leave.
- Full shelters trigger an extra night post.

## Inputs and results

It matters which patterns I assumed and which came out of the simulation.

| Assumed as inputs | Came out as results |
|---|---|
| Northgate and Foothills take longer to fill vacancies | How much coverage and overtime those sites lose |
| More incidents in the evening | How incidents line up with short shifts |
| Slower response when a shift is short or at handover | The size of the gap in the reported rate |
| Budget planned for less absence and vacancy than occurred | Which accounts go over or under, and by how much |
| Acceptance rates for relief and overtime | Overtime cost, its concentration and unfilled hours |

A real analysis would test whether slower response follows from short staffing. Here the link was built in, so the chart demonstrates a method and proves nothing about real shelters.

## One calibration change

The first run gave overtime of about 3% of hours, which looked too low for a 24/7 operation. I lowered relief acceptance and raised overtime acceptance once, before I looked at any site or budget results. I made no changes after that.

## Other limits

- Thirty-two months of history is short for judging seasonal patterns.
- Small sites swing widely. Cedar has seven posts a day.
- The forecast assumes that this year keeps last year's seasonal shape. Its one back-test covers four months, with errors between −1.4% and +1.2%.
- Pay rules are simplified. Statutory holiday pay, overtime averaging agreements and union rules are not modelled.
- Ledger costs are recorded by site and month, so finance pages cannot be filtered by shift.
