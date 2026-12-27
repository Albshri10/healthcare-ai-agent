# Analytics Testing

**Project:** Agentic AI Healthcare Analytics and Decision Support System\
**Scope:** Phases 06.09-06.10 - Extended Healthcare KPIs and Code Refactoring & Optimization\
**Verified baseline:** 2026-12-14\
**Status:** Post-refactoring verification complete; all 81 tests passed in the project environment.

## 1. Purpose

The permanent test suite protects the ingestion validators, reusable mathematical functions, healthcare KPI calculations and central analytics engine against regressions. It separates database-independent tests from opt-in tests of the live PostgreSQL pipeline.

See [KPI catalog](kpi-catalog.md) for analytical definitions and [Analytics architecture](analytics-architecture.md) for data flow and SQL dependencies.

## 2. Test inventory

The suite uses Python's standard-library `unittest`, including `subTest` for related cases and `unittest.mock` for controlled dependencies. NumPy and pandas provide numerical and DataFrame assertions. No additional testing package is required.

| File in `tests/` | Test methods | Live database required | Responsibility |
|---|---:|---|---|
| `test_ingestion_validation.py` | 7 | No | CSV validation, duplicate keys and columns, future years, negative counts and invalid nationality labels. |
| `test_analytics_metrics.py` | 19 | No | Percentage, YoY, CAGR, historical index, CR3 and HHI; invalid inputs and undefined cases. |
| `test_primary_kpis.py` | 12 | No | All seven primary outputs, reconciliation, zero totals, single-year CAGR, column order and input integrity. |
| `test_secondary_kpis.py` | 18 | No | All 49 secondary outputs, hospital flows and service indicators, governmental and private graduates, private workforce, invalid inputs and zero counts. |
| `test_advanced_kpis.py` | 9 | No | Concentration, nationality share gaps and hospital flow share gaps; future years, zero totals, invalid inputs, deterministic lineage ordering and input integrity. |
| `test_kpi_engine.py` | 6 | No | All 59 output contracts, direct-calculator agreement, orchestration order, one loader invocation, input integrity and fail-fast behavior. |
| `test_analytics_integration.py` | 6 | Yes (opt-in) | Real database retrieval, historical regression baseline and reconciliation of analytical outputs against the loaded source snapshot. |
| `test_validation_reuse.py` | 4 | No | Per-invocation validator call counts, comparison reuse, changed-input rejection and recovery. |
| **Total** | **81** | **75 offline; 6 live** | |

Counts refer to test methods, not individual assertions or parameterized subtests. They are not a code coverage percentage.

## 3. Running tests

Run from the project root using the project's activated Python virtual environment. Install the project's existing requirements if the environment has not been prepared. The commands below are for Windows PowerShell.

### 3.1 Database-independent suite

```powershell
Remove-Item Env:RUN_ANALYTICS_INTEGRATION -ErrorAction SilentlyContinue
python -m unittest discover -s tests -p "test_*.py" -v
```

With the current inventory, discovery should report 81 tests with six skipped and no failures or errors (`OK (skipped=6)`). The 75 database-independent methods execute. The skip is intentional: the live suite is enabled only when `RUN_ANALYTICS_INTEGRATION` is exactly `1`.

To run a single test file, for example:

```powershell
python -m unittest discover -s tests -p "test_advanced_kpis.py" -v
```

### 3.2 Full suite with PostgreSQL

Ensure that the configured database is reachable, the approved datasets have been ingested and the existing connection configuration is available. On the current Windows/WSL development setup, keep an Ubuntu session open. In a separate PowerShell terminal at the project root:

```powershell
$env:RUN_ANALYTICS_INTEGRATION = "1"
try {
    python -m unittest discover -s tests -p "test_*.py" -v
} finally {
    Remove-Item Env:RUN_ANALYTICS_INTEGRATION -ErrorAction SilentlyContinue
}
```

Expected current result: `Ran 81 tests` followed by `OK`, with no skipped tests, failures or errors. The exit code must indicate success; a failed or skipped live suite is not a successful full validation. The `finally` block clears the opt-in setting even if execution is interrupted by a terminating PowerShell error. When automating these commands, propagate Python's nonzero exit code explicitly.

To run only the live integration tests, use the same environment flag with discovery pattern `test_analytics_integration.py`.

## 4. Live integration design

The integration class captures the datasets returned by the real loader while invoking `run_all_kpis()`. It uses a shared snapshot created in `setUpClass` for its six test methods. It does not mock away the database connection. The engine's query layer uses a read-only, repeatable-read transaction, and the tests do not intentionally modify database records.

| Test method | Verified property |
|---|---|
| `test_single_load_and_source_coverage` | One loader invocation; four primary and ten secondary input datasets; nonempty DataFrames, unique columns and nonmissing years. |
| `test_output_contract` | Three output groups with 7, 49 and 3 DataFrames; nonempty outputs, unique columns and no fully duplicated rows. |
| `test_annual_totals_against_database` | Annual counts reconcile against the loaded source data; alternate hospital and private workforce perspectives reconcile independently. |
| `test_2024_regression_baseline` | Seven previously verified historical totals are preserved. |
| `test_advanced_concentration_reconciliation` | Ten concentration distributions have matching annual group counts and total counts. |
| `test_advanced_nationality_and_flow_reconciliation` | Six nationality distributions reconcile annual Saudi and overall counts and shares; hospital flow counts and shares reconcile against cluster-level source aggregates. |

A single loader invocation does not mean a single SQL query. The integration tests verify the returned snapshot, not a separate second database read. The optimized validation-call contract is covered independently by `test_validation_reuse.py`.

### 4.1 Validation reuse and ordering regression

| Test method | Verified property |
|---|---|
| `test_primary_validators_run_once_per_domain` | One inpatient validator and one PHC workforce validator invocation, four shared table validations, seven outputs. |
| `test_secondary_validators_run_once_per_domain` | Admissions and discharges each validated once; the other four secondary domains each validated once; ten shared table validations; one service indicator comparison; 49 outputs. |
| `test_primary_revalidates_changed_inputs` | Negative inpatient count rejected by both engine and standalone calculator; restored input reproduces original results exactly. |
| `test_secondary_revalidates_changed_inputs` | Negative private workforce count rejected by both engine and standalone calculator; restored input reproduces original results exactly. |

The existing `test_order_and_input_integrity` in `test_advanced_kpis.py` was strengthened without adding another test method. It reverses input row and column order and compares all three advanced output frames directly, including source lineage, without normalizing the results. It also checks that the original input DataFrames remain unchanged.

## 5. Verified historical regression reference

The following 2024 totals are pinned in the integration tests. All are counts, but the populations and events differ; do not add them together or treat them as directly interchangeable.

| Output key | Measure | Verified 2024 value |
|---|---|---:|
| `inpatients_annual` | Total inpatients across reported health sectors | 3,630,334 |
| `phc_workforce_annual` | Total MoH primary healthcare workforce | 41,199 |
| `moh_admissions_annual` | Total admissions in MoH health clusters | 1,876,723 |
| `moh_discharges_annual` | Total discharges in MoH health clusters | 1,873,584 |
| `governmental_graduates_annual` | Total governmental health graduates | 18,430 |
| `private_graduates_annual` | Total reported private health graduates | 3,680 |
| `private_workforce_annual` | Total private healthcare workforce | 263,740 |

Private graduate totals include reported counts from ambiguous repeated institution names; the institution-ranking exclusions do not remove those counts from the reported total. Private workforce regional and facility views represent alternative distributions of the same population, not additive populations.

The current verified analytical inventory is 59 outputs and 1,294 rows (73 primary, 1,084 secondary, 137 advanced). These row counts describe the existing dataset snapshot only. The integration tests do not freeze total row counts; a valid additional year can increase them without changing the output keys. A correction to historical source data requires a verified, documented revision before changing a pinned reference value.

## 6. Verified execution history

Recorded from successful project-terminal output, starting with the pre-refactoring runs on 2026-12-14:

| Run | Executed tests | Result | Observed duration |
|---|---:|---|---:|
| Ingestion and mathematical metrics | 26 | OK | 0.079 s |
| Added primary KPIs | 38 | OK | 0.359 s |
| Added secondary KPIs | 56 | OK | 2.158 s |
| Added advanced KPIs | 65 | OK | 2.400 s |
| Added KPI engine | 71 | OK | 3.744 s |
| Full suite, live PostgreSQL enabled (pre-refactoring) | 77 | OK, no skips | 4.944 s |
| After secondary module separation | 77 | OK, no skips | 5.199 s |
| After validation reuse and four new tests | 81 | OK, no skips | 5.255 s |
| Final suite after deterministic lineage update | 81 | OK, no skips | 5.242 s |

The initial live-suite attempt failed in class setup with a refused connection to `127.0.0.1:8766`; the 71 offline tests passed. After restoring connectivity, all six live methods and all 71 offline methods passed. No analytics code changes were required to restore the connection.

These times are observations, not formal performance benchmarks or guaranteed runtime targets.

### 6.1 Full DataFrame regression verification

A temporary, locally generated reference stored the original input DataFrames, all output DataFrames and timing observations outside the repository. Both the module separation and the validation optimization matched all 59 outputs and 1,294 rows exactly against that reference. The optimization comparison passed on each of three runs.

The final regression verification compared all 59 DataFrames again, using `pandas.testing.assert_frame_equal` with `check_dtype=True`, `check_exact=True` and `check_like=False`. Only the historical lineage representation in `healthcare_concentration` and `nationality_share_gap` was sorted to match the deliberate new ordering contract. No numerical values, lineage fields or source values were excluded from comparison. The final result was 7/7 primary, 49/49 secondary, 3/3 advanced and 1,294/1,294 rows matched. This is a verified result on the saved snapshot, not an exhaustive test of every future dataset.

The temporary pickle is a local regression artifact, not a project dependency or a permanent backup. Do not load pickle files from untrusted sources. The artifact can be removed after verification and documentation review.

### 6.2 Isolated calculation benchmark

| Metric | Original | After validation reuse |
|---|---:|---:|
| Run 1 | 1.1415 s | 0.6668 s |
| Run 2 | 1.0563 s | 0.6375 s |
| Run 3 | 1.0640 s | 0.6340 s |
| Median | 1.0640 s | 0.6375 s |
| Shared primary table validator calls | 13 | 4 |
| Shared secondary table validator calls | 80 | 10 |

The observed reduction in calculation time was 40.08%, equivalent to a 1.67x speedup. Both timing samples used the same saved dataset snapshot with database loading mocked out. Timed intervals cover `run_all_kpis()` calculations, not regression assertions, profiling, or database access. Original database loading took 0.1234 s separately. This three-run benchmark was performed before the subsequent deterministic lineage ordering change; that change was regression-tested but not separately benchmarked. Validator counts after optimization are enforced by the new tests. Full-suite times are not directly comparable measures of engine throughput because the suite includes independent calculator calls and four additional test methods.

## 7. Troubleshooting the local Windows/WSL connection

For the current local configuration, PostgreSQL 16 runs in Ubuntu-24.04 on port 5432; Windows connects through local port 8766. These are environment-specific values, not mandatory deployment ports.

If the live tests fail with `WinError 10061` or a pg8000 connection error:

1. In PowerShell, check the Windows endpoint:
   ```powershell
   Test-NetConnection -ComputerName 127.0.0.1 -Port 8766
   ```
2. Check the PostgreSQL cluster status:
   ```powershell
   wsl -d Ubuntu-24.04 -- pg_lsclusters
   ```
3. If PostgreSQL is online but the Windows endpoint is unavailable, open Ubuntu in a separate terminal and leave that session running:
   ```powershell
   wsl -d Ubuntu-24.04
   ```
4. Repeat the Windows endpoint check in PowerShell. If `TcpTestSucceeded` is `True`, rerun the full suite. If not, inspect the existing forwarding/listener configuration before changing database settings.

This procedure restored connectivity in the verified run. It is not proof of the underlying relay implementation or a universal fix. A successful TCP check alone does not verify authentication or query execution. Do not expose database credentials or change connection settings merely to make a failed test disappear.

## 8. Regression policy for refactoring and future development

- Establish a passing baseline before changing calculation or validation code.
- Preserve the public engine interface, all 59 output keys, measurement semantics, scope, source lineage and existing invalid-input behavior unless a deliberate change is documented and reviewed.
- Run the offline suite after each focused change and the full live suite before accepting the final refactoring or a release.
- Add targeted tests for newly identified defects or new behavior. Do not weaken assertions solely to obtain a passing run.
- Compare complete pre- and post-refactoring output DataFrames on a common data snapshot, including values, column names, types, missingness and source metadata. This stronger regression comparison was completed for the saved refactoring snapshot (see section 6.1); repeat it when future changes warrant full-output verification.
- Measure performance separately under comparable conditions; elapsed test-suite times are not a substitute for an engine benchmark.
- Keep fixtures synthetic for offline tests and preserve the original raw files. No test should require personal patient records.
- Maintain documentation and test expectations together when approved data contracts or public interfaces change.

## 9. Known limitations and future maintenance

Passing all 81 methods demonstrates success on the specified cases, not exhaustive line or branch coverage or guaranteed correctness on every future source format. No coverage-tool measurement or continuous-integration workflow is claimed here. The live tests verify selected aggregate baselines and output contracts, not every historical output cell independently.

The secondary module separation, per-invocation validation reuse and deterministic advanced lineage ordering are implemented and regression-verified. Shared fixture organization may be revisited if it becomes a maintenance issue; no new fixture framework is required by the current suite. Keep the execution history as a historical reference, rerun the appropriate suites after future changes, and update this document when the test inventory or contracts change.
