"""Governmental health graduate KPIs."""

import numpy as np
import pandas as pd

from src.analytics.metrics import calculate_percentage
from .validation import _validate_secondary_table
from .lineage import _graduate_source_records


GOVERNMENTAL_GRADUATE_SPECIALTY_GROUPS = {
    "Colleges of Applied Medical Sciences",
    "Colleges of Medicine",
    "Colleges of Nursing",
    "Colleges of Pharmacy",
    "Colleges of Dentistry",
    "Other Colleges",
    "Colleges of Public Health & Health Informatics"
}


GOVERNMENTAL_INSTITUTION_ALIASES = {
    "Al Baha university": "Al Baha University"
}


def _validate_governmental_health_graduates_data(
    datasets: dict[str, pd.DataFrame]
) -> pd.DataFrame:
    """Validate governmental health graduate records."""

    dataset_name = "governmental_health_graduates"

    keys = [
        "year",
        "institution_name",
        "specialty_group",
        "gender_name",
        "nationality_name"
    ]

    data = _validate_secondary_table(
        df=datasets[dataset_name],
        name=dataset_name,
        keys=keys,
        value_column="graduate_count",
        expected_units={"count"},
        integer_values=True,
        extra_columns=(
            "institution_sector",
            "classification_level"
        )
    )

    # Validate institution sector

    if not data["institution_sector"].eq(
        "Governmental"
    ).all():
        raise ValueError(
            f"{dataset_name}: Invalid institution sector."
        )

    # Validate classification level

    if not data["classification_level"].eq(
        "specialty_group"
    ).all():
        raise ValueError(
            f"{dataset_name}: Invalid classification level."
        )

    # Validate specialty groups

    expected_specialties = (
        GOVERNMENTAL_GRADUATE_SPECIALTY_GROUPS
    )

    unknown_specialties = (
        set(data["specialty_group"])
        - expected_specialties
    )

    if unknown_specialties:
        raise ValueError(
            f"{dataset_name}: Unknown specialty groups: "
            f"{sorted(unknown_specialties, key=str)}."
        )

    # Validate yearly specialty coverage

    for year, group in data.groupby("year"):

        actual_specialties = set(
            group["specialty_group"]
        )

        if actual_specialties != expected_specialties:
            raise ValueError(
                f"{dataset_name}: Incomplete specialty coverage "
                f"for {year}. "
                f"Missing: "
                f"{sorted(expected_specialties - actual_specialties)}."
            )

    # Validate gender categories

    expected_genders = {
        "Male",
        "Female"
    }

    if not set(data["gender_name"]).issubset(
        expected_genders
    ):
        raise ValueError(
            f"{dataset_name}: Invalid gender categories."
        )

    # Validate nationality categories

    expected_nationalities = {
        "Saudi",
        "Non-Saudi"
    }

    if not set(data["nationality_name"]).issubset(
        expected_nationalities
    ):
        raise ValueError(
            f"{dataset_name}: Invalid nationality categories."
        )

    # Reject aggregate institution records

    invalid_institutions = (
        data["institution_name"]
        .astype(str)
        .str.strip()
        .str.casefold()
        .isin({
            "total",
            "grand total",
            "all institutions",
            "subtotal",
            "sub total"
        })
    )

    if invalid_institutions.any():
        raise ValueError(
            f"{dataset_name}: Aggregate institution "
            "records are not allowed."
        )

    # Define expected joint demographic combinations

    expected_combinations = {
        (gender, nationality)
        for gender in expected_genders
        for nationality in expected_nationalities
    }

    # Validate joint demographic coverage

    grouping_columns = [
        "year",
        "institution_name",
        "specialty_group"
    ]

    for group_key, group in data.groupby(
        grouping_columns
    ):

        actual_combinations = set(
            group[
                [
                    "gender_name",
                    "nationality_name"
                ]
            ].itertuples(index=False, name=None)
        )

        if actual_combinations != expected_combinations:
            raise ValueError(
                f"{dataset_name}: Incomplete demographic "
                f"coverage for {group_key}. "
                f"Missing: "
                f"{sorted(expected_combinations - actual_combinations)}."
            )

    # Preserve source names and create analytical names

    data["institution_analytical_name"] = (
        data["institution_name"].replace(
            GOVERNMENTAL_INSTITUTION_ALIASES
        )
    )

    # Detect overlapping records after name normalization

    analytical_keys = [
        "year",
        "institution_analytical_name",
        "specialty_group",
        "gender_name",
        "nationality_name"
    ]

    if data.duplicated(
        subset=analytical_keys
    ).any():
        raise ValueError(
            f"{dataset_name}: Overlapping records after "
            "institution name normalization."
        )

    return data


def validate_governmental_health_graduates_data(
    datasets: dict[str, pd.DataFrame]
) -> None:
    """Validate all governmental health graduate records."""

    _validate_governmental_health_graduates_data(
        datasets
    )


def calculate_governmental_graduates_annual_kpis(
    datasets: dict[str, pd.DataFrame]
) -> pd.DataFrame:
    """Calculate annual governmental health graduate KPIs."""

    data = _validate_governmental_health_graduates_data(
        datasets
    )

    return _calculate_governmental_graduates_annual_kpis_from_validated(data)


def _calculate_governmental_graduates_annual_kpis_from_validated(
    data: pd.DataFrame
) -> pd.DataFrame:
    """Calculate using inputs validated by the caller."""

    records = []

    for year, group in data.groupby("year", sort=True):

        # Calculate total graduates

        total_graduates = int(
            group["graduate_count"].sum()
        )

        # Count normalized educational institution names

        institution_count = int(
            group["institution_analytical_name"].nunique()
        )

        # Preserve the number of original institution names

        source_institution_count = int(
            group["institution_name"].nunique()
        )

        # Count specialty groups

        specialty_group_count = int(
            group["specialty_group"].nunique()
        )

        # Count unique institution-specialty combinations

        institution_specialty_count = len(
            group[
                [
                    "institution_analytical_name",
                    "specialty_group"
                ]
            ].drop_duplicates()
        )

        # Preserve source lineage

        source_records = tuple(
            group[
                [
                    "source_file",
                    "source_sha256"
                ]
            ]
            .drop_duplicates()
            .sort_values(
                ["source_file", "source_sha256"]
            )
            .itertuples(index=False, name=None)
        )

        # Build annual KPI record

        records.append({
            "year": int(year),
            "total_graduates": total_graduates,
            "institution_count": institution_count,
            "source_institution_count": source_institution_count,
            "specialty_group_count": specialty_group_count,
            "institution_specialty_count": (
                institution_specialty_count
            ),
            "source_record_count": len(group),
            "institution_sector": "Governmental",
            "classification_level": "specialty_group",
            "unit": "count",
            "scope": "Governmental health colleges",
            "source_records": source_records
        })

    return pd.DataFrame(records).sort_values(
        "year"
    ).reset_index(drop=True)


def calculate_governmental_graduates_institution_kpis(
    datasets: dict[str, pd.DataFrame]
) -> pd.DataFrame:
    """Calculate governmental graduate KPIs by institution."""

    data = _validate_governmental_health_graduates_data(
        datasets
    )

    return _calculate_governmental_graduates_institution_kpis_from_validated(data)


def _calculate_governmental_graduates_institution_kpis_from_validated(
    data: pd.DataFrame
) -> pd.DataFrame:
    """Calculate using inputs validated by the caller."""

    records = []

    grouping_columns = [
        "year",
        "institution_analytical_name"
    ]

    # Calculate institution-level indicators

    for group_key, group in data.groupby(
        grouping_columns,
        sort=True
    ):

        year, institution = group_key

        source_institution_names = tuple(sorted(
            group["institution_name"].unique()
        ))

        source_records = tuple(
            group[
                ["source_file", "source_sha256"]
            ]
            .drop_duplicates()
            .sort_values(
                ["source_file", "source_sha256"]
            )
            .itertuples(index=False, name=None)
        )

        records.append({
            "year": int(year),

            "institution_analytical_name": institution,

            "graduate_count": int(
                group["graduate_count"].sum()
            ),

            "specialty_group_count": int(
                group["specialty_group"].nunique()
            ),

            "source_institution_names": (
                source_institution_names
            ),

            "source_institution_count": len(
                source_institution_names
            ),

            "source_record_count": len(group),

            "source_records": source_records,

            "institution_sector": "Governmental",

            "classification_level": "specialty_group",

            "unit": "count",

            "scope": "Governmental health colleges"
        })

    result = pd.DataFrame(records)

    # Calculate annual denominator

    result["total_graduates"] = (
        result.groupby("year")["graduate_count"]
        .transform("sum")
    )

    # Calculate institution contribution percentages

    result["institution_share_pct"] = (
        calculate_percentage(
            result["graduate_count"],
            result["total_graduates"]
        )
    )

    result["share_unit"] = "percent"

    # Rank institutions independently for each year

    result["institution_rank"] = (
        result.groupby("year")["graduate_count"]
        .rank(
            method="min",
            ascending=False
        )
        .astype("Int64")
    )

    # Do not rank institutions when annual totals are zero

    result.loc[
        result["total_graduates"].eq(0),
        "institution_rank"
    ] = pd.NA

    # Validate annual totals against source data

    expected_totals = (
        data.groupby("year")["graduate_count"]
        .sum()
        .sort_index()
    )

    actual_totals = (
        result.groupby("year")["graduate_count"]
        .sum()
        .sort_index()
    )

    if not actual_totals.equals(expected_totals):
        raise ValueError(
            "Governmental graduates: "
            "Institution and annual totals do not match."
        )

    # Validate contribution percentages

    for year, group in result.groupby("year"):

        annual_total = group["graduate_count"].sum()

        shares = group["institution_share_pct"]

        if annual_total > 0:

            if not shares.between(0, 100).all():
                raise ValueError(
                    "Governmental graduates: "
                    f"Invalid institution shares for {year}."
                )

            if not np.isclose(shares.sum(), 100.0):
                raise ValueError(
                    "Governmental graduates: "
                    f"Institution shares do not reconcile "
                    f"for {year}."
                )

        elif not shares.isna().all():

            raise ValueError(
                "Governmental graduates: "
                f"Undefined shares expected for {year}."
            )

    return result[
        [
            "year",
            "institution_analytical_name",
            "graduate_count",
            "total_graduates",
            "institution_share_pct",
            "institution_rank",
            "specialty_group_count",
            "source_institution_names",
            "source_institution_count",
            "source_record_count",
            "institution_sector",
            "classification_level",
            "unit",
            "share_unit",
            "scope",
            "source_records"
        ]
    ].sort_values(
        [
            "year",
            "institution_rank",
            "institution_analytical_name"
        ]
    ).reset_index(drop=True)


def calculate_governmental_graduates_specialty_kpis(
    datasets: dict[str, pd.DataFrame]
) -> pd.DataFrame:
    """Calculate governmental graduate KPIs by specialty group."""

    data = _validate_governmental_health_graduates_data(
        datasets
    )

    return _calculate_governmental_graduates_specialty_kpis_from_validated(data)


def _calculate_governmental_graduates_specialty_kpis_from_validated(
    data: pd.DataFrame
) -> pd.DataFrame:
    """Calculate using inputs validated by the caller."""

    records = []

    grouping_columns = [
        "year",
        "specialty_group"
    ]

    # Calculate specialty-level indicators

    for group_key, group in data.groupby(
        grouping_columns,
        sort=True
    ):

        year, specialty = group_key

        source_records = tuple(
            group[
                ["source_file", "source_sha256"]
            ]
            .drop_duplicates()
            .sort_values(
                ["source_file", "source_sha256"]
            )
            .itertuples(index=False, name=None)
        )

        records.append({
            "year": int(year),

            "specialty_group": specialty,

            "graduate_count": int(
                group["graduate_count"].sum()
            ),

            "institution_count": int(
                group["institution_analytical_name"].nunique()
            ),

            "source_institution_count": int(
                group["institution_name"].nunique()
            ),

            "source_record_count": len(group),

            "institution_sector": "Governmental",

            "classification_level": "specialty_group",

            "unit": "count",

            "scope": "Governmental health colleges",

            "source_records": source_records
        })

    result = pd.DataFrame(records)

    # Calculate annual denominator

    result["total_graduates"] = (
        result.groupby("year")["graduate_count"]
        .transform("sum")
    )

    # Calculate specialty contribution percentages

    result["specialty_share_pct"] = (
        calculate_percentage(
            result["graduate_count"],
            result["total_graduates"]
        )
    )

    result["share_unit"] = "percent"

    # Rank specialties independently for each year

    result["specialty_rank"] = (
        result.groupby("year")["graduate_count"]
        .rank(
            method="min",
            ascending=False
        )
        .astype("Int64")
    )

    # Do not rank specialties when annual totals are zero

    result.loc[
        result["total_graduates"].eq(0),
        "specialty_rank"
    ] = pd.NA

    # Validate specialty totals against source data

    expected_totals = (
        data.groupby("year")["graduate_count"]
        .sum()
        .to_dict()
    )

    actual_totals = (
        result.groupby("year")["graduate_count"]
        .sum()
        .to_dict()
    )

    if actual_totals != expected_totals:
        raise ValueError(
            "Governmental graduates: "
            "Specialty and annual totals do not match."
        )

    # Validate contribution percentages

    for year, group in result.groupby("year"):

        annual_total = group["graduate_count"].sum()

        shares = group["specialty_share_pct"]

        if annual_total > 0:

            if not shares.between(0, 100).all():
                raise ValueError(
                    "Governmental graduates: "
                    f"Invalid specialty shares for {year}."
                )

            if not np.isclose(shares.sum(), 100.0):
                raise ValueError(
                    "Governmental graduates: "
                    f"Specialty shares do not reconcile "
                    f"for {year}."
                )

        elif not shares.isna().all():

            raise ValueError(
                "Governmental graduates: "
                f"Undefined specialty shares expected "
                f"for {year}."
            )

    return result[
        [
            "year",
            "specialty_group",
            "graduate_count",
            "total_graduates",
            "specialty_share_pct",
            "specialty_rank",
            "institution_count",
            "source_institution_count",
            "source_record_count",
            "institution_sector",
            "classification_level",
            "unit",
            "share_unit",
            "scope",
            "source_records"
        ]
    ].sort_values(
        [
            "year",
            "specialty_rank",
            "specialty_group"
        ]
    ).reset_index(drop=True)


def _calculate_governmental_graduate_demographic_kpis(
    datasets: dict[str, pd.DataFrame],
    dimensions: tuple[str, ...],
    aggregation_level: str = "annual"
) -> pd.DataFrame:
    """Calculate reusable governmental graduate demographic KPIs."""

    valid_dimensions = {
        ("gender_name",),
        ("nationality_name",),
        ("gender_name", "nationality_name")
    }

    if dimensions not in valid_dimensions:
        raise ValueError("Invalid demographic dimensions.")

    if aggregation_level not in {"annual", "specialty"}:
        raise ValueError("Invalid aggregation level.")

    data = _validate_governmental_health_graduates_data(
        datasets
    )

    return _calculate_governmental_graduate_demographic_kpis_from_validated(data, dimensions, aggregation_level)


def _calculate_governmental_graduate_demographic_kpis_from_validated(
    data: pd.DataFrame, dimensions: tuple[str, ...], aggregation_level: str
) -> pd.DataFrame:
    """Calculate using inputs validated by the caller."""

    parent_keys = ["year"]

    if aggregation_level == "specialty":
        parent_keys.append("specialty_group")

    keys = parent_keys + list(dimensions)

    records = []

    for _, parent in data.groupby(parent_keys, sort=True):

        total = int(parent["graduate_count"].sum())
        parent_sources = _graduate_source_records(parent)

        for _, group in parent.groupby(
            list(dimensions), sort=True
        ):

            first = group.iloc[0]

            records.append({
                **{key: first[key] for key in keys},
                "graduate_count": int(group["graduate_count"].sum()),
                "group_total_graduates": total,
                "source_record_count": len(group),
                "source_records": _graduate_source_records(group),
                "group_source_records": parent_sources
            })

    result = pd.DataFrame(records)

    result["demographic_share_pct"] = calculate_percentage(
        result["graduate_count"],
        result["group_total_graduates"]
    )

    result["aggregation_level"] = aggregation_level
    result["institution_sector"] = "Governmental"
    result["classification_level"] = "specialty_group"
    result["unit"] = "count"
    result["share_unit"] = "percent"
    result["scope"] = "Governmental health colleges"

    for group_key, group in result.groupby(parent_keys):

        total = group["group_total_graduates"].iloc[0]
        shares = group["demographic_share_pct"]

        if group["graduate_count"].sum() != total:
            raise ValueError(
                f"Demographic totals do not reconcile: {group_key}."
            )

        if total > 0:
            if (
                not shares.between(0, 100).all()
                or not np.isclose(shares.sum(), 100)
            ):
                raise ValueError(
                    f"Invalid demographic shares: {group_key}."
                )

        elif not shares.isna().all():
            raise ValueError(
                f"Undefined shares expected: {group_key}."
            )

    return result.sort_values(keys).reset_index(drop=True)


def calculate_governmental_graduates_gender_kpis(
    datasets: dict[str, pd.DataFrame],
    aggregation_level: str = "annual"
) -> pd.DataFrame:
    """Calculate governmental graduate KPIs by gender."""

    return _calculate_governmental_graduate_demographic_kpis(
        datasets,
        dimensions=("gender_name",),
        aggregation_level=aggregation_level
    )


def calculate_governmental_graduates_nationality_kpis(
    datasets: dict[str, pd.DataFrame],
    aggregation_level: str = "annual"
) -> pd.DataFrame:
    """Calculate governmental graduate KPIs by nationality."""

    return _calculate_governmental_graduate_demographic_kpis(
        datasets,
        dimensions=("nationality_name",),
        aggregation_level=aggregation_level
    )


def calculate_governmental_graduates_joint_demographic_kpis(
    datasets: dict[str, pd.DataFrame],
    aggregation_level: str = "annual"
) -> pd.DataFrame:
    """Calculate governmental graduate KPIs by gender and nationality."""

    return _calculate_governmental_graduate_demographic_kpis(
        datasets,
        dimensions=("gender_name", "nationality_name"),
        aggregation_level=aggregation_level
    )
