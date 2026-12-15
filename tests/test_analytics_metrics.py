"""Permanent unit tests for healthcare mathematical metrics."""

import unittest

import numpy as np
import pandas as pd

from src.analytics.metrics import (
    calculate_percentage,
    calculate_yoy_growth,
    calculate_cagr,
    calculate_historical_index,
    calculate_concentration_ratio,
    calculate_hhi
)


class TestAnalyticsMetrics(unittest.TestCase):

    def assert_values(self, actual, expected):
        np.testing.assert_allclose(
            actual, expected, equal_nan=True
        )

    # Percentage

    def test_percentage(self):
        numerator = pd.Series([25, 50, 150, -10, np.nan])
        denominator = pd.Series([100, 0, 100, 100, 100])

        self.assert_values(
            calculate_percentage(numerator, denominator),
            [25, np.nan, 150, -10, np.nan]
        )

    def test_percentage_invalid_inputs(self):
        cases = [
            (pd.Series([10], index=[1]), pd.Series([20])),
            (pd.Series([np.inf]), pd.Series([10])),
            (pd.Series([10]), pd.Series([np.inf])),
            (pd.Series(["invalid"]), pd.Series([10]))
        ]

        for numerator, denominator in cases:
            with self.subTest(numerator=numerator):
                with self.assertRaises(ValueError):
                    calculate_percentage(numerator, denominator)

    # Year-over-year growth

    def test_yoy_growth(self):
        values = pd.Series(
            [90, 100, 120],
            index=[2022, 2020, 2021]
        )

        result = calculate_yoy_growth(values)

        self.assertEqual(
            result.index.tolist(), [2020, 2021, 2022]
        )

        self.assert_values(result, [np.nan, 20, -25])

    def test_yoy_missing_years_and_zero(self):
        values = pd.Series(
            [100, 0, 50, 60],
            index=[2020, 2021, 2022, 2024]
        )

        self.assert_values(
            calculate_yoy_growth(values),
            [np.nan, -100, np.nan, np.nan]
        )

    # Compound annual growth rate

    def test_cagr(self):
        self.assertAlmostEqual(
            calculate_cagr(100, 121, 2020, 2022), 10
        )

        self.assertAlmostEqual(
            calculate_cagr(100, 81, 2020, 2022), -10
        )

        self.assertEqual(
            calculate_cagr(100, 0, 2020, 2024), -100
        )

    def test_cagr_undefined_cases(self):
        self.assertTrue(
            np.isnan(calculate_cagr(0, 100, 2020, 2024))
        )

        self.assertTrue(
            np.isnan(calculate_cagr(100, 100, 2020, 2020))
        )

    def test_cagr_invalid_inputs(self):
        cases = [
            (-100, 200, 2020, 2024),
            (100, -200, 2020, 2024),
            (100, 200, 2024, 2020),
            (100, 200, 0, 2024),
            (100, 200, True, 2024),
            (100, 200, 2020.5, 2024),
            (np.inf, 200, 2020, 2024),
            (100, np.nan, 2020, 2024),
            ("invalid", 200, 2020, 2024)
        ]

        for case in cases:
            with self.subTest(case=case):
                with self.assertRaises(ValueError):
                    calculate_cagr(*case)

    # Historical index

    def test_historical_index(self):
        values = pd.Series(
            [150, 100, 200],
            index=[2024, 2020, 2028]
        )

        self.assert_values(
            calculate_historical_index(values),
            [100, 150, 200]
        )

        self.assert_values(
            calculate_historical_index(values, 2024),
            [100 / 150 * 100, 100, 200 / 150 * 100]
        )

    def test_historical_index_zero_base(self):
        values = pd.Series(
            [0, 100], index=[2020, 2024]
        )

        self.assertTrue(
            calculate_historical_index(values).isna().all()
        )

    def test_historical_index_invalid_base(self):
        values = pd.Series(
            [100, 200], index=[2020, 2024]
        )

        for base in [2028, 0, True, "2020", 2020.5]:
            with self.subTest(base=base):
                with self.assertRaises(ValueError):
                    calculate_historical_index(values, base)

    # Shared annual metric validation

    def test_invalid_annual_series(self):
        cases = [
            pd.Series([], dtype=float),
            pd.Series([100, 200], index=[2020, 2020]),
            pd.Series([100, 200], index=["2020", "2024"]),
            pd.Series([100, 200], index=[0, 2024]),
            pd.Series([100, -20], index=[2020, 2024]),
            pd.Series([100, np.inf], index=[2020, 2024])
        ]

        for calculate in [
            calculate_yoy_growth,
            calculate_historical_index
        ]:
            for values in cases:
                with self.subTest(
                    function=calculate.__name__, values=values
                ):
                    with self.assertRaises(ValueError):
                        calculate(values)

    # Concentration metrics

    def test_concentration_distributions(self):
        cases = [
            ([25, 25, 25, 25], 75, 0.25),
            ([100, 0, 0, 0], 100, 1),
            ([10, 40, 20, 30], 90, 0.30)
        ]

        for counts, cr3, hhi in cases:
            with self.subTest(counts=counts):
                values = pd.Series(counts)

                self.assertAlmostEqual(
                    calculate_concentration_ratio(values), cr3
                )

                self.assertAlmostEqual(
                    calculate_hhi(values), hhi
                )

    def test_concentration_configurable_top_n(self):
        values = pd.Series([10, 40, 20, 30])

        for top_n, expected in [(1, 40), (2, 70), (3, 90)]:
            with self.subTest(top_n=top_n):
                self.assertAlmostEqual(
                    calculate_concentration_ratio(values, top_n),
                    expected
                )

    def test_concentration_insufficient_groups(self):
        values = pd.Series([50, 30, 20])

        self.assertTrue(
            np.isnan(calculate_concentration_ratio(values))
        )

        self.assertAlmostEqual(calculate_hhi(values), 0.38)

    def test_concentration_zero_total(self):
        values = pd.Series([0, 0, 0, 0])

        self.assertTrue(
            np.isnan(calculate_concentration_ratio(values))
        )

        self.assertTrue(np.isnan(calculate_hhi(values)))

    def test_concentration_invalid_values(self):
        cases = [
            pd.Series([], dtype=float),
            pd.Series([10, -5, 20, 30]),
            pd.Series([10, np.nan, 20, 30]),
            pd.Series([10, np.inf, 20, 30]),
            pd.Series([10, True, 20, 30]),
            pd.Series([10, "invalid", 20, 30])
        ]

        for calculate in [
            calculate_concentration_ratio,
            calculate_hhi
        ]:
            for values in cases:
                with self.subTest(
                    function=calculate.__name__, values=values
                ):
                    with self.assertRaises(ValueError):
                        calculate(values)

    def test_concentration_invalid_top_n(self):
        values = pd.Series([10, 20, 30, 40])

        for top_n in [0, -1, 1.5, True, "3"]:
            with self.subTest(top_n=top_n):
                with self.assertRaises(ValueError):
                    calculate_concentration_ratio(values, top_n)

    def test_concentration_scale_order_and_integrity(self):
        values = pd.Series([10, 20, 30, 40])
        original = values.copy(deep=True)

        for calculate in [
            calculate_concentration_ratio,
            calculate_hhi
        ]:
            self.assertAlmostEqual(
                calculate(values), calculate(values * 100)
            )

            self.assertAlmostEqual(
                calculate(values), calculate(values.iloc[::-1])
            )

        pd.testing.assert_series_equal(values, original)

    def test_annual_metrics_data_integrity(self):
        values = pd.Series(
            [200, 100, 150],
            index=[2024, 2020, 2021]
        )

        original = values.copy(deep=True)

        calculate_yoy_growth(values)
        calculate_historical_index(values)

        pd.testing.assert_series_equal(values, original)


if __name__ == "__main__":
    unittest.main()