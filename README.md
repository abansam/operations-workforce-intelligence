# Operational Performance and Workforce Intelligence

**Is a 24/7 operation under budget because it runs well, or because shifts go unfilled?**

I built a reporting system that answers that question for a fictional network of six shelters. It joins cost, staffing, service and incident records, then tests what better staffing would cost.

[**Open the live dashboard**](https://abansam.github.io/operations-workforce-intelligence/) · [Executive report (PDF)](docs/Executive-Report.pdf) · [Excel workbook](excel/Operations_Management_Workbook.xlsx) · [Power BI files](powerbi/README.md)

![Overview page: the network is $87K under budget because 5.9% of required hours went unworked](documentation/images/overview.png)

> **All data are synthetic.** Larkfield Community Shelters does not exist. I chose the assumptions myself, and nothing here comes from an employer, employee or client. This is a portfolio project and has not been used by any organization.

## What the analysis found

Fiscal 2027 to date, April to November 2026:

- **The budget result hides a staffing gap.** Cost is $87K (0.8%) under budget, but 13,709 required hours went unworked. Filling them at standard rates would have cost about $442K, which turns the result into $355K over.
- **Two sites hold most of the problem.** Foothills and Northgate have 30% of required hours and 54% of unworked hours. Network coverage is 94.1% against a 97% target.
- **Overtime is 30% over budget and unevenly shared.** One fifth of overtime workers carry 41% of the hours.
- **The recommended plan improves coverage at a low staffing cost.** Adding relief staff, hiring faster and cutting absence would raise coverage from 93.7% to 95.5% for a simulated +$22,117 a year (0.14%). That leaves out hiring and attendance programme costs, and it still misses the target.

## What I built

| Part | What it shows |
|---|---|
| [Web dashboard](https://abansam.github.io/operations-workforce-intelligence/) | Five report pages with filters, plus definitions. Plain HTML, CSS and JavaScript, no libraries |
| [Excel workbook](excel/Operations_Management_Workbook.xlsx) | Variance analysis, forecast, scenario model, PivotTables and 12 control totals, all with live formulas |
| [SQL](sql/analysis.sql) | 12 management questions using window functions and common table expressions |
| [Star schema](documentation/data-model.md) | Six fact tables, enforced keys and constraints, entity relationship diagram |
| [Power BI project](powerbi/README.md) | Semantic model, 59 DAX measures, Power Query and six report pages as source files |
| [Scenario model](documentation/scenario-model.md) | Cost and coverage of staffing changes, tested against 24 simulator runs per case |
| [Executive report](docs/Executive-Report.pdf) | Five pages: result, causes, options, actions with owners, and limits |
| [Requirements](documentation/business-requirements.md) and [KPI dictionary](documentation/kpi-dictionary.md) | Who decides what, and one definition per measure |

**Power BI status:** Microsoft's own tools parse the model and validate the report files with no errors. I built them on a Mac, so the refresh, the DAX results and the page rendering are **not yet verified in Power BI**. The web dashboard is a separate application and is not Power BI.

<details>
<summary>More screenshots</summary>

![Workforce page](documentation/images/workforce.png)
![Finance page](documentation/images/finance.png)
![Operations page](documentation/images/operations.png)
![Scenarios page](documentation/images/scenarios.png)

</details>

## How the numbers are checked

```mermaid
flowchart LR
  A[Simulator] --> B[16 CSV files]
  B --> C[(SQLite star schema)]
  C --> D[SQL analysis]
  C --> E[Excel workbook]
  C --> F[Web dashboard]
  F --> G[PDF report]
  B --> H[Power BI project]
```

- Raw CSV, SQL and the dashboard's JavaScript calculate 11 key figures separately. Excel covers four of them. [All of them agree](documentation/reconciliation.md).
- Automated tests rebuild the data from its seed, recalculate the workbook, compare every dashboard filter type with SQL and open each page at three screen sizes.
- The scenario model was tested against the full simulator. All six cost estimates fell inside the 95% range. The test also showed that the model overstates the overtime cut in the recommended plan by 26%, and the report says so.

Read the [assumptions and limits](documentation/assumptions-and-limits.md) before relying on any pattern. Some were built into the simulation.

## Run it

You need Python 3.12 or newer, Node.js and Google Chrome.

```bash
git clone https://github.com/abansam/operations-workforce-intelligence.git
cd operations-workforce-intelligence
make setup
make all      # rebuild everything from the seed, then run the tests
make serve    # open http://localhost:8080
```

## Folders

| Folder | Contents |
|---|---|
| `src/` | Simulator, database loader, workbook, Power BI and report builders |
| `sql/` | Schema, analytical queries and saved results |
| `data/` | Generated CSV files |
| `docs/` | Dashboard and PDF, served by GitHub Pages |
| `documentation/` | Requirements, KPI dictionary, data model, scenario model, reconciliation |
| `tests/` | Automated tests |

## Related projects

- [Alberta Production Intelligence](https://github.com/abansam/alberta-production-intelligence)
- [Work Order Quality](https://github.com/abansam/work-order-quality)

Built by Abansam Mammarappalli, Computer Science, University of Calgary. The dashboard uses the [Archivo](docs/fonts/OFL.txt) typeface under the SIL Open Font License.
