"""Database-independent regression tests for all 49 secondary KPI outputs."""

import unittest
from itertools import product

import numpy as np
import pandas as pd

from src.analytics import secondary_kpis as kpi


YEARS = (2024, 2028)
CLUSTERS = ("Cluster A", "Cluster B")
JOINT = list(product(("Female", "Male"), ("Saudi", "Non-Saudi")))
SPECIALTIES = (
    "Colleges of Applied Medical Sciences", "Colleges of Medicine",
    "Colleges of Nursing", "Colleges of Pharmacy", "Colleges of Dentistry",
    "Other Colleges", "Colleges of Public Health & Health Informatics",
)
CATEGORIES = (
    "Allied health Personnel", "Nurses", "Physicians", "Pharmacists",
    "Dentists", "Midwives",
)
INDICATORS = (
    ("alos_days", "ALOS (days)", "days", 6, 2),
    ("bor_icu", "BOR for ICUs (ICU)", "percent", 60, 10),
    ("bor_nicu", "BOR for ICUs (NICU)", "percent", 65, 5),
    ("bor_overall", "BOR %", "percent", 50, 10),
    ("bor_picu", "BOR for ICUs (PICU)", "percent", 70, 10),
    ("btr_monthly", "BTR / month", "turnovers_per_bed_per_month", 3, 1),
)
DIMENSIONS = {
    "gender": ["gender_name"],
    "nationality": ["nationality_name"],
    "joint": ["gender_name", "nationality_name"],
}


def build_datasets():
    """Build small, reconciled fixtures, including a future year."""
    rows = {}

    def add(name, year, source_file, sha, unit="count", **fields):
        rows.setdefault(name, []).append({
            "year": year, "source_file": source_file,
            "source_sha256": sha * 64, "unit": unit, **fields,
        })

    for year, scale in zip(YEARS, (1, 2)):
        for flow, base in [("admissions", 10), ("discharges", 9)]:
            for i, cluster in enumerate(CLUSTERS, 1):
                for dim, labels, weights in [
                    ("gender", ("Female", "Male", "Undefined"), (4, 5, 1)),
                    ("nationality", ("Saudi", "Non-Saudi"), (7, 3)),
                ]:
                    for label, weight in zip(labels, weights):
                        add(f"moh_{flow}_by_{dim}", year, f"{flow}.xlsx", "a",
                            health_cluster_name=cluster, scope="MoH health clusters",
                            source_row=i + 1, **{f"{dim}_name": label,
                            f"{flow}_count": base * i * scale * weight})

        for code, label, unit, ref, delta in INDICATORS:
            # Future year changes both the benchmark and cluster values.
            ref = ref + (scale - 1) * delta
            for i, cluster in enumerate(CLUSTERS, 1):
                add("moh_service_indicators_by_cluster", year, "service.xlsx", "b", unit,
                    health_cluster_name=cluster, indicator_code=code,
                    indicator_name=label, indicator_value=ref + (-1 if i == 1 else 1) * delta,
                    scope="MoH health clusters", source_row=i + 1)
            add("moh_service_indicators_reference", year, "service.xlsx", "b", unit,
                indicator_code=code, indicator_name=label, indicator_value=ref,
                reference_name="MOH Indicator", scope="MoH published indicator", source_row=4)

        for i, specialty in enumerate(SPECIALTIES, 1):
            institution = ("Al Baha university" if i == 1 else
                           "Al Baha University" if i == 2 else "Other University")
            for weight, (gender, nationality) in enumerate(JOINT, 1):
                add("governmental_health_graduates", year, "government.xlsx", "c",
                    institution_name=institution, institution_sector="Governmental",
                    classification_level="specialty_group", specialty_group=specialty,
                    gender_name=gender, nationality_name=nationality,
                    graduate_count=i * weight * scale)

        for i, (institution, program) in enumerate([
            ("Repeated College", "Program A"), (" repeated  college ", "Program B"),
            ("Unique College", "Program A"),
        ], 1):
            for weight, (gender, nationality) in enumerate(JOINT, 1):
                add("private_health_graduates", year, "private.xlsx", "d",
                    institution_name=institution, institution_sector="Private",
                    institution_block_row=i * 10, source_row=i * 10 + 1,
                    program=program, college_heading="Health College",
                    gender_name=gender, nationality_name=nationality,
                    graduate_count=i * weight * scale)

        for level, field, locations, weights, source, sha in [
            ("region", "region_name", ("Region A", "Region B"), (2, 4), "region.csv", "e"),
            ("facility", "facility_type_name", ("Hospitals", "Medical Complexes", "Others"),
             (1, 2, 3), "facility.xlsx", "f"),
        ]:
            extra = {"reference_file": "region.csv", "reference_sha256": "e" * 64} if level == "facility" else {}
            for location, multiplier in zip(locations, weights):
                for i, category in enumerate(CATEGORIES, 1):
                    for weight, (gender, nationality) in enumerate(JOINT, 1):
                        add(f"private_workforce_by_{level}", year, source, sha,
                            **{field: location}, category_name=category, gender_name=gender,
                            nationality_name=nationality, workforce_count=multiplier * i * weight * scale,
                            **extra)
    return {name: pd.DataFrame(data) for name, data in rows.items()}


def output_specs():
    """Public calculators and arguments for all 49 secondary outputs."""
    specs = {}
    for flow in ("admissions", "discharges"):
        for level in ("annual", "cluster"):
            name = f"moh_{flow}_{level}"
            specs[name] = (getattr(kpi, f"calculate_{name}_kpis"), ())
        for dim in ("gender", "nationality"):
            for level in ("annual", "cluster"):
                specs[f"moh_{flow}_{dim}_{level}"] = (
                    getattr(kpi, f"calculate_moh_{flow}_{dim}_kpis"), (level,))
    for level in ("comparison", "reference", "summary"):
        name = f"moh_service_indicator_{level}"
        specs[name] = (getattr(kpi, f"calculate_{name}_kpis"), ())
    for sector, levels in [("governmental", ("annual", "institution", "specialty")),
                           ("private", ("annual", "institution", "program"))]:
        for level in levels:
            name = f"{sector}_graduates_{level}"
            specs[name] = (getattr(kpi, f"calculate_{name}_kpis"), ())
        for dim in DIMENSIONS:
            for level in ("annual", levels[-1]):
                name = f"{sector}_graduates_{dim}_{level}"
                if sector == "governmental":
                    suffix = "joint_demographic" if dim == "joint" else dim
                    specs[name] = (getattr(kpi, f"calculate_governmental_graduates_{suffix}_kpis"), (level,))
                else:
                    specs[name] = (kpi.calculate_private_graduates_demographic_kpis, (dim, level))
    for level in ("annual", "region", "facility", "category"):
        name = f"private_workforce_{level}"
        specs[name] = (getattr(kpi, f"calculate_{name}_kpis"), ())
        for dim in DIMENSIONS:
            specs[f"private_workforce_{dim}_{level}"] = (
                kpi.calculate_private_workforce_demographic_kpis, (dim, level))
    return specs


class TestSecondaryKPIs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.datasets = build_datasets()
        cls.specs = output_specs()
        cls.original = {name: df.copy(deep=True) for name, df in cls.datasets.items()}
        cls.outputs = {name: fn(cls.datasets, *args) for name, (fn, args) in cls.specs.items()}

    def assert_distribution(self, output, source, parents, dimensions, count, total, share):
        keys = parents + dimensions
        expected = source.groupby(keys)[count].sum().sort_index()
        actual = output.set_index(keys).sort_index()
        self.assertTrue(actual.index.is_unique)
        pd.testing.assert_series_equal(actual[count], expected, check_dtype=False)
        denominator = source.groupby(parents)[count].sum()
        expected_total = actual.reset_index()[parents].merge(
            denominator.rename("expected_total").reset_index(), on=parents,
            how="left", validate="many_to_one")["expected_total"]
        np.testing.assert_array_equal(actual[total], expected_total)
        np.testing.assert_allclose(actual[share], actual[count].to_numpy() /
                                   expected_total.replace(0, np.nan).to_numpy() * 100,
                                   equal_nan=True)
        self.assertTrue(output["unit"].eq("count").all())

    def reject(self, validator, key, cases):
        for label, invalid in cases:
            with self.subTest(dataset=key, case=label):
                with self.assertRaises(ValueError):
                    validator({**self.datasets, key: invalid})

    def test_all_output_structure(self):
        self.assertEqual(len(self.outputs), 49)
        for name, df in self.outputs.items():
            with self.subTest(output=name):
                self.assertEqual(set(df["year"]), set(YEARS))
                self.assertTrue(df.columns.is_unique)
                self.assertFalse(df.duplicated().any())
                self.assertFalse(df.empty)

    def test_hospital_annual_and_cluster(self):
        for flow, total in [("admissions", 300), ("discharges", 270)]:
            with self.subTest(flow=flow):
                annual = self.outputs[f"moh_{flow}_annual"]
                np.testing.assert_array_equal(annual[f"total_{flow}"], [total, total * 2])
                self.assertTrue(annual["health_cluster_count"].eq(2).all())
                self.assertTrue(annual["scope"].eq("MoH health clusters").all())
                self.assertEqual(annual.iloc[0]["gender_source_records"],
                                 ((f"{flow}.xlsx", "a" * 64, 2), (f"{flow}.xlsx", "a" * 64, 3)))
                self.assert_distribution(self.outputs[f"moh_{flow}_cluster"],
                    self.datasets[f"moh_{flow}_by_gender"], ["year"], ["health_cluster_name"],
                    f"{flow}_count", f"total_{flow}", "cluster_share_pct")

    def test_hospital_demographics(self):
        for flow, dim, level in product(("admissions", "discharges"),
                                       ("gender", "nationality"), ("annual", "cluster")):
            with self.subTest(flow=flow, dimension=dim, level=level):
                parents = ["year"] + (["health_cluster_name"] if level == "cluster" else [])
                self.assert_distribution(self.outputs[f"moh_{flow}_{dim}_{level}"],
                    self.datasets[f"moh_{flow}_by_{dim}"], parents, [f"{dim}_name"],
                    f"{flow}_count", f"group_total_{flow}", f"{dim}_share_pct")

    def test_invalid_hospital_data(self):
        for flow in ("admissions", "discharges"):
            key = f"moh_{flow}_by_gender"
            df = self.datasets[key]
            count = f"{flow}_count"
            self.reject(getattr(kpi, f"validate_moh_{flow}_data"), key, [
                ("duplicate", pd.concat([df, df.iloc[[0]]])),
                ("missing demographic", df.iloc[1:]),
                ("mismatch", df.assign(**{count: df[count] + 1})),
                ("invalid scope", df.assign(scope="Private")),
                ("aggregate", df.assign(health_cluster_name="Total")),
                ("invalid year", df.assign(year=0)),
                ("invalid source row", df.assign(source_row=0)),
                ("invalid hash", df.assign(source_sha256="bad")),
                ("invalid unit", df.assign(unit="percent")),
                ("negative", df.assign(**{count: -1})),
                ("fraction", df.assign(**{count: 1.5})),
                ("boolean", df.assign(**{count: True})),
                ("infinite", df.assign(**{count: np.inf})),
                ("missing", df.assign(**{count: np.nan})),
                ("empty", df.iloc[:0]),
                ("missing column", df.drop(columns="source_file")),
            ])

    def test_service_comparison_and_reference(self):
        comparison = self.outputs["moh_service_indicator_comparison"]
        reference = self.outputs["moh_service_indicator_reference"]
        self.assertEqual(len(comparison), 24)
        self.assertEqual(len(reference), 12)
        for year, scale in zip(YEARS, (1, 2)):
            for code, label, unit, ref, delta in INDICATORS:
                expected = ref + (scale - 1) * delta
                row = reference.loc[(reference.year == year) & (reference.indicator_code == code)].iloc[0]
                self.assertEqual(row.moh_reference_value, expected)
                self.assertEqual(row.unit, unit)
                group = comparison.loc[(comparison.year == year) & (comparison.indicator_code == code)]
                group = group.sort_values("health_cluster_name")
                np.testing.assert_allclose(group.difference_from_reference, [-delta, delta])
                self.assertEqual(group.comparison_status.tolist(), ["below_reference", "above_reference"])
                self.assertTrue(group.difference_unit.eq("percentage_points" if unit == "percent" else unit).all())
                self.assertTrue(group.reference_source_sha256.eq("b" * 64).all())

    def test_service_summary(self):
        summary = self.outputs["moh_service_indicator_summary"]
        for year, scale in zip(YEARS, (1, 2)):
            for code, _, _, ref, delta in INDICATORS:
                row = summary.loc[(summary.year == year) & (summary.indicator_code == code)].iloc[0]
                ref += (scale - 1) * delta
                for field, expected in {
                    "minimum_value": ref - delta, "maximum_value": ref + delta,
                    "unweighted_cluster_mean": ref, "median_value": ref,
                    "population_std": delta, "value_range": 2 * delta,
                    "q1_value": ref - delta / 2, "q3_value": ref + delta / 2,
                    "iqr_value": delta, "above_reference_count": 1,
                    "below_reference_count": 1, "equal_reference_count": 0,
                }.items():
                    self.assertAlmostEqual(row[field], expected)
                self.assertEqual(row.aggregation_method, "unweighted_descriptive_statistics")

    def test_invalid_service_data(self):
        key = "moh_service_indicators_by_cluster"
        df = self.datasets[key]
        self.reject(kpi.validate_moh_service_indicators_data, key, [
            ("missing code", df.iloc[1:]),
            ("invalid occupancy", df.assign(indicator_value=101)),
            ("wrong name", df.assign(indicator_name="Other")),
            ("wrong source", df.assign(source_file="different.xlsx")),
            ("wrong unit", df.assign(unit="days")),
        ])

    def test_governmental_annual_and_distributions(self):
        annual = self.outputs["governmental_graduates_annual"]
        np.testing.assert_array_equal(annual.total_graduates, [280, 560])
        self.assertTrue(annual.institution_count.eq(2).all())
        self.assertTrue(annual.source_institution_count.eq(3).all())
        source = self.datasets["governmental_health_graduates"].assign(
            institution_analytical_name=lambda d: d.institution_name.replace({"Al Baha university": "Al Baha University"}))
        for level, dim in [("institution", "institution_analytical_name"), ("specialty", "specialty_group")]:
            self.assert_distribution(self.outputs[f"governmental_graduates_{level}"],
                source, ["year"], [dim], "graduate_count", "total_graduates", f"{level}_share_pct")
        inst = self.outputs["governmental_graduates_institution"]
        alias = inst.loc[inst.institution_analytical_name.eq("Al Baha University")]
        np.testing.assert_array_equal(alias.graduate_count, [30, 60])
        self.assertTrue(alias.institution_rank.eq(2).all())

    def test_governmental_demographics(self):
        for dim, level in product(DIMENSIONS, ("annual", "specialty")):
            with self.subTest(dimension=dim, level=level):
                parents = ["year"] + (["specialty_group"] if level == "specialty" else [])
                self.assert_distribution(self.outputs[f"governmental_graduates_{dim}_{level}"],
                    self.datasets["governmental_health_graduates"], parents, DIMENSIONS[dim],
                    "graduate_count", "group_total_graduates", "demographic_share_pct")

    def test_invalid_governmental_graduates(self):
        key = "governmental_health_graduates"
        df = self.datasets[key]
        overlap = df.loc[df.institution_name.eq("Al Baha university")].assign(institution_name="Al Baha University")
        self.reject(kpi.validate_governmental_health_graduates_data, key, [
            ("alias overlap", pd.concat([df, overlap])),
            ("missing combination", df.iloc[1:]),
            ("wrong sector", df.assign(institution_sector="Private")),
            ("aggregate", df.assign(institution_name="Total")),
            ("unknown specialty", df.assign(specialty_group="Unknown")),
        ])

    def test_private_graduates_annual_and_distributions(self):
        annual = self.outputs["private_graduates_annual"]
        for col, expected in [("total_reported_graduates", 60), ("eligible_graduates", 30), ("ambiguous_graduates", 30)]:
            np.testing.assert_array_equal(annual[col], [expected, expected * 2])
        self.assertTrue(annual.ambiguous_block_count.eq(2).all())
        source = self.datasets["private_health_graduates"]
        inst = self.outputs["private_graduates_institution"]
        self.assert_distribution(inst, source, ["year"], ["institution_block_row", "institution_name"],
                                 "graduate_count", "total_reported_graduates", "institution_share_pct")
        self.assertTrue(inst.loc[inst.institution_block_row.lt(30), "institution_rank"].isna().all())
        self.assertTrue(inst.loc[inst.institution_block_row.eq(30), "institution_rank"].eq(1).all())
        self.assert_distribution(self.outputs["private_graduates_program"], source, ["year"], ["program"],
                                 "graduate_count", "total_reported_graduates", "program_share_pct")

    def test_private_graduate_demographics(self):
        source = self.datasets["private_health_graduates"]
        for dim, level in product(DIMENSIONS, ("annual", "program")):
            with self.subTest(dimension=dim, level=level):
                result = self.outputs[f"private_graduates_{dim}_{level}"]
                parents = ["year"] + (["program"] if level == "program" else [])
                self.assert_distribution(result, source, parents, DIMENSIONS[dim],
                    "graduate_count", "group_total_reported_graduates", "demographic_share_pct")
                keys = parents + DIMENSIONS[dim]
                actual = result.set_index(keys).sort_index()
                for col, subset in [("eligible_graduates", source.loc[source.institution_block_row.eq(30)]),
                                    ("ambiguous_graduates", source.loc[source.institution_block_row.lt(30)])]:
                    expected = subset.groupby(keys).graduate_count.sum().reindex(actual.index, fill_value=0)
                    np.testing.assert_array_equal(actual[col], expected)

    def test_invalid_private_graduates(self):
        key = "private_health_graduates"
        df = self.datasets[key]
        self.reject(kpi.validate_private_health_graduates_data, key, [
            ("missing combination", df.iloc[1:]),
            ("wrong position", df.assign(source_row=df.institution_block_row)),
            ("aggregate", df.assign(program="Total")),
            ("wrong sector", df.assign(institution_sector="Governmental")),
            ("multiple sources", df.assign(source_file=np.where(df.institution_block_row.eq(10), "a.xlsx", "b.xlsx"))),
        ])

    def test_private_workforce_annual_and_distributions(self):
        annual = self.outputs["private_workforce_annual"]
        np.testing.assert_array_equal(annual.total_workforce, [1260, 2520])
        self.assertTrue(annual.region_count.eq(2).all())
        self.assertTrue(annual.facility_type_count.eq(3).all())
        self.assertTrue(annual.facility_reference_sha256.eq("e" * 64).all())
        for level, field in [("region", "region_name"), ("facility", "facility_type_name"), ("category", "category_name")]:
            source = self.datasets[f"private_workforce_by_{'facility' if level == 'facility' else 'region'}"]
            self.assert_distribution(self.outputs[f"private_workforce_{level}"], source,
                ["year"], [field], "workforce_count", "total_workforce", f"{level}_share_pct")

    def test_private_workforce_demographics(self):
        levels = {"annual": [], "region": ["region_name"], "facility": ["facility_type_name"], "category": ["category_name"]}
        for dim, level in product(DIMENSIONS, levels):
            with self.subTest(dimension=dim, level=level):
                source = self.datasets[f"private_workforce_by_{'facility' if level == 'facility' else 'region'}"]
                self.assert_distribution(self.outputs[f"private_workforce_{dim}_{level}"], source,
                    ["year"] + levels[level], DIMENSIONS[dim], "workforce_count",
                    "group_total_workforce", "demographic_share_pct")

    def test_invalid_private_workforce(self):
        key = "private_workforce_by_facility"
        df = self.datasets[key]
        self.reject(kpi.validate_private_workforce_data, key, [
            ("missing combination", df.iloc[1:]),
            ("missing facility", df.loc[df.facility_type_name.ne("Hospitals")]),
            ("reference mismatch", df.assign(reference_sha256="a" * 64)),
            ("count mismatch", df.assign(workforce_count=df.workforce_count + 1)),
            ("aggregate", df.assign(facility_type_name="Total")),
        ])

    def test_zero_counts(self):
        zero = {name: df.copy() for name, df in self.datasets.items()}
        for df in zero.values():
            for col in ("admissions_count", "discharges_count", "graduate_count", "workforce_count"):
                if col in df:
                    df[col] = 0
        for name, (fn, args) in self.specs.items():
            if name.startswith("moh_service_indicator"):
                continue
            with self.subTest(output=name):
                out = fn(zero, *args)
                for col in out.columns:
                    if col.endswith("_share_pct") or col.endswith("_rank"):
                        self.assertTrue(out[col].isna().all(), col)
                for col in ("total_admissions", "total_discharges", "total_graduates", "total_reported_graduates", "total_workforce"):
                    if col in out:
                        self.assertTrue(out[col].eq(0).all(), col)

    def test_column_and_row_order_and_input_integrity(self):
        reordered = {name: df.iloc[::-1, ::-1].reset_index(drop=True) for name, df in self.datasets.items()}
        for name, (fn, args) in self.specs.items():
            with self.subTest(output=name):
                pd.testing.assert_frame_equal(fn(reordered, *args), self.outputs[name])
        for name, source in self.original.items():
            pd.testing.assert_frame_equal(self.datasets[name], source)


if __name__ == "__main__":
    unittest.main()
