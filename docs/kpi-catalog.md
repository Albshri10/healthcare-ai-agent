# Healthcare KPI Catalog

**Project:** Agentic AI Healthcare Analytics and Decision Support System\
**Scope:** Phase 06.09 — Extended Healthcare KPIs; Phase 06.10 — Code Refactoring & Optimization\
**Baseline verified:** 2026-12-14\
**Status:** Post-refactoring implementation reference; final regression verification passed.

## 1. Purpose and output contract

`src/analytics/kpi_engine.py` exposes `run_all_kpis()`, returning a nested dictionary of pandas DataFrames: `primary`, `secondary`, and `advanced`. The names below are exact output keys, not PostgreSQL table names. The source names in the catalog are analytical dataset keys loaded by `src/analytics/queries.py`, or base KPI keys for advanced outputs. Physical SQL mappings belong in the architecture documentation. The catalog describes analytical outputs, not 59 independent measures or 59 physical database tables.

| Section | Output tables | Baseline rows | Observed year coverage |
|---|---:|---:|---|
| Primary | 7 | 73 | 2020–2024 |
| Secondary | 49 | 1,084 | 2024 |
| Advanced | 3 | 137 | Depends on input distribution |
| Total | 59 | 1,294 | Mixed |

Row counts describe the verified dataset snapshot, not fixed limits. Do not add rows across outputs to obtain a healthcare population total. A CAGR row describes an interval, not a calendar-year observation. Future years require valid source data under the existing contracts; a new source schema may need a new adapter.

## 2. Calculation and interpretation rules

| Measure | Definition | Unit / behavior |
|---|---|---|
| Count | Sum mutually exclusive detail records for the specified group and period | `count`; not necessarily unique people |
| Share | 100 × group count / comparable parent total | `percent`; undefined for zero denominator |
| YoY | 100 × (current − previous) / previous | `percent`; only consecutive years, undefined if previous zero or missing |
| Historical index | 100 × current / base-year value | Index (base = 100); defaults to earliest observed year; undefined for zero or missing base |
| CAGR | 100 × ((end / start)^(1 / elapsed years) − 1) | `percent`; elapsed calendar years, not number of observations; undefined for zero start or zero elapsed years |
| Rank | Descending count, minimum rank for ties | Ordinal; undefined for zero annual total (or zero eligible total for private institution ranking) |
| Reference difference | Observed − published reference | `percentage_points` for percent; otherwise same original unit |
| CR3 | 100 × sum of top three fractional group shares | `percent`; intentionally undefined when group count ≤ 3 or total = 0 |
| HHI | Sum of squared fractional group shares | `dimensionless`, 0–1; undefined for zero total; interpret alongside group count |
| Nationality gap | Group Saudi share − annual Saudi share | `percentage_points`; weighted annual benchmark |
| Hospital flow gap | Cluster admission share − cluster discharge share | `percentage_points`; separate annual denominators |

Missing or undefined calculations are represented by NaN (or nullable NA for ranks), not zero. Percent and percentage points are different units. Use full numerical precision for calculations and round only for presentation. Counts, rates, days, and turnovers must not be combined into a direct ratio without an explicitly justified compatible denominator and scope.

## 3. Source families and scope

| Analytical input keys | Scope | Source lineage policy |
|---|---|---|
| `inpatients_by_sector`, `inpatients_total`, `inpatients_admission_rate` | KSA hospitals - all health sectors | Processed source filenames; legacy file mapping in `data_lineage_legacy.json` |
| `phc_workforce` | MoH primary healthcare centers | Processed source filenames; legacy file mapping |
| `moh_admissions_by_gender`, `moh_admissions_by_nationality`, `moh_discharges_by_gender`, `moh_discharges_by_nationality` | MoH health clusters | Source filename, SHA256, source row; reconcile demographic perspectives separately for each flow |
| `moh_service_indicators_by_cluster`, `moh_service_indicators_reference` | MoH health clusters / MoH published indicator | Both cluster and reference file/hash/row identities |
| `governmental_health_graduates` | Governmental health colleges | File/hash; original and analytical institution names |
| `private_health_graduates` | Private health colleges | File/hash; institution block and source-row identity in inputs; ambiguity retained |
| `private_workforce_by_region`, `private_workforce_by_facility` | Private healthcare workforce | File/hash; facility outputs also carry reference file/hash linking to regional source |

Primary source lineage is file-level; the legacy mapping does not independently prove each transformation. Secondary source metadata identifies recorded sources; a stored hash is not a fresh verification of file bytes. Advanced outputs preserve inherited source metadata in `source_lineage` or flow-specific lineage fields. The concentration and nationality share gap outputs now sort lineage field names; concentration also sorts unique lineage values by their representation (`repr`). This makes the outer lineage ordering deterministic for the validated inputs without removing source metadata. Hospital flow share gap retains the existing flow-specific lineage fields. Always retain relevant source, scope and unit fields when presenting a result.

## 4. Complete output catalog

Grain describes the business key within each output, not every column in the DataFrame. Source keys joined by `+` indicate inputs used for calculation and/or validation, not permission to sum those datasets. The source family and shared calculation rules above apply to all corresponding rows below.

### Primary outputs

| Output key | Grain | Inputs | Definition |
|---|---|---|---|
| `inpatients_annual` | year | inpatients_by_sector + inpatients_total + inpatients_admission_rate | Reported total inpatient count; published admissions per 100 persons; YoY growth and historical index of total count. |
| `inpatients_sector` | year, sector_name | inpatients_by_sector + inpatients_total + inpatients_admission_rate | Sector count and reported annual total; sector share = sector count / annual total × 100. |
| `inpatients_cagr` | aggregation_level, sector_name | inpatients_by_sector + inpatients_total + inpatients_admission_rate | CAGR of national total and each sector from first to last observed year; includes endpoints, elapsed years and observed years. |
| `phc_workforce_annual` | year | phc_workforce | Sum of detail workforce counts; annual YoY growth and historical index. |
| `phc_workforce_nationality` | year | phc_workforce | Saudi and non-Saudi counts and total; each nationality count / annual total × 100. |
| `phc_workforce_category` | year, category_name | phc_workforce | Category counts by nationality and total; category share of annual total; nationality shares within category. |
| `phc_workforce_cagr` | aggregation_level, group_name | phc_workforce | CAGR for total workforce, each nationality and each occupational category; first and last observed annual counts. |

### Secondary outputs

| Output key | Grain | Inputs | Definition |
|---|---|---|---|
| `moh_admissions_annual` | year | moh_admissions_by_gender + moh_admissions_by_nationality | Annual admissions count from one reconciled demographic perspective; cluster count. |
| `moh_admissions_cluster` | year, health_cluster_name | moh_admissions_by_gender + moh_admissions_by_nationality | Cluster admissions count / annual admissions count × 100; both counts retained. |
| `moh_admissions_gender_annual` | year, gender_name | moh_admissions_by_gender + moh_admissions_by_nationality | Gender-specific admissions count and share of the annual total; use gender source for breakdown, reconcile both sources first. |
| `moh_admissions_gender_cluster` | year, health_cluster_name, gender_name | moh_admissions_by_gender + moh_admissions_by_nationality | Gender-specific admissions count and share of the cluster total; use gender source for breakdown, reconcile both sources first. |
| `moh_admissions_nationality_annual` | year, nationality_name | moh_admissions_by_gender + moh_admissions_by_nationality | Nationality-specific admissions count and share of the annual total; use nationality source for breakdown, reconcile both sources first. |
| `moh_admissions_nationality_cluster` | year, health_cluster_name, nationality_name | moh_admissions_by_gender + moh_admissions_by_nationality | Nationality-specific admissions count and share of the cluster total; use nationality source for breakdown, reconcile both sources first. |
| `moh_discharges_annual` | year | moh_discharges_by_gender + moh_discharges_by_nationality | Annual discharges count from one reconciled demographic perspective; cluster count. |
| `moh_discharges_cluster` | year, health_cluster_name | moh_discharges_by_gender + moh_discharges_by_nationality | Cluster discharges count / annual discharges count × 100; both counts retained. |
| `moh_discharges_gender_annual` | year, gender_name | moh_discharges_by_gender + moh_discharges_by_nationality | Gender-specific discharges count and share of the annual total; use gender source for breakdown, reconcile both sources first. |
| `moh_discharges_gender_cluster` | year, health_cluster_name, gender_name | moh_discharges_by_gender + moh_discharges_by_nationality | Gender-specific discharges count and share of the cluster total; use gender source for breakdown, reconcile both sources first. |
| `moh_discharges_nationality_annual` | year, nationality_name | moh_discharges_by_gender + moh_discharges_by_nationality | Nationality-specific discharges count and share of the annual total; use nationality source for breakdown, reconcile both sources first. |
| `moh_discharges_nationality_cluster` | year, health_cluster_name, nationality_name | moh_discharges_by_gender + moh_discharges_by_nationality | Nationality-specific discharges count and share of the cluster total; use nationality source for breakdown, reconcile both sources first. |
| `moh_service_indicator_comparison` | year, health_cluster_name, indicator_code | moh_service_indicators_by_cluster + moh_service_indicators_reference | Observed cluster value minus published MoH reference; signed difference with compatible unit; above/equal/below reference status. |
| `moh_service_indicator_reference` | year, indicator_code | moh_service_indicators_by_cluster + moh_service_indicators_reference | Validated published MoH reference value, not a recalculated mean. |
| `moh_service_indicator_summary` | year, indicator_code | moh_service_indicators_by_cluster + moh_service_indicators_reference | Unweighted cluster min/max, mean, median, population SD, range, quartiles, IQR, tied extrema, and comparison counts; reference retained. |
| `governmental_graduates_annual` | year | governmental_health_graduates | Total graduates; normalized and original institution counts, specialty coverage and source record count. |
| `governmental_graduates_institution` | year, institution_analytical_name | governmental_health_graduates | Normalized institution count, share of annual graduates and descending rank; original institution names retained. |
| `governmental_graduates_specialty` | year, specialty_group | governmental_health_graduates | Specialty group count, share of annual graduates and descending rank. |
| `governmental_graduates_gender_annual` | year, gender_name | governmental_health_graduates | Gender count and share of annual total. |
| `governmental_graduates_gender_specialty` | year, specialty_group, gender_name | governmental_health_graduates | Gender count and share of specialty total. |
| `governmental_graduates_nationality_annual` | year, nationality_name | governmental_health_graduates | Nationality count and share of annual total. |
| `governmental_graduates_nationality_specialty` | year, specialty_group, nationality_name | governmental_health_graduates | Nationality count and share of specialty total. |
| `governmental_graduates_joint_annual` | year, gender_name, nationality_name | governmental_health_graduates | Joint count and share of annual total. |
| `governmental_graduates_joint_specialty` | year, specialty_group, gender_name, nationality_name | governmental_health_graduates | Joint count and share of specialty total. |
| `private_graduates_annual` | year | private_health_graduates | Total reported graduates, eligible and ambiguous counts, source block/program inventory. |
| `private_graduates_institution` | year, institution_block_row, institution_name | private_health_graduates | Reported block count and share of all reported graduates; rank only eligible blocks when eligible annual total is positive. |
| `private_graduates_program` | year, program | private_health_graduates | Reported program count, eligible and ambiguous counts, share of all reported graduates and descending rank. |
| `private_graduates_gender_annual` | year, gender_name | private_health_graduates | Gender count and share of annual total; eligible and ambiguous counts retained. |
| `private_graduates_gender_program` | year, program, gender_name | private_health_graduates | Gender count and share of program total; eligible and ambiguous counts retained. |
| `private_graduates_nationality_annual` | year, nationality_name | private_health_graduates | Nationality count and share of annual total; eligible and ambiguous counts retained. |
| `private_graduates_nationality_program` | year, program, nationality_name | private_health_graduates | Nationality count and share of program total; eligible and ambiguous counts retained. |
| `private_graduates_joint_annual` | year, gender_name, nationality_name | private_health_graduates | Joint count and share of annual total; eligible and ambiguous counts retained. |
| `private_graduates_joint_program` | year, program, gender_name, nationality_name | private_health_graduates | Joint count and share of program total; eligible and ambiguous counts retained. |
| `private_workforce_annual` | year | private_workforce_by_region + private_workforce_by_facility | Annual workforce count from region perspective only, reconciled against facility perspective; region, facility and category coverage. |
| `private_workforce_region` | year, region_name | private_workforce_by_region + private_workforce_by_facility | Region workforce count, share of annual total and descending rank; use region perspective. |
| `private_workforce_facility` | year, facility_type_name | private_workforce_by_region + private_workforce_by_facility | Facility workforce count, share of annual total and descending rank; use facility perspective. |
| `private_workforce_category` | year, category_name | private_workforce_by_region + private_workforce_by_facility | Category workforce count, share of annual total and descending rank; use region perspective. |
| `private_workforce_gender_annual` | year, gender_name | private_workforce_by_region + private_workforce_by_facility | Gender workforce count and share of annual total; use region perspective. |
| `private_workforce_gender_region` | year, region_name, gender_name | private_workforce_by_region + private_workforce_by_facility | Gender workforce count and share of region total; use region perspective. |
| `private_workforce_gender_facility` | year, facility_type_name, gender_name | private_workforce_by_region + private_workforce_by_facility | Gender workforce count and share of facility total; use facility perspective. |
| `private_workforce_gender_category` | year, category_name, gender_name | private_workforce_by_region + private_workforce_by_facility | Gender workforce count and share of category total; use region perspective. |
| `private_workforce_nationality_annual` | year, nationality_name | private_workforce_by_region + private_workforce_by_facility | Nationality workforce count and share of annual total; use region perspective. |
| `private_workforce_nationality_region` | year, region_name, nationality_name | private_workforce_by_region + private_workforce_by_facility | Nationality workforce count and share of region total; use region perspective. |
| `private_workforce_nationality_facility` | year, facility_type_name, nationality_name | private_workforce_by_region + private_workforce_by_facility | Nationality workforce count and share of facility total; use facility perspective. |
| `private_workforce_nationality_category` | year, category_name, nationality_name | private_workforce_by_region + private_workforce_by_facility | Nationality workforce count and share of category total; use region perspective. |
| `private_workforce_joint_annual` | year, gender_name, nationality_name | private_workforce_by_region + private_workforce_by_facility | Joint workforce count and share of annual total; use region perspective. |
| `private_workforce_joint_region` | year, region_name, gender_name, nationality_name | private_workforce_by_region + private_workforce_by_facility | Joint workforce count and share of region total; use region perspective. |
| `private_workforce_joint_facility` | year, facility_type_name, gender_name, nationality_name | private_workforce_by_region + private_workforce_by_facility | Joint workforce count and share of facility total; use facility perspective. |
| `private_workforce_joint_category` | year, category_name, gender_name, nationality_name | private_workforce_by_region + private_workforce_by_facility | Joint workforce count and share of category total; use region perspective. |

### Advanced outputs

| Output key | Grain | Inputs | Definition |
|---|---|---|---|
| `healthcare_concentration` | year, source_section, source_kpi | 10 base KPI distributions (see below) | CR3 = sum of three largest group shares × 100; HHI = sum of squared fractional shares; count total and group count retained. |
| `nationality_share_gap` | year, source_section, source_kpi, group_name | 6 base KPI distributions (see below) | Saudi group count / group total × 100 minus annual Saudi count / annual total × 100, in percentage points. |
| `hospital_flow_share_gap` | year, health_cluster_name | moh_admissions_cluster + moh_discharges_cluster | Admission share minus discharge share, in percentage points; match year, cluster, scope and unit; retain both counts, totals and sources. |

## 5. Advanced output dependencies

### 5.1 Concentration (10 distributions)

| Source section | KPI key | Group dimension | Count column |
|---|---|---|---|
| primary | `inpatients_sector` | `sector_name` | `inpatient_count` |
| primary | `phc_workforce_category` | `category_name` | `category_workforce` |
| secondary | `moh_admissions_cluster` | `health_cluster_name` | `admissions_count` |
| secondary | `moh_discharges_cluster` | `health_cluster_name` | `discharges_count` |
| secondary | `governmental_graduates_institution` | `institution_analytical_name` | `graduate_count` |
| secondary | `governmental_graduates_specialty` | `specialty_group` | `graduate_count` |
| secondary | `private_graduates_program` | `program` | `graduate_count` |
| secondary | `private_workforce_region` | `region_name` | `workforce_count` |
| secondary | `private_workforce_facility` | `facility_type_name` | `workforce_count` |
| secondary | `private_workforce_category` | `category_name` | `workforce_count` |

Do not mix distributions or count them together. A high HHI indicates concentration of the selected count distribution, not proof of monopoly, shortage or inefficiency. CR3 applicability is a project convention, not a mathematical requirement. HHI is not normalized by group count.

### 5.2 Nationality share gap (6 distributions)

| Source section | KPI key | Group dimension |
|---|---|---|
| primary | `phc_workforce_category` | `category_name` |
| secondary | `moh_admissions_nationality_cluster` | `health_cluster_name` |
| secondary | `moh_discharges_nationality_cluster` | `health_cluster_name` |
| secondary | `private_workforce_nationality_region` | `region_name` |
| secondary | `private_workforce_nationality_facility` | `facility_type_name` |
| secondary | `private_workforce_nationality_category` | `category_name` |

The annual Saudi share is calculated from sums of group counts within each source distribution and year, not from the simple mean of group percentages. Positive gaps mean above that distribution's annual share; negative gaps mean below it. Workforce nationality shares are descriptive, not regulatory Saudization compliance. For hospital flows they describe nationality of reported events, not staff. A standalone advanced function assumes complete base KPI coverage; use the validated engine outputs and reconciliation tests.

### 5.3 Hospital flow share gap

Match `moh_admissions_cluster` and `moh_discharges_cluster` by year, cluster, scope and unit. Use separate annual admission and discharge totals. Positive values mean the cluster contributes a larger share of admissions than discharges. The sum of defined gaps across a complete year is approximately zero. It is not an occupancy, backlog, patient census or efficiency measure.

## 6. Hospital service indicator units

| Code | Published label | Unit | Difference unit |
|---|---|---|---|
| `alos_days` | ALOS (days) | `days` | `days` |
| `bor_icu` | BOR for ICUs (ICU) | `percent` | `percentage_points` |
| `bor_nicu` | BOR for ICUs (NICU) | `percent` | `percentage_points` |
| `bor_overall` | BOR % | `percent` | `percentage_points` |
| `bor_picu` | BOR for ICUs (PICU) | `percent` | `percentage_points` |
| `btr_monthly` | BTR / month | `turnovers_per_bed_per_month` | `turnovers_per_bed_per_month` |

Published reference label: `MOH Indicator`. Cluster summaries use unweighted descriptive statistics, not a national bed-weighted rate. Reference comparisons use an absolute equality tolerance of 1e-9. Above/below a published reference is descriptive, not a clinical target or a performance judgement.

## 7. Domain-specific guardrails

- **Inpatients:** admission rate uses `admissions_per_100_persons`, not an interchangeable count or percent. Sector counts reconcile to the reported annual total. Do not add the total to the sector rows.
- **PHC workforce:** MoH primary healthcare centers only; not all hospital staff or all Saudi healthcare workforce. The six detailed occupational categories exclude overlapping combined categories. Do not divide national inpatient counts by PHC workforce as a hospital workload or capacity metric.
- **Hospital flows:** gender and nationality tables describe the same events. Never add them together; no joint gender-by-nationality distribution is supported. Admissions and discharges are different flows, not necessarily unique or matched patients.
- **Governmental graduates:** seven reported specialty groups; `Al Baha university` maps analytically to `Al Baha University` while retaining source labels. Reject overlapping normalized records.
- **Private graduates:** repeated normalized institution names are flagged `ambiguous_repeated_name`; do not merge blocks or assert that they are duplicate records. Reported totals include ambiguous records. Institution ranks exclude ambiguous blocks; program shares/ranks include all reported counts. Do not assume program labels align with governmental specialty groups.
- **Private workforce:** regional and facility tables describe the same workforce population. Reconcile by year, category, gender and nationality, then use one perspective per output. Do not add the perspectives or infer region-by-facility cross-tabulations. Region labels are source-defined, not a claim about the 13 administrative regions.
- **Time coverage:** secondary sources currently provide 2024 only. No trend, growth or forecasting claim is supported from one observed year alone. The primary series has five annual observations, which also limits forecasting reliability.
- **AI agent:** select an exact output by question, scope, grain, period and unit. Cite the recorded source metadata, explain limitations and refuse unsupported joins or invented metrics. Outputs are descriptive/diagnostic evidence, not medical advice or autonomous operational decisions.

## 8. Verified 2024 regression reference

| Output key | Count field | Verified value |
|---|---|---:|
| `inpatients_annual` | `total_inpatients` | 3,630,334 |
| `phc_workforce_annual` | `total_workforce` | 41,199 |
| `moh_admissions_annual` | `total_admissions` | 1,876,723 |
| `moh_discharges_annual` | `total_discharges` | 1,873,584 |
| `governmental_graduates_annual` | `total_graduates` | 18,430 |
| `private_graduates_annual` | `total_reported_graduates` | 3,680 |
| `private_workforce_annual` | `total_workforce` | 263,740 |

These are separate scope-specific checks, not quantities to sum. Private graduate totals include 3,447 eligible and 233 ambiguous graduates at the verified snapshot. All 81 permanent tests passed (75 database-independent tests and six opt-in PostgreSQL integration tests) in the final project-environment run, with no failures or skips, in 5.242 seconds. The final regression comparison matched all 59 outputs and 1,294 rows against the pre-refactoring snapshot, including exact numerical values, dtypes, row and column ordering, and source metadata after normalizing only the historical lineage ordering in the two affected advanced outputs. These tests do not establish exhaustive code coverage.

## 9. Maintenance

Update this catalog whenever output definitions, keys, dimensions, units, source mappings or validation policies change. Preserve backward compatibility or document intentional breaking changes. Re-run the permanent unit and integration tests after changes. Phase 06.10 completed the secondary module split, validation reuse within each engine execution, and deterministic advanced lineage ordering. Public output keys, definitions, units and analytical safeguards remain unchanged. Standalone public calculators retain their validation behavior. The median calculation time decreased from 1.0640 s to 0.6375 s (40.08% reduction; 1.67x speedup) on the same input snapshot over three runs per configuration, excluding database loading and measured before the final lineage-ordering adjustment. See [Analytics architecture](analytics-architecture.md) and [Analytics testing](analytics-testing.md) for implementation, benchmark and regression details. The catalog documents current analytical behavior; forecasting, dashboards and AI-agent integrations remain separate development stages.
