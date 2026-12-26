# Data model

A star schema with six fact tables. Every fact joins to the date and site dimensions, so staffing, cost and service can be compared at the same level. [schema.sql](../sql/schema.sql) holds the full definition.

```mermaid
erDiagram
  dim_date ||--o{ fact_shift : "shift_date"
  dim_site ||--o{ fact_shift : "site_id"
  dim_shift ||--o{ fact_shift : "shift_code"
  dim_department ||--o{ fact_shift : "department_id"
  dim_gap_reason ||--o{ fact_shift : "gap_reason"
  dim_coverage_source ||--o{ fact_shift : "coverage_source"
  dim_employee |o--o{ fact_shift : "scheduled, worked"
  dim_date ||--o{ fact_daily_service : "service_date"
  dim_site ||--o{ fact_daily_service : "site_id"
  dim_date ||--o{ fact_incident : "shift_date"
  dim_site ||--o{ fact_incident : "site_id"
  dim_shift ||--o{ fact_incident : "shift_code"
  dim_date ||--o{ fact_ledger : "month_start"
  dim_site ||--o{ fact_ledger : "site_id"
  dim_account ||--o{ fact_ledger : "account_id"
  dim_date ||--o{ fact_budget : "month_start"
  dim_site ||--o{ fact_budget : "site_id"
  dim_account ||--o{ fact_budget : "account_id"
  dim_date ||--o{ fact_service_plan : "month_start"
  dim_site ||--o{ fact_service_plan : "site_id"
  dim_department ||--o{ dim_pay_rate : "department_id"
  dim_site ||--o{ dim_employee : "site_id"
  dim_department ||--o{ dim_employee : "department_id"

  dim_date {
    text date_key PK
    text month_start
    int fiscal_year
    int fiscal_month
    int is_actual
  }
  dim_site {
    text site_id PK
    text site_name
    text region
    int base_beds
  }
  dim_department {
    text department_id PK
    text department_name
    text staff_group
  }
  dim_shift {
    text shift_code PK
    text shift_name
    real premium_per_hour
  }
  dim_account {
    int account_id PK
    text account_name
    text account_group
  }
  dim_gap_reason {
    text gap_reason PK
    text reason_group
  }
  dim_coverage_source {
    text coverage_source PK
    text source_name
  }
  dim_pay_rate {
    text department_id PK
    int fiscal_year PK
    int pay_step PK
    real hourly_rate
    real loaded_rate
  }
  dim_employee {
    text employee_id PK
    text site_id FK
    text department_id FK
    text home_shift
    text employment_type
  }
  fact_shift {
    int shift_id PK
    text shift_date FK
    text site_id FK
    text shift_code FK
    text department_id FK
    text gap_reason FK
    text coverage_source FK
    text scheduled_employee_id FK
    text worked_employee_id FK
    real required_hours
    real worked_hours
    real overtime_cost
  }
  fact_daily_service {
    text service_date PK
    text site_id PK
    int beds_available
    int bed_nights
    int unmet_requests
  }
  fact_incident {
    int incident_id PK
    text shift_date FK
    text site_id FK
    text shift_code FK
    int reported_hour
    text severity
    real response_minutes
    int within_target
  }
  fact_ledger {
    text month_start PK
    text site_id PK
    int account_id PK
    real amount
  }
  fact_budget {
    text month_start PK
    text site_id PK
    int account_id PK
    real amount
  }
  fact_service_plan {
    text month_start PK
    text site_id PK
    int planned_bed_nights
  }
```

`dim_kpi_target` holds the eight targets and joins to nothing.

## Grain

| Fact | One row is | Covers |
|---|---|---|
| `fact_shift` | One post on one 12-hour shift | April 2024 to November 2026 |
| `fact_daily_service` | One site on one day | April 2024 to November 2026 |
| `fact_incident` | One reported incident | April 2024 to November 2026 |
| `fact_ledger` | One account at one site in one month | April 2024 to November 2026 |
| `fact_budget` | One account at one site in one month | April 2024 to March 2027 |
| `fact_service_plan` | One site in one month | April 2024 to March 2027 |

## Design decisions

- **Post, not person, is the shift grain.** An empty post still gets a row. A table of worked shifts alone could never show the work that did not happen.
- **Reason and cover are separate dimensions.** One says why a post opened and the other says who filled it, so the two can be crossed.
- **Monthly facts join on the first day of the month.** Budget and ledger use the same date table as daily facts.
- **Employee appears twice on a shift.** Scheduled and worked employees differ when a post is covered. The Power BI model makes the scheduled link inactive.
- **SQLite keeps the project free and portable.** The SQL uses common table expressions and window functions that also exist in SQL Server, PostgreSQL and Databricks. Date functions would need small changes.
