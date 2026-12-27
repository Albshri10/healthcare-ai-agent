# Analytics Architecture

**Project:** Agentic AI Healthcare Analytics and Decision Support System\
**Scope:** Phases 06.09-06.10 - Extended Healthcare KPIs and Code Refactoring & Optimization\
**Baseline verified in project environment:** 2026-12-14\
**Status:** Post-refactoring implementation; final regression verification passed (81/81 tests).

## 1. Purpose

The analytics layer converts validated healthcare database records into reproducible pandas DataFrames with explicit measures, scopes, units and source metadata. It provides a central interface for future forecasting, dashboards, reporting and AI-agent tools. These consumers are planned integrations, not claims of completed deployment.

See [KPI catalog](kpi-catalog.md) for all 59 output keys, definitions and interpretation rules. The present document describes the execution path and SQL dependencies, not every database table or the ingestion implementation.

## 2. Data flow and module responsibilities

```text
Original CSV / Excel files (data/raw)
    -> source-specific validation and transformation
    -> standardized data (data/processed)
    -> ingestion into PostgreSQL (core schema)
    -> queries.py: load_all_data()
         -> primary input datasets (4)
         -> secondary input datasets (10)
    -> kpi_engine.py
         -> primary_kpis.py   (7 outputs)  --+
         -> secondary/ modules (49 outputs) -+
                                            |
                                            v
                                     advanced_kpis.py (3 outputs)
    -> nested dictionary: primary / secondary / advanced
    -> future analytical consumers
```

The arrows represent dependencies, not additional data copies or database writes. The advanced layer consumes existing base outputs. Mathematical helpers in `metrics.py` are reused across calculation modules.

| Module / layer | Current responsibility |
|---|---|
| `data/raw`, `data/processed` | Preserve original sources; keep transformed data separate. |
| `src/ingestion/db_connection.py` | Supply the configured PostgreSQL connection to the query layer. |
| `src/analytics/queries.py` | Define approved SQL queries, retrieve a consistent snapshot, return named input DataFrames. |
| `src/analytics/metrics.py` | Percentage, YoY, CAGR, historical index, CR3 and HHI calculation helpers. |
| `src/analytics/primary_kpis.py` | Validate and calculate inpatient and PHC workforce KPIs. |
| `src/analytics/secondary_kpis.py` | Compatibility interface for existing secondary validation and calculation imports. |
| `src/analytics/secondary/__init__.py` | Package marker. |
| `src/analytics/secondary/validation.py` | Shared secondary dataset validation and normalization. |
| `src/analytics/secondary/lineage.py` | Shared graduate source-record collection. |
| `src/analytics/secondary/hospital_flow.py` | MoH admissions, discharges and demographic distributions. |
| `src/analytics/secondary/hospital_services.py` | Service indicator comparison, published references and descriptive summaries. |
| `src/analytics/secondary/governmental_graduates.py` | Governmental graduate validation, normalization and KPIs. |
| `src/analytics/secondary/private_graduates.py` | Private graduate validation, institution identity handling and KPIs. |
| `src/analytics/secondary/private_workforce.py` | Private workforce validation, reconciliation and KPIs. |
| `src/analytics/advanced_kpis.py` | Derive concentration, nationality share gap and hospital flow share gap outputs. |
| `src/analytics/kpi_engine.py` | Coordinate one load, per-domain validation reuse and the three KPI groups. |
| `tests/` | Permanent offline tests and opt-in live PostgreSQL integration tests. |

## 3. Query layer and transaction boundary

`PRIMARY_QUERIES` and `SECONDARY_QUERIES` define four and ten fixed, named SQL queries respectively. They select fact fields and join dimensions by identifiers using SQL `JOIN ... USING (...)`. All joins shown are inner joins. The database supplies labels through dimension tables and explicit aliases; the analytical code uses these column names, not positional offsets.

`load_all_data()` checks for overlapping names between query dictionaries, combines them and calls `_fetch_datasets()` once. `_fetch_datasets()` obtains one connection via `get_connection()`, creates a cursor, and sets `REPEATABLE READ, READ ONLY` for the transaction before running queries. The first data query establishes the transaction snapshot; the remaining queries read consistently within it. Each result is converted into a DataFrame from fetched rows and cursor-description column names. An empty result raises `ValueError` naming the dataset. Cursor and connection are closed in nested `finally` blocks. The function does not write analytical outputs back to PostgreSQL.

`load_primary_data()` and `load_secondary_data()` are separate convenience entry points. Each opens its own transaction; when cross-group consistency matters, prefer `load_all_data()` rather than calling the two independently. There are 14 SELECT queries in the full load, plus the transaction-setting statement; a single load is not a single SQL query. The query layer is read-only by transaction policy, which does not itself establish database-role permissions for other application paths.

## 4. Exact SQL-to-dataset mapping

All physical names below are in schema `core`. The tables and joins were extracted from the current `queries.py`. Input grain describes the intended analytical detail, not a complete assertion of physical primary-key definitions. Baseline input counts refer to the previously verified snapshot; they must not be treated as fixed size requirements. The 14 fact tables below are the fact-table read dependencies of analytics; this is not a complete inventory of the project's 25 database tables.

### Primary inputs

| Input key | Fact table | Joined dimensions | Analytical grain | Baseline rows |
|---|---|---|---|---:|
| `inpatients_by_sector` | `core.fact_inpatients_by_sector` | `core.dim_sector` | year x sector | 15 |
| `inpatients_total` | `core.fact_inpatients_total` | None | year | 5 |
| `inpatients_admission_rate` | `core.fact_inpatients_admission_rate` | None | year | 5 |
| `phc_workforce` | `core.fact_workforce_detail` | `core.dim_workforce_category`, `core.dim_nationality` | year x category x nationality | 60 |

### Secondary inputs

| Input key | Fact table | Joined dimensions | Analytical grain | Baseline rows |
|---|---|---|---|---:|
| `moh_admissions_by_gender` | `core.fact_moh_admissions_by_gender` | `core.dim_health_cluster`, `core.dim_gender` | year x cluster x gender | 60 |
| `moh_admissions_by_nationality` | `core.fact_moh_admissions_by_nationality` | `core.dim_health_cluster`, `core.dim_nationality` | year x cluster x nationality | 40 |
| `moh_discharges_by_gender` | `core.fact_moh_discharges_by_gender` | `core.dim_health_cluster`, `core.dim_gender` | year x cluster x gender | 60 |
| `moh_discharges_by_nationality` | `core.fact_moh_discharges_by_nationality` | `core.dim_health_cluster`, `core.dim_nationality` | year x cluster x nationality | 40 |
| `moh_service_indicators_by_cluster` | `core.fact_moh_hospital_service_indicators_by_cluster` | `core.dim_health_cluster`, `core.dim_hospital_service_indicator` | year x cluster x indicator | 120 |
| `moh_service_indicators_reference` | `core.fact_moh_hospital_service_indicators_moh_reference` | `core.dim_hospital_service_indicator` | year x indicator (published reference) | 6 |
| `governmental_health_graduates` | `core.fact_governmental_health_graduates` | `core.dim_graduate_classification`, `core.dim_health_education_institution`, `core.dim_gender`, `core.dim_nationality` | year x institution x specialty x gender x nationality | 480 |
| `private_health_graduates` | `core.fact_private_health_graduates` | `core.dim_health_education_institution`, `core.dim_gender`, `core.dim_nationality` | year x institution block x source row x gender x nationality | 288 |
| `private_workforce_by_region` | `core.fact_private_sector_workforce_by_region` | `core.dim_region`, `core.dim_workforce_category`, `core.dim_gender`, `core.dim_nationality` | year x region x category x gender x nationality | 480 |
| `private_workforce_by_facility` | `core.fact_private_sector_workforce_by_facility` | `core.dim_facility_type`, `core.dim_workforce_category`, `core.dim_gender`, `core.dim_nationality` | year x facility type x category x gender x nationality | 72 |

The primary queries expose `unit` and `source_file`. Secondary queries also expose `source_sha256`; hospital flows and service indicators expose `source_row`. The private graduate query includes `institution_block_row`, `source_row`, `program` and `college_heading`. The facility workforce query carries `reference_file` and `reference_sha256` in addition to its own source identity. Service-indicator queries map `indicator_unit AS unit`; governmental graduate queries map `classification_name AS specialty_group`. These aliases are part of the analytical input contract.

## 5. Engine interface and output contract

From the repository root, with the configured Python environment and PostgreSQL connection available:

```python
from src.analytics.kpi_engine import run_all_kpis

results = run_all_kpis()
inpatients = results["primary"]["inpatients_annual"]
concentration = results["advanced"]["healthcare_concentration"]
```

`run_all_kpis()` loads the input snapshot once, invokes `calculate_primary_kpis(datasets["primary"])` and `calculate_secondary_kpis(datasets["secondary"])`, then passes both output groups to `calculate_advanced_kpis(results)`. It returns a dictionary of dictionaries of pandas DataFrames. There is no separate database load in the advanced calculators. Exceptions propagate; no partial-success result is returned by this entry point on failure.

| Group | Input DataFrames | Input baseline rows | Output DataFrames | Output baseline rows |
|---|---:|---:|---:|---:|
| Primary | 4 | 85 | 7 | 73 |
| Secondary | 10 | 1,646 | 49 | 1,084 |
| Advanced | Reuses base outputs | - | 3 | 137 |
| Total | 14 | 1,731 | 59 | 1,294 |

Output counts describe the current contract; row counts describe the data snapshot. The 59 outputs are analytical DataFrames, not 59 physical SQL tables or independent measures. Counts across outputs must not be summed as a healthcare population. The current engine returns in-memory results; persistence, publishing and API interfaces are outside this implementation.

## 6. Validation boundaries and analytical safeguards

The query layer checks that each dataset has rows. The KPI layer validates schema, values, units, uniqueness and domain-specific coverage before calculations. Primary inpatient sector counts reconcile to reported totals; PHC workforce requires six detailed categories and two nationalities per year. Secondary hospital flows reconcile gender and nationality totals per cluster and year; service indicators match published references by indicator metadata; graduate validation preserves institution identity and demographic coverage; private workforce reconciles region and facility perspectives by year, category, gender and nationality. Domain-specific restrictions are detailed in the KPI catalog.

Advanced calculations operate on validated base outputs, and enforce additional checks such as distribution uniqueness, scope and unit compatibility, group coverage and matched hospital flow denominators. They are not a substitute for source-level validation. The current concentration and nationality-gap calculations rely on the upstream engine providing complete distributions; they do not independently compare every group to separate annual source outputs. Integration tests provide additional reconciliation checks. Do not join or add alternative demographic perspectives as independent populations.

Primary legacy lineage is file-level, as documented in [data_lineage_legacy.json](data_lineage_legacy.json). It is not a full secondary-source lineage inventory and does not prove individual transformations. Recorded SHA256 and row metadata enable tracing but do not themselves re-hash files at query time. Keep provenance, scope and units with any downstream result. Treat undefined ratios as missing values, not zero.

### 6.1 Validation reuse and deterministic lineage

The optimized engine follows **Validate Once, Calculate Many** within each invocation. `calculate_primary_kpis()` validates the inpatient domain once and the PHC workforce domain once, then invokes internal calculation functions with the validated inputs. `calculate_secondary_kpis()` validates admissions and discharges separately, service indicators, governmental graduates, private graduates and private workforce once per domain. The normalized secondary frames are reused for subsequent calculations; the service indicator comparison is also calculated once and reused for the summary.

Internal helpers with names ending in `_from_validated` assume that the corresponding domain validation has already succeeded. They are implementation details, not entry points for untrusted inputs. Public standalone calculators retain their validation behavior and existing signatures; `secondary_kpis.py` preserves compatibility for callers. There is no persistent validation cache across invocations. Changed inputs must be validated again, and exceptions still propagate. Input integrity and direct-calculator agreement are covered by permanent tests.

| Shared table validator | Before optimization | After optimization |
|---|---:|---:|
| Primary | 13 | 4 |
| Secondary | 80 | 10 |
| Total | 93 | 14 |

The pre-optimization counts were observed through profiling; the optimized counts are enforced by the validation-reuse tests. These are shared table-validator calls, not a count of every analytical check. Domain-specific and output reconciliation checks remain in place.

For advanced concentration outputs, `source_lineage` field names are sorted and each field's distinct values are sorted using `repr` as the ordering key. For nationality share gaps, the lineage field names are sorted while each row's values are preserved. Hospital flow lineage is unchanged. This intentional representation change makes lineage stable when the tested input rows and columns are reordered. It does not add or remove source metadata or alter any analytical formula. Downstream consumers should use lineage field names, not tuple positions.

## 7. Runtime and operational boundaries

- The current development environment uses Windows, Python and PostgreSQL 16 in Ubuntu WSL. The application uses the configured connection supplied by the ingestion module (`pg8000`); credentials must remain outside committed documentation and source code.
- The verified development connection uses Windows loopback port 8766 and PostgreSQL runs on port 5432 inside Ubuntu. This is environment-specific, not a requirement of the KPI formulas. A reachable TCP port is not by itself proof of successful authentication or SQL access.
- If connection is refused, verify the PostgreSQL cluster state and the Windows endpoint before changing application code. In the verified environment, keeping an Ubuntu session open restored endpoint connectivity. The exact relay mechanism was not audited in this documentation step.
- Current observed primary coverage is 2020-2024; current secondary coverage is 2024. Compatible future years can be appended under existing schema and validation rules. Changed source structures or categories may require explicit updates to adapters and contracts. The query definitions do not hard-code a year filter.

## 8. Verification and performance

The pre-refactoring full suite passed 77 tests (71 offline and six live PostgreSQL tests). Four permanent validation-reuse tests were added during optimization. The final project-terminal run passed all 81 tests (75 offline and six live), with no skips, errors or failures in 5.242 seconds. The advanced ordering test now compares outputs directly rather than normalizing lineage before the assertion.

The full regression comparison used the original saved input snapshot and all 59 original output DataFrames (1,294 rows). Primary, secondary and advanced outputs matched exactly in values, types and row/column ordering after applying only the intentional lineage ordering change to the historical reference for concentration and nationality share gaps. Source content was preserved. See [Analytics testing](analytics-testing.md) for the detailed regression procedure and execution history.

| Calculation benchmark | Before | After validation optimization |
|---|---:|---:|
| Run 1 | 1.1415 s | 0.6668 s |
| Run 2 | 1.0563 s | 0.6375 s |
| Run 3 | 1.0640 s | 0.6340 s |
| Median | 1.0640 s | 0.6375 s |

The observed calculation-time reduction is 40.08% (1.67x speedup), measured on the same development machine with the same input snapshot and the database loader replaced by the saved input frames. Database loading (0.1234 s in the original baseline), full-suite duration and subsequent lineage-ordering changes are outside this benchmark. No deployment-wide performance guarantee is implied. Shared table-validation calls decreased from 93 to 14, independently of the timing measurement.

## 9. Future integration and limitations

Future consumers should use approved KPI output keys with scope, unit and lineage preserved. Forecasting, Power BI, the web interface and agent tool selection are not implemented by this module alone. The agent must not infer incompatible ratios, missing demographic intersections, clinical recommendations or forecasts unsupported by the data. Tests demonstrate the specified behavior, not exhaustive coverage or general correctness for all possible source formats.

Review this document whenever SQL mappings, runtime configuration, module responsibilities or engine contracts change. Refer to the [KPI catalog](kpi-catalog.md) for measure definitions and [Analytics testing](analytics-testing.md) for test execution details.
