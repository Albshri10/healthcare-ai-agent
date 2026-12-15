"""Permanent unit tests for primary healthcare KPIs."""

import unittest

import numpy as np
import pandas as pd

from src.analytics import primary_kpis as primary


class TestPrimaryKPIs(unittest.TestCase):

    def setUp(self):
        sectors = []
        totals = []
        rates = []
        workforce = []

        categories = [
            "Allied health Personnel", "Dentists", "Midwives",
            "Nurses", "Pharmacists", "Physicians"
        ]

        for year, factor, rate in [(2024, 1, 8.5), (2025, 2, 9), (2028, 4, 11.25)]:
            for name, count in [("MoH", 50),
                                ("Other Governmental Sector", 30),
                                ("Private Sector", 20)]:
                sectors.append((year, name, count * factor, "count", "inpatients.csv"))

            totals.append((year, 100 * factor, "count", "inpatients.csv"))
            rates.append((year, rate, "admissions_per_100_persons", "inpatients.csv"))

            for i, category in enumerate(categories, 1):
                for nationality, count in [("Saudi", 3 * i), ("Non-Saudi", i)]:
                    workforce.append((year, category, nationality, count * factor,
                                      "count", "workforce.csv"))

        self.datasets = {
            "inpatients_by_sector": pd.DataFrame(sectors, columns=[
                "year", "sector_name", "inpatient_count", "unit", "source_file"
            ]),
            "inpatients_total": pd.DataFrame(totals, columns=[
                "year", "total_inpatients", "unit", "source_file"
            ]),
            "inpatients_admission_rate": pd.DataFrame(rates, columns=[
                "year", "admissions_per_100", "unit", "source_file"
            ]),
            "phc_workforce": pd.DataFrame(workforce, columns=[
                "year", "category_name", "nationality_name", "workforce_count",
                "unit", "source_file"
            ])
        }
        self.calculators = [
            primary.calculate_inpatients_annual_kpis,
            primary.calculate_inpatients_sector_kpis,
            primary.calculate_inpatients_cagr_kpis,
            primary.calculate_phc_workforce_annual_kpis,
            primary.calculate_phc_workforce_nationality_kpis,
            primary.calculate_phc_workforce_category_kpis,
            primary.calculate_phc_workforce_cagr_kpis
        ]

    def test_inpatients_annual(self):
        result = primary.calculate_inpatients_annual_kpis(self.datasets)
        self.assertEqual(result.shape, (3, 11))
        self.assertEqual(result["year"].tolist(), [2024, 2025, 2028])
        self.assertEqual(result["total_inpatients"].tolist(), [100, 200, 400])
        self.assertEqual(result["admissions_per_100"].tolist(), [8.5, 9, 11.25])
        np.testing.assert_allclose(result["inpatients_yoy_pct"], [np.nan, 100, np.nan])
        np.testing.assert_allclose(result["inpatients_index_base100"], [100, 200, 400])
        self.assertTrue(result["index_base_year"].eq(2024).all())
        self.assertTrue(result["inpatients_unit"].eq("count").all())
        self.assertTrue(result["admission_rate_unit"].eq("admissions_per_100_persons").all())
        self.assertTrue(result["inpatients_source_file"].eq("inpatients.csv").all())
        self.assertTrue(result["admission_rate_source_file"].eq("inpatients.csv").all())
        self.assertTrue(result["scope"].eq("KSA hospitals - all health sectors").all())

    def test_inpatients_sector(self):
        result = primary.calculate_inpatients_sector_kpis(self.datasets)
        self.assertEqual(result.shape, (9, 11))
        shares = {"MoH": 50, "Other Governmental Sector": 30, "Private Sector": 20}
        np.testing.assert_allclose(result["sector_share_pct"], result["sector_name"].map(shares))
        np.testing.assert_allclose(result.groupby("year")["sector_share_pct"].sum(), 100)
        self.assertTrue(result["sector_share_unit"].eq("percent").all())
        self.assertTrue(result["sector_source_file"].eq("inpatients.csv").all())

    def test_inpatients_cagr(self):
        result = primary.calculate_inpatients_cagr_kpis(self.datasets)
        self.assertEqual(result.shape, (4, 14))
        self.assertEqual(set(result["sector_name"]), {
            "All Sectors", "MoH", "Other Governmental Sector", "Private Sector"
        })
        np.testing.assert_allclose(result["inpatients_cagr_pct"], (4 ** 0.25 - 1) * 100)
        self.assertTrue(result["elapsed_years"].eq(4).all())
        self.assertTrue(result["observed_years"].eq(3).all())
        self.assertTrue(result["end_year"].eq(2028).all())

    def test_workforce_annual(self):
        result = primary.calculate_phc_workforce_annual_kpis(self.datasets)
        self.assertEqual(result.shape, (3, 8))
        self.assertEqual(result["total_workforce"].tolist(), [84, 168, 336])
        np.testing.assert_allclose(result["workforce_yoy_pct"], [np.nan, 100, np.nan])
        np.testing.assert_allclose(result["workforce_index_base100"], [100, 200, 400])
        self.assertEqual(result["source_files"].tolist(), [("workforce.csv",)] * 3)
        self.assertTrue(result["workforce_unit"].eq("count").all())
        self.assertTrue(result["scope"].eq("MoH primary healthcare centers").all())

    def test_workforce_nationality(self):
        result = primary.calculate_phc_workforce_nationality_kpis(self.datasets)
        self.assertEqual(result.shape, (3, 10))
        self.assertEqual(result["saudi_workforce"].tolist(), [63, 126, 252])
        self.assertEqual(result["non_saudi_workforce"].tolist(), [21, 42, 84])
        np.testing.assert_allclose(result["saudization_rate_pct"], 75)
        np.testing.assert_allclose(result["non_saudi_share_pct"], 25)
        self.assertTrue(result["nationality_share_unit"].eq("percent").all())

    def test_workforce_category(self):
        result = primary.calculate_phc_workforce_category_kpis(self.datasets)
        self.assertEqual(result.shape, (18, 15))
        np.testing.assert_allclose(result["saudization_rate_pct"], 75)
        np.testing.assert_allclose(result["non_saudi_share_pct"], 25)
        np.testing.assert_allclose(result.groupby("year")["category_share_pct"].sum(), 100)
        physicians = result.loc[result["category_name"].eq("Physicians")]
        self.assertEqual(physicians["category_workforce"].tolist(), [24, 48, 96])
        np.testing.assert_allclose(physicians["category_share_pct"], 24 / 84 * 100)
        self.assertEqual(result["category_source_files"].tolist(), [("workforce.csv",)] * 18)

    def test_workforce_cagr(self):
        result = primary.calculate_phc_workforce_cagr_kpis(self.datasets)
        self.assertEqual(result.shape, (9, 14))
        self.assertEqual(result.groupby("aggregation_level").size().to_dict(), {
            "total": 1, "nationality": 2, "category": 6
        })
        np.testing.assert_allclose(result["workforce_cagr_pct"], (4 ** 0.25 - 1) * 100)
        self.assertTrue(result["elapsed_years"].eq(4).all())
        self.assertTrue(result["observed_years"].eq(3).all())

    def test_invalid_inpatients(self):
        key = "inpatients_by_sector"
        data = self.datasets[key]
        cases = [
            (key, data.iloc[0:0], "empty"),
            (key, data.drop(columns="unit"), "Missing columns"),
            (key, pd.concat([data, data.iloc[[0]]]), "Duplicate records"),
            (key, data.assign(inpatient_count=-1), "Negative values"),
            (key, data.assign(inpatient_count=1.5), "Counts must be integers"),
            (key, data.assign(inpatient_count=np.inf), "Non-finite"),
            (key, data.assign(unit="percent"), "Expected unit"),
            (key, data.assign(source_file=" "), "Empty source"),
            (key, data.assign(year=data["year"].astype(str)), "Invalid years"),
            (key, data.iloc[1:], "Invalid sector coverage"),
            ("inpatients_total", self.datasets["inpatients_total"].assign(total_inpatients=999), "do not match"),
            ("inpatients_admission_rate", self.datasets["inpatients_admission_rate"].iloc[1:], "Inconsistent year coverage")
        ]
        for name, invalid, message in cases:
            with self.subTest(message=message):
                with self.assertRaisesRegex(ValueError, message):
                    primary.validate_inpatients_data({**self.datasets, name: invalid})

    def test_invalid_workforce(self):
        key = "phc_workforce"
        data = self.datasets[key]
        cases = [
            (pd.concat([data, data.iloc[[0]]]), "Duplicate records"),
            (data.assign(workforce_count=-1), "Negative values"),
            (data.assign(workforce_count=np.nan), "Missing values"),
            (data.assign(category_name=data["category_name"].replace("Physicians", "Total")), "Invalid category coverage"),
            (data.assign(nationality_name=data["nationality_name"].replace("Saudi", "Total")), "Invalid nationality coverage"),
            (data.iloc[1:], "Invalid category-nationality coverage")
        ]
        for invalid, message in cases:
            with self.subTest(message=message):
                with self.assertRaisesRegex(ValueError, message):
                    primary.validate_phc_workforce_data({**self.datasets, key: invalid})

    def test_zero_totals(self):
        data = {**self.datasets}
        for key, column in [("inpatients_by_sector", "inpatient_count"),
                            ("inpatients_total", "total_inpatients"),
                            ("phc_workforce", "workforce_count")]:
            data[key] = data[key].assign(**{column: 0})
        for calculate, column in [
            (primary.calculate_inpatients_sector_kpis, "sector_share_pct"),
            (primary.calculate_inpatients_annual_kpis, "inpatients_index_base100"),
            (primary.calculate_inpatients_cagr_kpis, "inpatients_cagr_pct"),
            (primary.calculate_phc_workforce_annual_kpis, "workforce_index_base100"),
            (primary.calculate_phc_workforce_nationality_kpis, "saudization_rate_pct"),
            (primary.calculate_phc_workforce_category_kpis, "category_share_pct"),
            (primary.calculate_phc_workforce_cagr_kpis, "workforce_cagr_pct")
        ]:
            with self.subTest(function=calculate.__name__):
                self.assertTrue(calculate(data)[column].isna().all())

    def test_single_year_cagr(self):
        data = {name: frame.loc[frame["year"].eq(2028)].copy()
                for name, frame in self.datasets.items()}
        for calculate, column in [
            (primary.calculate_inpatients_cagr_kpis, "inpatients_cagr_pct"),
            (primary.calculate_phc_workforce_cagr_kpis, "workforce_cagr_pct")
        ]:
            result = calculate(data)
            self.assertTrue(result[column].isna().all())
            self.assertTrue(result["observed_years"].eq(1).all())

    def test_order_and_data_integrity(self):
        original = {name: data.copy(deep=True) for name, data in self.datasets.items()}
        reordered = {name: data.iloc[::-1, ::-1].reset_index(drop=True)
                     for name, data in self.datasets.items()}
        for calculate in self.calculators:
            with self.subTest(function=calculate.__name__):
                pd.testing.assert_frame_equal(calculate(self.datasets), calculate(reordered))
        for name, data in original.items():
            pd.testing.assert_frame_equal(self.datasets[name], data)


if __name__ == "__main__":
    unittest.main()
