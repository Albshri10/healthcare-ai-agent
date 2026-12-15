"""Opt-in integration tests for the live PostgreSQL analytics pipeline."""

import os
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd


@unittest.skipUnless(
    os.getenv("RUN_ANALYTICS_INTEGRATION") == "1",
    "Set RUN_ANALYTICS_INTEGRATION=1 to enable PostgreSQL tests."
)
class TestAnalyticsIntegration(unittest.TestCase):
    """Validate actual database results using one shared data snapshot."""

    @classmethod
    def setUpClass(cls):
        from src.analytics import kpi_engine as engine

        real_loader = engine.load_all_data

        def capture_snapshot():
            cls.datasets = real_loader()
            return cls.datasets

        with patch.object(
            engine, "load_all_data", side_effect=capture_snapshot
        ) as loader:
            cls.results = engine.run_all_kpis()
            cls.load_count = loader.call_count

    def assert_annual_counts(self, actual, expected):
        pd.testing.assert_series_equal(
            actual.sort_index(), expected.sort_index(),
            check_names=False, check_dtype=False,
            check_exact=True
        )

    def test_single_load_and_source_coverage(self):
        self.assertEqual(self.load_count, 1)
        self.assertEqual(set(self.datasets), {"primary", "secondary"})
        self.assertEqual(len(self.datasets["primary"]), 4)
        self.assertEqual(len(self.datasets["secondary"]), 10)
        for section, tables in self.datasets.items():
            for name, table in tables.items():
                with self.subTest(section=section, table=name):
                    self.assertIsInstance(table, pd.DataFrame)
                    self.assertFalse(table.empty)
                    self.assertTrue(table.columns.is_unique)
                    self.assertTrue(table["year"].notna().all())

    def test_output_contract(self):
        expected = {"primary": 7, "secondary": 49, "advanced": 3}
        self.assertEqual(set(self.results), set(expected))
        for section, count in expected.items():
            self.assertEqual(len(self.results[section]), count)
            for name, table in self.results[section].items():
                with self.subTest(section=section, table=name):
                    self.assertIsInstance(table, pd.DataFrame)
                    self.assertFalse(table.empty)
                    self.assertTrue(table.columns.is_unique)
                    self.assertFalse(table.duplicated().any())

    def test_annual_totals_against_database(self):
        checks = [
            ("primary", "inpatients_by_sector", "inpatient_count",
             "inpatients_annual", "total_inpatients"),
            ("primary", "inpatients_total", "total_inpatients",
             "inpatients_annual", "total_inpatients"),
            ("primary", "phc_workforce", "workforce_count",
             "phc_workforce_annual", "total_workforce"),
            ("secondary", "moh_admissions_by_gender", "admissions_count",
             "moh_admissions_annual", "total_admissions"),
            ("secondary", "moh_admissions_by_nationality", "admissions_count",
             "moh_admissions_annual", "total_admissions"),
            ("secondary", "moh_discharges_by_gender", "discharges_count",
             "moh_discharges_annual", "total_discharges"),
            ("secondary", "moh_discharges_by_nationality", "discharges_count",
             "moh_discharges_annual", "total_discharges"),
            ("secondary", "governmental_health_graduates", "graduate_count",
             "governmental_graduates_annual", "total_graduates"),
            ("secondary", "private_health_graduates", "graduate_count",
             "private_graduates_annual", "total_reported_graduates"),
            ("secondary", "private_workforce_by_region", "workforce_count",
             "private_workforce_annual", "total_workforce"),
            ("secondary", "private_workforce_by_facility", "workforce_count",
             "private_workforce_annual", "total_workforce")
        ]
        for section, source, value, output, total in checks:
            with self.subTest(source=source):
                raw = self.datasets[section][source]
                expected = pd.to_numeric(raw[value]).groupby(raw["year"]).sum()
                actual = self.results[section][output].set_index("year")[total]
                self.assert_annual_counts(actual, expected)

    def test_2024_regression_baseline(self):
        # These are verified historical totals, not limits on future years.
        # Update only after an intentional, verified historical data revision.
        checks = [
            ("primary", "inpatients_annual", "total_inpatients", 3630334),
            ("primary", "phc_workforce_annual", "total_workforce", 41199),
            ("secondary", "moh_admissions_annual", "total_admissions", 1876723),
            ("secondary", "moh_discharges_annual", "total_discharges", 1873584),
            ("secondary", "governmental_graduates_annual", "total_graduates", 18430),
            ("secondary", "private_graduates_annual", "total_reported_graduates", 3680),
            ("secondary", "private_workforce_annual", "total_workforce", 263740)
        ]
        for section, name, column, expected in checks:
            with self.subTest(output=name):
                data = self.results[section][name]
                actual = data.loc[data["year"].eq(2024), column]
                self.assertEqual(len(actual), 1)
                self.assertEqual(actual.iloc[0], expected)

    def test_advanced_concentration_reconciliation(self):
        data = self.results["advanced"]["healthcare_concentration"]
        configurations = [
            ("primary", "inpatients_sector", "inpatient_count"),
            ("primary", "phc_workforce_category", "category_workforce"),
            ("secondary", "moh_admissions_cluster", "admissions_count"),
            ("secondary", "moh_discharges_cluster", "discharges_count"),
            ("secondary", "governmental_graduates_institution", "graduate_count"),
            ("secondary", "governmental_graduates_specialty", "graduate_count"),
            ("secondary", "private_graduates_program", "graduate_count"),
            ("secondary", "private_workforce_region", "workforce_count"),
            ("secondary", "private_workforce_facility", "workforce_count"),
            ("secondary", "private_workforce_category", "workforce_count")
        ]
        self.assertEqual(set(data["source_kpi"]), {c[1] for c in configurations})
        self.assertFalse(data.duplicated(["source_section", "source_kpi", "year"]).any())
        for section, name, value in configurations:
            with self.subTest(source=name):
                base = self.results[section][name].groupby("year")[value]
                actual = data.loc[
                    data["source_section"].eq(section) & data["source_kpi"].eq(name)
                ].set_index("year")
                self.assert_annual_counts(actual["total_count"], base.sum())
                self.assert_annual_counts(actual["group_count"], base.size())

    def test_advanced_nationality_and_flow_reconciliation(self):
        data = self.results["advanced"]["nationality_share_gap"]
        configs = [
            ("phc_workforce_category", "primary", "phc_workforce", "workforce_count"),
            ("moh_admissions_nationality_cluster", "secondary", "moh_admissions_by_nationality", "admissions_count"),
            ("moh_discharges_nationality_cluster", "secondary", "moh_discharges_by_nationality", "discharges_count"),
            ("private_workforce_nationality_region", "secondary", "private_workforce_by_region", "workforce_count"),
            ("private_workforce_nationality_facility", "secondary", "private_workforce_by_facility", "workforce_count"),
            ("private_workforce_nationality_category", "secondary", "private_workforce_by_region", "workforce_count")
        ]
        self.assertEqual(set(data["source_kpi"]), {c[0] for c in configs})
        self.assertFalse(data.duplicated(["source_kpi", "year", "group_name"]).any())
        for name, section, source, value in configs:
            with self.subTest(source=name):
                raw = self.datasets[section][source].copy()
                raw[value] = pd.to_numeric(raw[value])
                expected_total = raw.groupby("year")[value].sum()
                expected_saudi = raw[value].where(raw["nationality_name"].eq("Saudi"), 0).groupby(raw["year"]).sum()
                groups = data.loc[data["source_kpi"].eq(name)].groupby("year")
                self.assert_annual_counts(groups["group_total_count"].sum(), expected_total)
                self.assert_annual_counts(groups["saudi_count"].sum(), expected_saudi)
                for year, group in groups:
                    self.assertTrue(group["annual_total_count"].eq(expected_total.loc[year]).all())
                    self.assertTrue(group["annual_saudi_count"].eq(expected_saudi.loc[year]).all())
                    denominator = expected_total.loc[year]
                    expected_share = expected_saudi.loc[year] / denominator * 100 if denominator else np.nan
                    np.testing.assert_allclose(group["annual_saudi_share_pct"], expected_share, equal_nan=True)

        flow = self.results["advanced"]["hospital_flow_share_gap"]
        keys = ["year", "health_cluster_name"]
        self.assertFalse(flow.duplicated(keys).any())
        actual = flow.set_index(keys).sort_index()
        for name in ("admissions", "discharges"):
            raw = self.datasets["secondary"][f"moh_{name}_by_gender"]
            value = f"{name}_count"
            expected = raw.assign(**{value: pd.to_numeric(raw[value])}).groupby(keys)[value].sum()
            self.assert_annual_counts(actual[value], expected)
            annual = expected.groupby(level="year").transform("sum")
            self.assert_annual_counts(actual[f"total_{name}"], annual)
            shares = expected.sort_index() / annual.sort_index().replace(0, np.nan) * 100
            np.testing.assert_allclose(actual[f"{name}_share_pct"], shares, equal_nan=True)
        np.testing.assert_allclose(
            actual["hospital_flow_share_gap_pp"],
            actual["admissions_share_pct"] - actual["discharges_share_pct"],
            equal_nan=True
        )


if __name__ == "__main__":
    unittest.main()
