"""Database-independent regression tests for advanced healthcare KPIs."""

import unittest

import numpy as np
import pandas as pd

from src.analytics import advanced_kpis as kpi


# Synthetic, validated KPI distributions; no database or raw files required.
YEARS = (2024, 2028)
DISTRIBUTIONS = (
    ("primary", "inpatients_sector", "sector_name", "inpatient_count",
     "sector_inpatients_unit", (50, 30, 20)),
    ("primary", "phc_workforce_category", "category_name", "category_workforce",
     "workforce_unit", (10, 20, 30, 40, 50, 60)),
    ("secondary", "moh_admissions_cluster", "health_cluster_name", "admissions_count",
     "unit", (10, 20, 30, 40)),
    ("secondary", "moh_discharges_cluster", "health_cluster_name", "discharges_count",
     "unit", (20, 20, 20, 60)),
    ("secondary", "governmental_graduates_institution", "institution_analytical_name",
     "graduate_count", "unit", (30, 70)),
    ("secondary", "governmental_graduates_specialty", "specialty_group",
     "graduate_count", "unit", (10, 10, 10, 10, 20, 20, 20)),
    ("secondary", "private_graduates_program", "program", "graduate_count",
     "unit", (10, 20, 30, 40)),
    ("secondary", "private_workforce_region", "region_name", "workforce_count",
     "unit", (40, 60, 80, 20)),
    ("secondary", "private_workforce_facility", "facility_type_name", "workforce_count",
     "unit", (50, 50, 100)),
    ("secondary", "private_workforce_category", "category_name", "workforce_count",
     "unit", (10, 20, 30, 40, 50, 50)),
)
NATIONALITIES = (
    ("primary", "phc_workforce_category", "phc_workforce_category", "category_name",
     "saudi_workforce", "category_workforce", (5, 10, 20, 30, 40, 45)),
    ("secondary", "moh_admissions_nationality_cluster", "moh_admissions_cluster",
     "health_cluster_name", "admissions_count", "group_total_admissions", (5, 10, 20, 25)),
    ("secondary", "moh_discharges_nationality_cluster", "moh_discharges_cluster",
     "health_cluster_name", "discharges_count", "group_total_discharges", (10, 10, 10, 30)),
    ("secondary", "private_workforce_nationality_region", "private_workforce_region",
     "region_name", "workforce_count", "group_total_workforce", (10, 30, 40, 20)),
    ("secondary", "private_workforce_nationality_facility", "private_workforce_facility",
     "facility_type_name", "workforce_count", "group_total_workforce", (10, 40, 50)),
    ("secondary", "private_workforce_nationality_category", "private_workforce_category",
     "category_name", "workforce_count", "group_total_workforce", (0, 5, 10, 20, 30, 35)),
)


def build_kpis():
    outputs = {"primary": {}, "secondary": {}}
    for section, name, dim, value, unit, counts in DISTRIBUTIONS:
        rows = []
        for year, scale in zip(YEARS, (1, 2)):
            for i, count in enumerate(counts, 1):
                row = {"year": year, dim: f"Group {i}", value: count * scale,
                       unit: "count", "scope": "Synthetic test scope",
                       "source_file": f"{name}.csv"}
                if name.startswith("moh_"):
                    flow = name.split("_")[1]
                    row.update(scope="MoH health clusters", **{
                        f"total_{flow}": sum(counts) * scale,
                        "gender_source_records": ((f"{flow}.xlsx", "a" * 64, i),),
                        "nationality_source_records": ((f"{flow}.xlsx", "a" * 64, i),),
                    })
                rows.append(row)
        outputs[section][name] = pd.DataFrame(rows)

    for section, name, base, dim, value, total, saudi in NATIONALITIES:
        source = outputs[section][base]
        count_col = next(spec[3] for spec in DISTRIBUTIONS if spec[1] == base)
        if section == "primary":
            source[value] = np.tile(saudi, len(YEARS)) * np.repeat([1, 2], len(saudi))
            continue
        rows = []
        for row in source.to_dict("records"):
            i = int(row[dim].split()[-1]) - 1
            scale = 1 if row["year"] == YEARS[0] else 2
            n = saudi[i] * scale
            for nationality, count in [("Saudi", n), ("Non-Saudi", row[count_col] - n)]:
                rows.append({**row, "nationality_name": nationality,
                             total: row[count_col], value: count})
        outputs[section][name] = pd.DataFrame(rows)
    return outputs


class TestAdvancedKPIs(unittest.TestCase):
    def setUp(self):
        self.kpis = build_kpis()

    def replace(self, section, name, data):
        return {**self.kpis, section: {**self.kpis[section], name: data}}

    def test_concentration_distributions(self):
        result = kpi.calculate_healthcare_concentration_kpis(self.kpis)
        self.assertEqual(result.shape, (20, 14))
        self.assertFalse(result.duplicated(["source_kpi", "year"]).any())
        for section, name, dim, value, unit, counts in DISTRIBUTIONS:
            with self.subTest(output=name):
                rows = result[result["source_kpi"].eq(name)]
                self.assertEqual(rows["year"].tolist(), list(YEARS))
                self.assertTrue(rows["source_section"].eq(section).all())
                self.assertTrue(rows["distribution_dimension"].eq(dim).all())
                self.assertTrue(rows["group_count"].eq(len(counts)).all())
                np.testing.assert_array_equal(rows["total_count"], [sum(counts), 2 * sum(counts)])
                expected_hhi = sum(c * c for c in counts) / sum(counts) ** 2
                np.testing.assert_allclose(rows["hhi"], expected_hhi)
                if len(counts) <= 3:
                    self.assertTrue(rows["cr3_pct"].isna().all())
                    self.assertFalse(rows["cr3_applicable"].any())
                else:
                    expected_cr3 = sum(sorted(counts)[-3:]) / sum(counts) * 100
                    np.testing.assert_allclose(rows["cr3_pct"], expected_cr3)
                    self.assertTrue(rows["cr3_applicable"].all())
                self.assertTrue(rows["source_lineage"].map(bool).all())
        for column, unit in [("count_unit", "count"), ("cr3_unit", "percent"),
                             ("hhi_unit", "dimensionless")]:
            self.assertTrue(result[column].eq(unit).all())

    def test_nationality_distributions(self):
        result = kpi.calculate_nationality_share_gap_kpis(self.kpis)
        self.assertEqual(result.shape, (54, 17))
        self.assertFalse(result.duplicated(["source_kpi", "year", "group_name"]).any())
        for section, name, base, dim, value, total, saudi in NATIONALITIES:
            counts = next(spec[-1] for spec in DISTRIBUTIONS if spec[1] == base)
            for year, scale in zip(YEARS, (1, 2)):
                with self.subTest(output=name, year=year):
                    rows = result[result["source_kpi"].eq(name) & result["year"].eq(year)]
                    self.assertEqual(len(rows), len(counts))
                    np.testing.assert_array_equal(rows["saudi_count"], np.array(saudi) * scale)
                    np.testing.assert_array_equal(rows["group_total_count"], np.array(counts) * scale)
                    self.assertTrue(rows["annual_saudi_count"].eq(sum(saudi) * scale).all())
                    self.assertTrue(rows["annual_total_count"].eq(sum(counts) * scale).all())
                    shares = np.array(saudi) / np.array(counts) * 100
                    benchmark = sum(saudi) / sum(counts) * 100
                    np.testing.assert_allclose(rows["saudi_share_pct"], shares)
                    np.testing.assert_allclose(rows["annual_saudi_share_pct"], benchmark)
                    np.testing.assert_allclose(rows["nationality_share_gap_pp"], shares - benchmark)
                    self.assertAlmostEqual(np.average(rows["nationality_share_gap_pp"], weights=counts), 0)
                    self.assertTrue(rows["distribution_dimension"].eq(dim).all())
                    original = self.kpis[section][name]
                    if section == "secondary":
                        original = original[original["nationality_name"].eq("Saudi")]
                    original = original[original["year"].eq(year)].set_index(dim)
                    for row in rows.itertuples(index=False):
                        lineage = dict(row.source_lineage)
                        self.assertEqual(lineage["source_file"], original.loc[row.group_name, "source_file"])
        for column, unit in [("count_unit", "count"), ("share_unit", "percent"),
                             ("gap_unit", "percentage_points")]:
            self.assertTrue(result[column].eq(unit).all())

    def test_hospital_flow_shares(self):
        result = kpi.calculate_hospital_flow_share_gap_kpis(self.kpis)
        self.assertEqual(result.shape, (8, 19))
        self.assertFalse(result.duplicated(["year", "health_cluster_name"]).any())
        for year, scale in zip(YEARS, (1, 2)):
            rows = result[result["year"].eq(year)]
            np.testing.assert_array_equal(rows["admissions_count"], np.array([10, 20, 30, 40]) * scale)
            np.testing.assert_array_equal(rows["discharges_count"], np.array([20, 20, 20, 60]) * scale)
            np.testing.assert_allclose(rows["admissions_share_pct"], [10, 20, 30, 40])
            discharge_shares = np.array([20, 20, 20, 60]) / 120 * 100
            np.testing.assert_allclose(rows["discharges_share_pct"], discharge_shares)
            np.testing.assert_allclose(rows["hospital_flow_share_gap_pp"], np.array([10, 20, 30, 40]) - discharge_shares)
            self.assertAlmostEqual(rows["hospital_flow_share_gap_pp"].sum(), 0)
            for flow in ("admissions", "discharges"):
                source = self.kpis["secondary"][f"moh_{flow}_cluster"]
                source = source[source["year"].eq(year)]
                self.assertTrue(rows[f"total_{flow}"].eq((100 if flow == "admissions" else 120) * scale).all())
                for field in ("gender_source_records", "nationality_source_records"):
                    self.assertEqual(rows[f"{flow}_{field}"].tolist(), source[field].tolist())
        self.assertTrue(result["gap_unit"].eq("percentage_points").all())

    def test_zero_totals_and_zero_groups(self):
        name = "private_workforce_region"
        data = self.kpis["secondary"][name].assign(workforce_count=0)
        result = kpi.calculate_healthcare_concentration_kpis(self.replace("secondary", name, data))
        self.assertTrue(result.loc[result["source_kpi"].eq(name), ["cr3_pct", "hhi"]].isna().all().all())
        name = "private_workforce_nationality_region"
        data = self.kpis["secondary"][name].copy()
        mask = data["region_name"].eq("Group 1")
        data.loc[mask, ["workforce_count", "group_total_workforce"]] = 0
        result = kpi.calculate_nationality_share_gap_kpis(self.replace("secondary", name, data))
        rows = result[result["source_kpi"].eq(name)]
        self.assertTrue(rows.loc[rows["group_name"].eq("Group 1"), "nationality_share_gap_pp"].isna().all())
        self.assertTrue(rows["annual_saudi_share_pct"].notna().all())
        data = data.assign(workforce_count=0, group_total_workforce=0)
        result = kpi.calculate_nationality_share_gap_kpis(self.replace("secondary", name, data))
        rows = result[result["source_kpi"].eq(name)]
        self.assertTrue(rows[["saudi_share_pct", "annual_saudi_share_pct", "nationality_share_gap_pp"]].isna().all().all())
        name = "moh_admissions_cluster"
        data = self.kpis["secondary"][name].assign(admissions_count=0, total_admissions=0)
        result = kpi.calculate_hospital_flow_share_gap_kpis(self.replace("secondary", name, data))
        self.assertTrue(result["hospital_flow_share_gap_pp"].isna().all())
        self.assertTrue(result["discharges_share_pct"].notna().all())

    def test_invalid_concentration(self):
        name = "private_workforce_region"
        data = self.kpis["secondary"][name]
        cases = [data.iloc[:0], pd.concat([data, data.iloc[[0]]]),
                 data.assign(unit="percent"), data.assign(workforce_count=-1),
                 data.assign(workforce_count=np.inf)]
        for i, invalid in enumerate(cases):
            with self.subTest(case=i), self.assertRaises(ValueError):
                kpi.calculate_healthcare_concentration_kpis(self.replace("secondary", name, invalid))

    def test_invalid_nationality(self):
        name = "private_workforce_nationality_region"
        data = self.kpis["secondary"][name]
        cases = [pd.concat([data, data.iloc[[0]]]), data.assign(unit="percent"),
                 data.assign(workforce_count=-1), data.assign(group_total_workforce=1),
                 data[data["nationality_name"].eq("Saudi")], data.assign(scope=None)]
        for i, invalid in enumerate(cases):
            with self.subTest(case=i), self.assertRaises(ValueError):
                kpi.calculate_nationality_share_gap_kpis(self.replace("secondary", name, invalid))

    def test_invalid_hospital_flow(self):
        name = "moh_discharges_cluster"
        data = self.kpis["secondary"][name]
        missing = data.iloc[1:].copy()
        missing["total_discharges"] = missing.groupby("year")["discharges_count"].transform("sum")
        cases = [pd.concat([data, data.iloc[[0]]]), data.assign(unit="percent"),
                 data.assign(scope="Private hospitals"), data.assign(discharges_count=-1),
                 data.assign(total_discharges=1), missing, data.assign(year=data["year"] + 1)]
        for i, invalid in enumerate(cases):
            with self.subTest(case=i), self.assertRaises(ValueError):
                kpi.calculate_hospital_flow_share_gap_kpis(self.replace("secondary", name, invalid))

    def test_future_year_independence(self):
        name = "moh_admissions_cluster"
        data = self.kpis["secondary"][name].copy()
        mask = data["year"].eq(2028) & data["health_cluster_name"].eq("Group 1")
        data.loc[mask, "admissions_count"] *= 2
        data["total_admissions"] = data.groupby("year")["admissions_count"].transform("sum")
        result = kpi.calculate_hospital_flow_share_gap_kpis(self.replace("secondary", name, data))
        old = result[result["year"].eq(2024)]
        new = result[result["year"].eq(2028)]
        np.testing.assert_allclose(old["hospital_flow_share_gap_pp"],
                                   np.array([10, 20, 30, 40]) - np.array([20, 20, 20, 60]) / 120 * 100)
        np.testing.assert_allclose(new["admissions_share_pct"], np.array([40, 40, 60, 80]) / 220 * 100)
        self.assertAlmostEqual(new["hospital_flow_share_gap_pp"].sum(), 0)

    def test_order_and_input_integrity(self):
        original = {section: {name: data.copy(deep=True) for name, data in outputs.items()}
                    for section, outputs in self.kpis.items()}
        reordered = {section: {name: data.iloc[::-1, ::-1].reset_index(drop=True)
                               for name, data in outputs.items()}
                     for section, outputs in self.kpis.items()}
        for calculate in (kpi.calculate_healthcare_concentration_kpis,
                          kpi.calculate_nationality_share_gap_kpis,
                          kpi.calculate_hospital_flow_share_gap_kpis):
            with self.subTest(function=calculate.__name__):
                expected, actual = calculate(self.kpis), calculate(reordered)
                # Compare outputs without normalizing lineage ordering.
                pd.testing.assert_frame_equal(expected, actual)
        for section, outputs in original.items():
            for name, data in outputs.items():
                pd.testing.assert_frame_equal(self.kpis[section][name], data)


if __name__ == "__main__":
    unittest.main()
