# Annual healthcare forecasts

The engine estimates one year beyond the last observed year for each of two healthcare counts. The current histories end in 2024. **Both 2025 figures are exploratory estimates.** The project has no observed 2025 values for these targets.

| Target and population | 2024 observed | 2025 estimate, rounded | Selected model |
|---|---:|---:|---|
| Inpatients in Saudi hospitals across all health sectors | 3,630,334 | **3,482,651** | Simple exponential smoothing |
| Workforce in Ministry of Health primary healthcare (PHC) centers | 41,199 | **44,666** | Historical mean |

The two counts cover different healthcare settings. Dividing one by the other would give a misleading measure of hospital workload. Keep the populations separate in reports and agent responses.

Each series has five observations. The same three test years informed model selection and the error scores below. Future accuracy remains unverified. The engine provides point estimates only. These results cannot establish staffing needs, causes of change or clinical risk.

## 1. Running the engine

Run the Python examples from the repository root with the project environment active. Database access uses the existing PostgreSQL configuration. Choose the entry point that fits the work already in progress.

### Forecasts only

```python
from src.forecasting.forecasting_engine import run_forecasting

forecasts = run_forecasting()
```

This path calls `load_primary_data()` once to retrieve the four primary datasets. It computes only the two required annual KPI tables. A single load can include several SQL queries.

### Forecasts alongside analytics

```python
from src.analytics.kpi_engine import run_all_kpis
from src.forecasting.forecasting_engine import run_forecasting

analytics = run_all_kpis()
forecasts = run_forecasting(primary_kpis=analytics["primary"])
```

If `analytics` already exists, reuse it directly. Passing the primary group avoids an additional database load and leaves the KPI tables unchanged. Forecasts remain separate from the 59 analytical outputs.

### Displaying results safely

```python
for target, row in forecasts.items():
    print(f"{target} | {row['scope']} | {row['forecast_year']}")
    if row["status"] == "forecasted":
        print(f"Exploratory estimate: {row['forecast_value']:,.0f} {row['unit']}")
        print(f"Model: {row['selected_model']}")
    else:
        print(f"Estimate withheld: {row['reason']}")
    print(row["limitation"])
```

Use `status` to decide whether to show a value. A selected model can remain in the audit record even when its final estimate fails validation. Preserve the full precision of `forecast_value` for downstream calculations and round only when displaying counts.

## 2. Inputs and validation

| Target key | Input in the primary KPI group | Processed source |
|---|---|---|
| `total_inpatients` | `inpatients_annual` → `total_inpatients` | `inpatients_total.csv` |
| `total_workforce` | `phc_workforce_annual` → `total_workforce` | `workforce_detail.csv` |

The inpatient series uses the published total once. Sector breakdowns and the admission rate per 100 people stay outside the forecast. The workforce series uses the annual total calculated from validated PHC detail. The seven sources with only one observed year remain available for descriptive analytics.

[Data preparation](../src/forecasting/data_preparation.py) selects columns by name and sorts each series independently. Each row carries `year`, `value`, `unit`, `scope` and `source_files`. Years must be positive, unique and consecutive. Counts must be finite, nonnegative integers. The unit must be `count`, the scope must match the target and source names must be present.

Missing columns, duplicate years, gaps and invalid observations raise `ValueError`. The engine does not fill missing years. Valid but short histories follow the abstention rules in section 4. When compatible annual observations arrive, each target advances from its own latest year.

See the [KPI catalog](kpi-catalog.md) for measure definitions and the [analytics architecture](analytics-architecture.md) for database inputs and validation.

## 3. Historical evaluation

[Candidate models](../src/forecasting/models.py) use the same training rows for each one-year forecast.

| Model key | How it estimates the next count |
|---|---|
| `naive` | Carries the last observed count forward as the baseline. |
| `historical_mean` | Gives equal weight to all observed counts in the training window. |
| `linear_regression` | Fits a straight line to the count against consecutive time indices starting at zero, then extrapolates one step. |
| `simple_exponential_smoothing` | Starts at the first count and updates the level with equal weights on the next observation and the previous level. The smoothing weight stays fixed at 0.5 in every window. |

[Evaluation](../src/forecasting/evaluation.py) starts with two training years and expands the window by one observation at a time. Each model sees only years before the year it predicts. Training sources and the source of the held-out observation are recorded separately.

| Training years | Observed year used for scoring | Training observations |
|---|---:|---:|
| 2020–2021 | 2022 | 2 |
| 2020–2022 | 2023 | 3 |
| 2020–2023 | 2024 | 4 |

Error equals the observed count minus the estimate. A positive error means the model underestimated the count. Mean absolute error (MAE) averages the absolute errors. Root mean squared error (RMSE) takes the square root of the mean squared error and gives greater weight to large misses. Both use the target's count unit. Compare models within each target.

| Candidate | Inpatient MAE | Inpatient RMSE | PHC workforce MAE | PHC workforce RMSE |
|---|---:|---:|---:|---:|
| Naive | 576,382.00 | 701,117.63 | 5,027.67 | 5,359.20 |
| Historical mean | 576,559.97 | 641,152.21 | **3,121.33** | **3,595.55** |
| Linear regression | 624,804.39 | 738,560.63 | 6,794.33 | 8,592.15 |
| Simple exponential smoothing | **520,127.21** | **618,684.46** | 3,440.88 | 3,749.10 |

All four candidates produced valid estimates for all three test years on both targets. The table rounds scores to two decimal places. The 2025 estimates play no part in scoring.

### How sensitive is the result to one year?

Simple exponential smoothing underestimated the 2023 inpatient count by about 993,713. Even the lowest average errors can hide a large miss in a single year. With observations only through 2023, the historical mean won the inpatient comparison. Adding the 2024 observation changed the winner to smoothing.

To inspect individual errors, reuse the `analytics` result from section 1. The `details` table contains one row per model and test year. The `summary` table contains one row per model.

```python
from src.forecasting.data_preparation import prepare_forecasting_data
from src.forecasting.evaluation import evaluate_models

histories = prepare_forecasting_data(analytics["primary"])
comparison = evaluate_models(histories["total_inpatients"])
print(comparison["details"][["model", "forecast_year", "error"]])
print(comparison["summary"][["model", "valid_folds", "mae", "rmse"]])
```

## 4. Selection and abstention

[Model selection](../src/forecasting/model_selection.py) checks that candidates share the same method, horizon, test years, unit, scope and sources. An incomplete candidate receives neither score and is excluded from ranking.

1. Require at least two observed test years, a complete naive baseline and at least one complete alternative. With two initial training years, the earliest possible selection requires four annual observations.
2. Choose a model only when it uniquely attains both the lowest MAE and the lowest RMSE. Compare unrounded scores with a small tolerance for floating-point noise. A tie on both metrics or disagreement between metrics leads to abstention.
3. The [forecasting engine](../src/forecasting/forecasting_engine.py) then fits the candidates on the full history and retrieves the selected model's estimate for the next year. It checks the year, scope, unit and sources. A missing or duplicate model row or inconsistent metadata raises `ValueError`.
4. A negative, non-finite or otherwise invalid selected estimate leads to abstention. The engine never substitutes another model or clips the estimate to zero.

### Output contract

The returned dictionary is keyed by target. Each result can be serialized using `json.dumps(forecasts, allow_nan=False)`.

| Fields | Interpretation |
|---|---|
| `target`, `scope`, `unit`, `source_files` | Measure, population, count unit and source filenames. |
| `history_start_year`, `history_end_year`, `observations` | Observed coverage for this target. |
| `forecast_year`, `horizon_years` | The year after the last observation and a one-year horizon. |
| `status`, `forecast_value` | `forecasted` carries a finite nonnegative estimate. `abstained` carries Python `None`, serialized as JSON `null`. |
| `method`, `test_years`, `mae`, `rmse` | Historical evaluation and selected scores. When no test year is available, `method` is `None` and `test_years` is empty. |
| `selected_model`, `excluded_models`, `reason` | Selection record and explanation. If selection fails, the model and scores are `None`. If the final estimate fails, the historical selection and scores remain available. |
| `use`, `limitation` | Exploratory use and the evidence available for interpretation. Keep both with the result. |

## 5. Verification

The [forecasting tests](../tests/test_forecasting.py) cover input validation, chronological splits, leakage, model calculations, selection, abstention, changing years, serialization and KPI reuse. The opt-in integration test compares both execution paths against one PostgreSQL snapshot.

| Test group | Offline | PostgreSQL | Total |
|---|---:|---:|---:|
| [Existing project suite](analytics-testing.md) | 75 | 6 | 81 |
| Forecasting | 17 | 1 | 18 |
| **Phase 07 total** | **92** | **7** | **99** |

The full project run passed all 99 tests with no skips. This checks implementation behavior. Predictive accuracy on a new observation remains unverified.

Run the full suite from the project root in PowerShell with the virtual environment active and the configured database available.

```powershell
$previous = $env:RUN_ANALYTICS_INTEGRATION
try {
    $env:RUN_ANALYTICS_INTEGRATION = "1"
    python -B -m unittest discover -s tests -p "test_*.py" -q
}
finally {
    $env:RUN_ANALYTICS_INTEGRATION = $previous
}
```

For an offline run, leave `RUN_ANALYTICS_INTEGRATION` unset and run the same Python command. Discovery then skips the seven database tests.
