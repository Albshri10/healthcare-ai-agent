"""Regression tests for per-invocation reuse of validated analytical inputs."""

import unittest
from contextlib import ExitStack
from unittest.mock import patch

from pandas.testing import assert_frame_equal

from src.analytics import kpi_engine as engine
from src.analytics import primary_kpis as primary
from src.analytics import secondary_kpis as secondary
from src.analytics.secondary import (
    governmental_graduates,
    hospital_flow,
    hospital_services,
    private_graduates,
    private_workforce,
)
import test_primary_kpis as primary_tests
import test_secondary_kpis as secondary_tests


class TestValidationReuse(unittest.TestCase):
    def setUp(self):
        fixture = primary_tests.TestPrimaryKPIs()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.primary = fixture.datasets
        self.secondary = secondary_tests.build_datasets()

    def test_primary_validators_run_once_per_domain(self):
        with (
            patch.object(primary, "validate_inpatients_data", wraps=primary.validate_inpatients_data) as inpatient,
            patch.object(primary, "validate_phc_workforce_data", wraps=primary.validate_phc_workforce_data) as workforce,
            patch.object(primary, "_validate_primary_table", wraps=primary._validate_primary_table) as table,
        ):
            result = engine.calculate_primary_kpis(self.primary)
        self.assertEqual(len(result), 7)
        inpatient.assert_called_once_with(self.primary)
        workforce.assert_called_once_with(self.primary)
        self.assertEqual(table.call_count, 4)

    def test_secondary_validators_run_once_per_domain(self):
        domains = (
            (hospital_flow, "_validate_moh_flow_data", 2),
            (hospital_services, "_validate_moh_service_indicator_data", 1),
            (governmental_graduates, "_validate_governmental_health_graduates_data", 1),
            (private_graduates, "_validate_private_health_graduates_data", 1),
            (private_workforce, "_validate_private_workforce_data", 1),
        )
        with ExitStack() as stack:
            validators = [
                (stack.enter_context(patch.object(module, name, wraps=getattr(module, name))), count)
                for module, name, count in domains
            ]
            tables = [
                stack.enter_context(patch.object(module, "_validate_secondary_table", wraps=module._validate_secondary_table))
                for module, _, _ in domains
            ]
            comparison = stack.enter_context(patch.object(
                hospital_services, "_calculate_moh_service_indicator_comparison_kpis_from_validated",
                wraps=hospital_services._calculate_moh_service_indicator_comparison_kpis_from_validated,
            ))
            result = engine.calculate_secondary_kpis(self.secondary)
        self.assertEqual(len(result), 49)
        for validator, count in validators:
            self.assertEqual(validator.call_count, count)
        self.assertEqual([call.args[1] for call in validators[0][0].call_args_list], ["admissions", "discharges"])
        self.assertEqual(sum(table.call_count for table in tables), 10)
        self.assertEqual(comparison.call_count, 1)

    def test_primary_revalidates_changed_inputs(self):
        original = engine.calculate_primary_kpis(self.primary)
        frame = self.primary["inpatients_total"]
        previous = frame.copy(deep=True)
        frame.loc[frame.index[0], "total_inpatients"] = -1
        with self.assertRaises(ValueError):
            engine.calculate_primary_kpis(self.primary)
        with self.assertRaises(ValueError):
            primary.calculate_inpatients_annual_kpis(self.primary)
        self.primary["inpatients_total"] = previous
        recovered = engine.calculate_primary_kpis(self.primary)
        for name, expected in original.items():
            assert_frame_equal(recovered[name], expected, check_exact=True)

    def test_secondary_revalidates_changed_inputs(self):
        original = engine.calculate_secondary_kpis(self.secondary)
        frame = self.secondary["private_workforce_by_region"]
        previous = frame.copy(deep=True)
        frame.loc[frame.index[0], "workforce_count"] = -1
        with self.assertRaises(ValueError):
            engine.calculate_secondary_kpis(self.secondary)
        with self.assertRaises(ValueError):
            secondary.calculate_private_workforce_annual_kpis(self.secondary)
        self.secondary["private_workforce_by_region"] = previous
        recovered = engine.calculate_secondary_kpis(self.secondary)
        for name, expected in original.items():
            assert_frame_equal(recovered[name], expected, check_exact=True)


if __name__ == "__main__":
    unittest.main()
