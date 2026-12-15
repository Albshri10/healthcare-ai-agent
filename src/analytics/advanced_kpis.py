"""Advanced healthcare metrics derived from validated KPI outputs."""

import numpy as np
import pandas as pd

from src.analytics.metrics import (
    calculate_concentration_ratio,
    calculate_hhi,
    calculate_percentage
)


def calculate_healthcare_concentration_kpis(
    kpis: dict[str, dict[str, pd.DataFrame]]
) -> pd.DataFrame:
    """Calculate healthcare distribution concentration metrics."""

    configurations = {
        "primary": {
            "inpatients_sector": (
                "sector_name", "inpatient_count",
                "sector_inpatients_unit"
            ),
            "phc_workforce_category": (
                "category_name", "category_workforce",
                "workforce_unit"
            )
        },
        "secondary": {
            "moh_admissions_cluster": (
                "health_cluster_name", "admissions_count", "unit"
            ),
            "moh_discharges_cluster": (
                "health_cluster_name", "discharges_count", "unit"
            ),
            "governmental_graduates_institution": (
                "institution_analytical_name", "graduate_count", "unit"
            ),
            "governmental_graduates_specialty": (
                "specialty_group", "graduate_count", "unit"
            ),
            "private_graduates_program": (
                "program", "graduate_count", "unit"
            ),
            "private_workforce_region": (
                "region_name", "workforce_count", "unit"
            ),
            "private_workforce_facility": (
                "facility_type_name", "workforce_count", "unit"
            ),
            "private_workforce_category": (
                "category_name", "workforce_count", "unit"
            )
        }
    }

    records = []

    for section, configurations_by_name in configurations.items():

        for name, (dimension, value_column, unit_column) in (
            configurations_by_name.items()
        ):

            data = kpis[section][name]

            if data.empty or data.duplicated(["year", dimension]).any():
                raise ValueError(f"{name}: Invalid distribution records.")

            for year, group in data.groupby("year", sort=True):

                if not group[unit_column].eq("count").all():
                    raise ValueError(f"{name}: Invalid concentration unit.")

                if group["scope"].nunique(dropna=False) != 1:
                    raise ValueError(f"{name}: Inconsistent scope.")

                values = group[value_column]

                cr3 = calculate_concentration_ratio(values)
                hhi = calculate_hhi(values)

                lineage_columns = sorted(
                    column for column in group.columns
                    if "source" in column or column.startswith("reference_")
                )

                lineage = tuple(
                    (
                        column,
                        tuple(sorted(dict.fromkeys(group[column]), key=repr))
                    )
                    for column in lineage_columns
                    if column != "source_record_count"
                )

                records.append({
                    "year": int(year),
                    "distribution_dimension": dimension,
                    "group_count": len(group),
                    "total_count": values.sum(),
                    "cr3_pct": cr3,
                    "hhi": hhi,
                    "cr3_applicable": pd.notna(cr3),
                    "count_unit": "count",
                    "cr3_unit": "percent",
                    "hhi_unit": "dimensionless",
                    "scope": group["scope"].iloc[0],
                    "source_section": section,
                    "source_kpi": name,
                    "source_lineage": lineage
                })

    return pd.DataFrame(records).sort_values(
        ["source_section", "source_kpi", "year"]
    ).reset_index(drop=True)


def calculate_nationality_share_gap_kpis(
    kpis: dict[str, dict[str, pd.DataFrame]]
) -> pd.DataFrame:
    """Calculate Saudi share gaps within comparable healthcare scopes."""

    configurations = [
        ("primary", "phc_workforce_category",
         "category_name", "saudi_workforce",
         "category_workforce", "workforce_unit"),

        ("secondary", "moh_admissions_nationality_cluster",
         "health_cluster_name", "admissions_count",
         "group_total_admissions", "unit"),

        ("secondary", "moh_discharges_nationality_cluster",
         "health_cluster_name", "discharges_count",
         "group_total_discharges", "unit")
    ]

    for level, dimension in [
        ("region", "region_name"),
        ("facility", "facility_type_name"),
        ("category", "category_name")
    ]:
        configurations.append((
            "secondary",
            f"private_workforce_nationality_{level}",
            dimension,
            "workforce_count",
            "group_total_workforce",
            "unit"
        ))

    outputs = []

    for section, name, dimension, value, total, unit in configurations:

        data = kpis[section][name].copy()
        keys = ["year", dimension]

        if data.empty or not data[unit].eq("count").all():
            raise ValueError(f"{name}: Invalid dataset or unit.")

        if data[keys + ["scope"]].isna().any().any():
            raise ValueError(f"{name}: Missing group metadata.")

        if not data.groupby("year")["scope"].nunique().eq(1).all():
            raise ValueError(f"{name}: Inconsistent scope.")

        counts = data[[value, total]].apply(pd.to_numeric)

        if (
            not np.isfinite(counts.to_numpy()).all()
            or counts.lt(0).any().any()
            or counts[value].gt(counts[total]).any()
        ):
            raise ValueError(f"{name}: Invalid counts.")

        data[[value, total]] = counts

        if section == "secondary":

            if data.duplicated(keys + ["nationality_name"]).any():
                raise ValueError(f"{name}: Duplicate nationality records.")

            for _, group in data.groupby(keys):

                if set(group["nationality_name"]) != {"Saudi", "Non-Saudi"}:
                    raise ValueError(f"{name}: Invalid nationality coverage.")

                if not group[total].eq(group[value].sum()).all():
                    raise ValueError(f"{name}: Nationality totals mismatch.")

            data = data.loc[data["nationality_name"].eq("Saudi")].copy()

        if data.duplicated(keys).any():
            raise ValueError(f"{name}: Duplicate group records.")

        result = data[
            keys + [value, total, "scope"]
        ].rename(columns={
            dimension: "group_name",
            value: "saudi_count",
            total: "group_total_count"
        })

        result["annual_saudi_count"] = (
            result.groupby("year")["saudi_count"].transform("sum")
        )

        result["annual_total_count"] = (
            result.groupby("year")["group_total_count"].transform("sum")
        )

        result["saudi_share_pct"] = calculate_percentage(
            result["saudi_count"],
            result["group_total_count"]
        )

        result["annual_saudi_share_pct"] = calculate_percentage(
            result["annual_saudi_count"],
            result["annual_total_count"]
        )

        result["nationality_share_gap_pp"] = (
            result["saudi_share_pct"]
            - result["annual_saudi_share_pct"]
        )

        lineage_columns = sorted(
            column for column in data.columns
            if "source" in column or column.startswith("reference_")
        )

        result["source_lineage"] = [
            tuple(zip(lineage_columns, row))
            for row in data[lineage_columns].itertuples(
                index=False, name=None
            )
        ]

        result["distribution_dimension"] = dimension
        result["count_unit"] = "count"
        result["share_unit"] = "percent"
        result["gap_unit"] = "percentage_points"
        result["source_section"] = section
        result["source_kpi"] = name

        outputs.append(result)

    return pd.concat(outputs, ignore_index=True).sort_values(
        ["source_section", "source_kpi", "year", "group_name"]
    ).reset_index(drop=True)


def calculate_hospital_flow_share_gap_kpis(
    kpis: dict[str, dict[str, pd.DataFrame]]
) -> pd.DataFrame:
    """Compare admission and discharge shares across MoH clusters."""

    keys = ["year", "health_cluster_name", "scope", "unit"]
    lineage = ["gender_source_records", "nationality_source_records"]

    validated = {}

    for flow in ["admissions", "discharges"]:

        name = f"moh_{flow}_cluster"
        data = kpis["secondary"][name].copy()

        value = f"{flow}_count"
        total = f"total_{flow}"

        required = keys + [value, total] + lineage

        if data.empty or data[required].isna().any().any():
            raise ValueError(f"{name}: Missing hospital flow data.")

        if data.duplicated(["year", "health_cluster_name"]).any():
            raise ValueError(f"{name}: Duplicate cluster records.")

        if not data["unit"].eq("count").all():
            raise ValueError(f"{name}: Invalid unit.")

        if not data["scope"].eq("MoH health clusters").all():
            raise ValueError(f"{name}: Invalid scope.")

        counts = data[[value, total]].apply(pd.to_numeric)

        if (
            not np.isfinite(counts.to_numpy()).all()
            or counts.lt(0).any().any()
            or counts.mod(1).ne(0).any().any()
        ):
            raise ValueError(f"{name}: Invalid counts.")

        data[[value, total]] = counts

        expected_total = (
            data.groupby("year")[value].transform("sum")
        )

        if not data[total].eq(expected_total).all():
            raise ValueError(f"{name}: Annual totals mismatch.")

        data[f"{flow}_share_pct"] = calculate_percentage(
            data[value], data[total]
        )

        data = data.rename(columns={
            column: f"{flow}_{column}"
            for column in lineage
        })

        validated[flow] = data[
            keys + [
                value,
                total,
                f"{flow}_share_pct",
                *[f"{flow}_{column}" for column in lineage]
            ]
        ]

    result = validated["admissions"].merge(
        validated["discharges"],
        on=keys,
        how="outer",
        validate="one_to_one",
        indicator=True
    )

    if not result["_merge"].eq("both").all():
        raise ValueError(
            "Hospital flow: Inconsistent year or cluster coverage."
        )

    result = result.drop(columns="_merge")

    result["hospital_flow_share_gap_pp"] = (
        result["admissions_share_pct"]
        - result["discharges_share_pct"]
    )

    result["share_unit"] = "percent"
    result["gap_unit"] = "percentage_points"
    result["admissions_source_kpi"] = "moh_admissions_cluster"
    result["discharges_source_kpi"] = "moh_discharges_cluster"

    return result.sort_values(
        ["year", "health_cluster_name"]
    ).reset_index(drop=True)