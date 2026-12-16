"""Regression tests for annual forecasts and optional PostgreSQL integration."""

import json
import os
import unittest
from math import sqrt
from unittest.mock import patch

import pandas as pd
from pandas.testing import assert_frame_equal

from src.forecasting import forecasting_engine as engine
from src.forecasting.data_preparation import prepare_forecasting_data
from src.forecasting.evaluation import evaluate_models
from src.forecasting.model_selection import select_model
from src.forecasting.models import predict_next_year


def _primary_kpis():
    """Freeze the verified annual counts for offline regression tests only."""
    years = [2020, 2021, 2022, 2023, 2024]
    return {
        "inpatients_annual": pd.DataFrame({
            "year": years,
            "total_inpatients": [2846773, 3100752, 2702460, 3831824, 3630334],
            "inpatients_unit": "count",
            "scope": "KSA hospitals - all health sectors",
            "inpatients_source_file": "inpatients_total.csv",
            "admissions_per_100": [9.0, 10.1, 8.4, 11.3, 10.3],
        }),
        "phc_workforce_annual": pd.DataFrame({
            "year": years,
            "total_workforce": [47417, 40992, 48637, 45084, 41199],
            "workforce_unit": "count",
            "scope": "MoH primary healthcare centers",
            "source_files": [("workforce_detail.csv",)] * len(years),
        }),
    }


class TestForecasting(unittest.TestCase):
    def setUp(self):
        self.primary = _primary_kpis()
        self.history = prepare_forecasting_data(self.primary)["total_inpatients"]

    def test_invalid_years_and_schema(self):
        table = self.primary["inpatients_annual"]
        for invalid in (
            table.iloc[:0], table.drop(index=2), table.drop(columns="year"),
            table.assign(year=0), table.assign(year=table["year"].astype(str)),
            pd.concat([table, table.iloc[:1]]),
            pd.concat([table, table[["year"]]], axis=1),
        ):
            with self.subTest(shape=invalid.shape), self.assertRaises(ValueError):
                prepare_forecasting_data({**self.primary, "inpatients_annual": invalid})

    def test_rejects_invalid_counts_including_last_observation(self):
        table = self.primary["phc_workforce_annual"]
        for value in (None, -1, 1.5, float("inf"), True, "41199"):
            counts = table["total_workforce"].tolist()[:-1] + [value]
            invalid = table.assign(total_workforce=counts)
            with self.subTest(value=value), self.assertRaises(ValueError):
                prepare_forecasting_data({**self.primary, "phc_workforce_annual": invalid})

    def test_rejects_wrong_scope_unit_or_missing_lineage(self):
        table = self.primary["inpatients_annual"]
        for invalid in (
            table.assign(scope="MoH primary healthcare centers"),
            table.assign(inpatients_unit="admissions_per_100_persons"),
            table.assign(inpatients_source_file=" "),
        ):
            with self.assertRaises(ValueError):
                prepare_forecasting_data({**self.primary, "inpatients_annual": invalid})

    def test_all_four_predictions(self):
        rows = predict_next_year(self.history, forecast_year=2025)
        expected = {
            "naive": 3630334, "historical_mean": 3222428.6,
            "linear_regression": 3911886.8,
            "simple_exponential_smoothing": 3482650.8125,
        }
        self.assertCountEqual(rows["model"], expected)
        for row in rows.itertuples():
            self.assertEqual(row.status, "ok")
            self.assertAlmostEqual(row.forecast_value, expected[row.model], places=6)

    def test_only_immediate_next_year_is_allowed(self):
        for year in (2023, 2024, 2026):
            with self.subTest(year=year), self.assertRaises(ValueError):
                predict_next_year(self.history, forecast_year=year)
        with self.assertRaises(ValueError):
            predict_next_year(self.history.iloc[:1], forecast_year=2021)

    def test_expanding_windows_exclude_test_and_later_rows(self):
        with patch("src.forecasting.evaluation.predict_next_year",
                   wraps=predict_next_year) as predict:
            evaluate_models(self.history.iloc[::-1])
        self.assertEqual(predict.call_count, 3)
        for stop, call in enumerate(predict.call_args_list, start=2):
            self.assertEqual(call.kwargs["forecast_year"], self.history.at[stop, "year"])
            assert_frame_equal(call.args[0], self.history.iloc[:stop])

    def test_last_observation_cannot_change_held_out_predictions(self):
        before = evaluate_models(self.history)["details"]
        changed = self.history.copy()
        changed.at[4, "value"] = changed.at[3, "value"]
        changed.at[4, "source_files"] = ("held_out.csv",)
        after = evaluate_models(changed)["details"]
        columns = ["model", "forecast_year", "forecast_value", "source_files"]
        assert_frame_equal(before[columns], after[columns])
        self.assertFalse(before["actual_value"].equals(after["actual_value"]))
        self.assertEqual(after["actual_source_files"].iloc[-1], ("held_out.csv",))

    def test_backtest_errors_and_scores(self):
        result = evaluate_models(self.history)
        details = result["details"]
        errors = [-398292, 1129364, -201490]  # Actual minus previous year.
        naive = details.loc[details["model"].eq("naive")]
        self.assertEqual(naive["forecast_year"].tolist(), [2022, 2023, 2024])
        self.assertEqual(naive["error"].tolist(), errors)
        scores = result["summary"].set_index("model").loc["naive"]
        self.assertEqual(scores["valid_folds"], 3)
        self.assertAlmostEqual(scores["mae"], sum(map(abs, errors)) / 3)
        self.assertAlmostEqual(scores["rmse"], sqrt(sum(e * e for e in errors) / 3))

    def test_invalid_candidate_excluded_from_comparison(self):
        with patch("src.forecasting.models.LinearRegression") as trend:
            trend.return_value.fit.return_value.predict.return_value = [-1.0]
            result = evaluate_models(self.history)
        summary = result["summary"]
        failed = summary.set_index("model").loc["linear_regression"]
        self.assertEqual(failed["status"], "incomplete")
        self.assertEqual(failed["valid_folds"], 0)
        self.assertTrue(failed[["mae", "rmse"]].isna().all())
        decision = select_model(summary)
        self.assertEqual(decision["excluded_models"], ("linear_regression",))
        self.assertEqual(decision["selected_model"], "simple_exponential_smoothing")

    def test_selection_requires_comparable_results(self):
        summary = evaluate_models(self.history)["summary"]
        for key, value in (("scope", "other"), ("test_years", (2022, 2023)),
                           ("valid_folds", 2), ("mae", float("nan"))):
            invalid = summary.copy()
            invalid.at[0, key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                select_model(invalid)

    def test_abstain_on_tie_conflict_or_missing_baseline(self):
        scores = evaluate_models(self.history)["summary"].set_index("model")
        tied = scores.copy()
        cols = ["mae", "rmse"]
        tied.loc["naive", cols] = scores.loc["simple_exponential_smoothing", cols]
        # Without smoothing, naive wins MAE and historical mean wins RMSE.
        conflict = scores.drop(index="simple_exponential_smoothing")
        for table in (tied, conflict, scores.drop(index="naive"), scores.loc[["naive"]]):
            decision = select_model(table.reset_index())
            self.assertEqual(decision["status"], "abstained")
            self.assertIsNone(decision["selected_model"])
            self.assertTrue(decision["reason"])


class TestForecastingEngine(unittest.TestCase):
    def test_verified_results_and_metadata(self):
        results = engine.run_forecasting(primary_kpis=_primary_kpis())
        json.dumps(results, allow_nan=False)
        expected = {
            "total_inpatients": ("simple_exponential_smoothing", 3482650.8125,
                                 "KSA hospitals - all health sectors", "inpatients_total.csv"),
            "total_workforce": ("historical_mean", 44665.8,
                                "MoH primary healthcare centers", "workforce_detail.csv"),
        }
        self.assertEqual(set(results), set(expected))
        for target, (model, value, scope, source) in expected.items():
            row = results[target]
            self.assertEqual(row["status"], "forecasted")
            self.assertEqual(row["selected_model"], model)
            self.assertAlmostEqual(row["forecast_value"], value, places=6)
            self.assertEqual(row["forecast_year"], 2025)
            self.assertEqual(row["test_years"], (2022, 2023, 2024))
            self.assertEqual(row["scope"], scope)
            self.assertEqual(row["source_files"], (source,))
            self.assertEqual(row["unit"], "count")
            self.assertEqual(row["use"], "exploratory")
            self.assertTrue(row["limitation"])

    def test_reordered_inputs_reused_without_mutation_or_reload(self):
        primary = _primary_kpis()
        reordered = {k: v.iloc[::-1, ::-1].copy() for k, v in primary.items()}
        before = {k: v.copy() for k, v in reordered.items()}
        with patch.object(engine, "load_forecasting_data", side_effect=AssertionError):
            self.assertEqual(engine.run_forecasting(reordered), engine.run_forecasting(primary))
        self.assertEqual(reordered.keys(), before.keys())
        for name in before:
            assert_frame_equal(reordered[name], before[name], check_exact=True)

    def test_horizons_follow_each_target_independently(self):
        primary = _primary_kpis()
        # Shift labels only in this test to catch hardcoded calendar limits.
        workforce = primary["phc_workforce_annual"]
        primary["phc_workforce_annual"] = workforce.assign(year=workforce["year"] + 1)
        results = engine.run_forecasting(primary)
        self.assertEqual(results["total_inpatients"]["forecast_year"], 2025)
        self.assertEqual(results["total_workforce"]["forecast_year"], 2026)
        self.assertEqual(results["total_workforce"]["test_years"], (2023, 2024, 2025))

    def test_single_load_and_selection_before_last_observation(self):
        primary = {k: v.iloc[:-1] for k, v in _primary_kpis().items()}
        histories = prepare_forecasting_data(primary)
        with patch.object(engine, "load_forecasting_data", return_value=histories) as load:
            results = engine.run_forecasting()
        load.assert_called_once_with()
        row = results["total_inpatients"]
        self.assertEqual(row["test_years"], (2022, 2023))
        self.assertEqual(row["forecast_year"], 2024)
        self.assertEqual(row["selected_model"], "historical_mean")
        self.assertAlmostEqual(row["forecast_value"], 3120452.25)

    def test_short_series_does_not_block_other_target(self):
        for n in (1, 2, 3):
            with self.subTest(observations=n):
                primary = _primary_kpis()
                primary["inpatients_annual"] = primary["inpatients_annual"].iloc[:n]
                results = engine.run_forecasting(primary)
                row = results["total_inpatients"]
                self.assertEqual(row["status"], "abstained")
                self.assertIsNone(row["forecast_value"])
                self.assertIsNone(row["selected_model"])
                self.assertTrue(row["reason"])
                self.assertEqual(results["total_workforce"]["status"], "forecasted")
                json.dumps(results, allow_nan=False)

    def test_invalid_final_estimate_never_triggers_fallback(self):
        def invalid_final(training, *, forecast_year):
            rows = predict_next_year(training, forecast_year=forecast_year)
            chosen = rows["model"].eq("simple_exponential_smoothing")
            rows.loc[chosen, "forecast_value"] = float("nan")
            return rows

        with patch.object(engine, "predict_next_year", side_effect=invalid_final):
            results = engine.run_forecasting(_primary_kpis())
        row = results["total_inpatients"]
        self.assertEqual(row["selected_model"], "simple_exponential_smoothing")
        self.assertEqual(row["status"], "abstained")
        self.assertIsNone(row["forecast_value"])
        json.dumps(results, allow_nan=False)

    @unittest.skipUnless(
        os.getenv("RUN_ANALYTICS_INTEGRATION") == "1",
        "Set RUN_ANALYTICS_INTEGRATION=1 to enable PostgreSQL tests.",
    )
    def test_live_standalone_and_reused_kpis_match(self):
        """Compare both paths with the same database snapshot."""
        from src.analytics import kpi_engine, queries

        snapshot = kpi_engine.load_all_data()
        with patch.object(kpi_engine, "load_all_data", return_value=snapshot) as load:
            primary = kpi_engine.run_all_kpis()["primary"]
        load.assert_called_once_with()
        before = {k: v.copy() for k, v in primary.items()}
        with patch.object(queries, "load_primary_data", return_value=snapshot["primary"]) as load:
            standalone = engine.run_forecasting()
        load.assert_called_once_with()
        with patch.object(engine, "load_forecasting_data", side_effect=AssertionError):
            reused = engine.run_forecasting(primary_kpis=primary)
        self.assertEqual(reused, standalone)
        self.assertEqual(set(reused), {"total_inpatients", "total_workforce"})
        self.assertEqual(primary.keys(), before.keys())
        for name in before:
            assert_frame_equal(primary[name], before[name], check_exact=True)


if __name__ == "__main__":
    unittest.main()
