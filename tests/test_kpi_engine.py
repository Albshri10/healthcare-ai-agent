"""Database-independent orchestration and regression tests for the KPI engine."""

import unittest
from unittest.mock import patch

import pandas as pd

from src.analytics import kpi_engine as engine
from src.analytics import primary_kpis as primary
from src.analytics import advanced_kpis as advanced
import test_primary_kpis as primary_tests
import test_secondary_kpis as secondary_tests


class TestKPIEngine(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        # Reuse the existing independently validated synthetic fixtures.
        fixture = primary_tests.TestPrimaryKPIs()
        fixture.setUp()
        cls.addClassCleanup(fixture.doCleanups)
        cls.datasets = {
            "primary": fixture.datasets,
            "secondary": secondary_tests.build_datasets(),
        }
        cls.original = {
            section: {name: df.copy(deep=True) for name, df in data.items()}
            for section, data in cls.datasets.items()
        }

        primary_names = (
            "inpatients_annual", "inpatients_sector", "inpatients_cagr",
            "phc_workforce_annual", "phc_workforce_nationality",
            "phc_workforce_category", "phc_workforce_cagr",
        )
        cls.expected = {
            "primary": {
                name: getattr(primary, f"calculate_{name}_kpis")(
                    cls.datasets["primary"]
                ) for name in primary_names
            },
            "secondary": {
                name: fn(cls.datasets["secondary"], *args)
                for name, (fn, args) in secondary_tests.output_specs().items()
            },
        }
        cls.expected["advanced"] = {
            "healthcare_concentration": advanced.calculate_healthcare_concentration_kpis(cls.expected),
            "nationality_share_gap": advanced.calculate_nationality_share_gap_kpis(cls.expected),
            "hospital_flow_share_gap": advanced.calculate_hospital_flow_share_gap_kpis(cls.expected),
        }

        with patch.object(engine, "load_all_data", return_value=cls.datasets) as loader:
            cls.results = engine.run_all_kpis()
            cls.load_calls = loader.call_args_list

    def test_output_contract(self):
        self.assertEqual(set(self.results), {"primary", "secondary", "advanced"})
        for section, count in [("primary", 7), ("secondary", 49), ("advanced", 3)]:
            with self.subTest(section=section):
                outputs = self.results[section]
                self.assertEqual(len(outputs), count)
                self.assertEqual(set(outputs), set(self.expected[section]))
                for name, frame in outputs.items():
                    with self.subTest(output=name):
                        self.assertIsInstance(frame, pd.DataFrame)
                        self.assertFalse(frame.empty)
                        self.assertTrue(frame.columns.is_unique)
                        self.assertFalse(frame.duplicated().any())

    def test_all_outputs_match_direct_calculators(self):
        for section, outputs in self.expected.items():
            for name, expected in outputs.items():
                with self.subTest(section=section, output=name):
                    pd.testing.assert_frame_equal(self.results[section][name], expected)

    def test_single_load_and_input_integrity(self):
        self.assertEqual(len(self.load_calls), 1)
        self.assertEqual(self.load_calls[0].args, ())
        self.assertEqual(self.load_calls[0].kwargs, {})
        for section, data in self.original.items():
            self.assertEqual(set(self.datasets[section]), set(data))
            for name, expected in data.items():
                with self.subTest(section=section, dataset=name):
                    pd.testing.assert_frame_equal(self.datasets[section][name], expected)

    def test_execution_order_and_arguments(self):
        calls = []
        datasets = {"primary": object(), "secondary": object()}
        primary_result = {"primary_example": pd.DataFrame({"value": [1]})}
        secondary_result = {"secondary_example": pd.DataFrame({"value": [2]})}
        advanced_result = {"advanced_example": pd.DataFrame({"value": [3]})}

        def load():
            calls.append("load")
            return datasets

        def calculate_primary(data):
            calls.append("primary")
            self.assertIs(data, datasets["primary"])
            return primary_result

        def calculate_secondary(data):
            calls.append("secondary")
            self.assertIs(data, datasets["secondary"])
            return secondary_result

        def calculate_advanced(data):
            calls.append("advanced")
            self.assertEqual(set(data), {"primary", "secondary"})
            self.assertIs(data["primary"], primary_result)
            self.assertIs(data["secondary"], secondary_result)
            return advanced_result

        with (
            patch.object(engine, "load_all_data", side_effect=load),
            patch.object(engine, "calculate_primary_kpis", side_effect=calculate_primary),
            patch.object(engine, "calculate_secondary_kpis", side_effect=calculate_secondary),
            patch.object(engine, "calculate_advanced_kpis", side_effect=calculate_advanced),
        ):
            result = engine.run_all_kpis()

        self.assertEqual(calls, ["load", "primary", "secondary", "advanced"])
        self.assertIs(result["primary"], primary_result)
        self.assertIs(result["secondary"], secondary_result)
        self.assertIs(result["advanced"], advanced_result)

    def test_advanced_reuses_existing_outputs(self):
        base = {section: {name: df.copy(deep=True) for name, df in self.results[section].items()}
                for section in ("primary", "secondary")}
        with (
            patch.object(engine, "load_all_data", side_effect=AssertionError("Unexpected load")),
            patch.object(engine, "calculate_primary_kpis", side_effect=AssertionError("Unexpected calculation")),
            patch.object(engine, "calculate_secondary_kpis", side_effect=AssertionError("Unexpected calculation")),
        ):
            actual = engine.calculate_advanced_kpis(base)
        self.assertEqual(set(actual), set(self.results["advanced"]))
        for name, expected in self.results["advanced"].items():
            pd.testing.assert_frame_equal(actual[name], expected)
        for section, data in base.items():
            for name, frame in data.items():
                pd.testing.assert_frame_equal(frame, self.results[section][name])

    def test_fail_fast_at_each_stage(self):
        stages = ("load_all_data", "calculate_primary_kpis",
                  "calculate_secondary_kpis", "calculate_advanced_kpis")
        for failed_index, failed_stage in enumerate(stages):
            with self.subTest(stage=failed_stage):
                error = ValueError(f"Failure in {failed_stage}")
                with (
                    patch.object(engine, stages[0], return_value=self.datasets) as load,
                    patch.object(engine, stages[1], return_value={}) as p,
                    patch.object(engine, stages[2], return_value={}) as s,
                    patch.object(engine, stages[3], return_value={}) as a,
                ):
                    mocks = (load, p, s, a)
                    mocks[failed_index].side_effect = error
                    with self.assertRaises(ValueError) as raised:
                        engine.run_all_kpis()
                    self.assertIs(raised.exception, error)
                    self.assertEqual([m.call_count for m in mocks],
                                     [int(i <= failed_index) for i in range(len(stages))])


if __name__ == "__main__":
    unittest.main()
