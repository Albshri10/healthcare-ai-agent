"""Private healthcare workforce KPIs."""

import numpy as np
import pandas as pd

from src.analytics.metrics import calculate_percentage
from .validation import _validate_secondary_table


PRIVATE_WORKFORCE_CATEGORIES = {
    "Allied health Personnel",
    "Nurses",
    "Physicians",
    "Pharmacists",
    "Dentists",
    "Midwives"
}


PRIVATE_WORKFORCE_FACILITY_TYPES = {
    "Hospitals",
    "Medical Complexes",
    "Others"
}


def _validate_private_workforce_data(
    datasets: dict[str, pd.DataFrame]
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Validate and reconcile private workforce datasets."""

    dimensions = [
        "category_name",
        "gender_name",
        "nationality_name"
    ]

    expected = {
        (category, gender, nationality)
        for category in PRIVATE_WORKFORCE_CATEGORIES
        for gender in ["Female", "Male"]
        for nationality in ["Saudi", "Non-Saudi"]
    }

    validated = {}

    for perspective, dimension in [
        ("region", "region_name"),
        ("facility", "facility_type_name")
    ]:

        name = f"private_workforce_by_{perspective}"

        extras = (
            ("reference_file", "reference_sha256")
            if perspective == "facility"
            else ()
        )

        data = _validate_secondary_table(
            df=datasets[name],
            name=name,
            keys=["year", dimension] + dimensions,
            value_column="workforce_count",
            expected_units={"count"},
            integer_values=True,
            extra_columns=extras
        )

        labels = data[dimension].str.strip().str.casefold()

        if labels.isin({
            "total", "grand total", "subtotal",
            "sub total", "all regions", "all facilities"
        }).any():
            raise ValueError(f"{name}: Aggregate labels detected.")

        for group_key, group in data.groupby(["year", dimension]):

            actual = set(
                group[dimensions].itertuples(
                    index=False, name=None
                )
            )

            if actual != expected:
                raise ValueError(
                    f"{name}: Invalid or incomplete coverage "
                    f"for {group_key}."
                )

        source_counts = (
            data[["year", "source_file", "source_sha256"]]
            .drop_duplicates()
            .groupby("year")
            .size()
        )

        if not source_counts.eq(1).all():
            raise ValueError(
                f"{name}: Multiple source identities per year."
            )

        validated[perspective] = data

    region = validated["region"]
    facility = validated["facility"]

    # Validate facility type coverage

    for year, group in facility.groupby("year"):

        if set(group["facility_type_name"]) != PRIVATE_WORKFORCE_FACILITY_TYPES:
            raise ValueError(
                f"Invalid facility type coverage for {year}."
            )

    # Validate reference lineage

    if facility["reference_file"].str.strip().eq("").any():
        raise ValueError("Empty workforce reference file names.")

    if not facility["reference_sha256"].str.fullmatch(
        r"[0-9a-fA-F]{64}"
    ).all():
        raise ValueError("Invalid workforce reference SHA256 hashes.")

    source_lineage = set(
        region[["year", "source_file", "source_sha256"]]
        .itertuples(index=False, name=None)
    )

    reference_lineage = set(
        facility[["year", "reference_file", "reference_sha256"]]
        .itertuples(index=False, name=None)
    )

    if source_lineage != reference_lineage:
        raise ValueError("Private workforce reference lineage mismatch.")

    # Reconcile both perspectives without double counting

    keys = ["year"] + dimensions + ["unit"]

    region_totals = region.groupby(keys)["workforce_count"].sum()
    facility_totals = facility.groupby(keys)["workforce_count"].sum()

    if not region_totals.index.equals(facility_totals.index):
        raise ValueError("Private workforce demographic coverage mismatch.")

    if not np.array_equal(
        region_totals.to_numpy(),
        facility_totals.to_numpy()
    ):
        raise ValueError("Private workforce demographic totals mismatch.")

    return region, facility


def validate_private_workforce_data(
    datasets: dict[str, pd.DataFrame]
) -> None:
    """Validate private workforce datasets."""

    _validate_private_workforce_data(datasets)


def calculate_private_workforce_annual_kpis(
    datasets: dict[str, pd.DataFrame]
) -> pd.DataFrame:
    """Calculate annual private healthcare workforce KPIs."""

    region, facility = _validate_private_workforce_data(datasets)

    return _calculate_private_workforce_annual_kpis_from_validated(region, facility)


def _calculate_private_workforce_annual_kpis_from_validated(
    region: pd.DataFrame, facility: pd.DataFrame
) -> pd.DataFrame:
    """Calculate using inputs validated by the caller."""

    facility_groups = facility.groupby("year")
    records = []

    for year, group in region.groupby("year", sort=True):

        facilities = facility_groups.get_group(year)

        region_source = group.iloc[0]
        facility_source = facilities.iloc[0]

        records.append({
            "year": int(year),
            "total_workforce": int(group["workforce_count"].sum()),
            "region_count": group["region_name"].nunique(),
            "facility_type_count": facilities["facility_type_name"].nunique(),
            "category_count": group["category_name"].nunique(),
            "region_source_record_count": len(group),
            "facility_source_record_count": len(facilities),
            "unit": "count",
            "scope": "Private healthcare workforce",
            "region_source_file": region_source["source_file"],
            "region_source_sha256": region_source["source_sha256"],
            "facility_source_file": facility_source["source_file"],
            "facility_source_sha256": facility_source["source_sha256"],
            "facility_reference_file": facility_source["reference_file"],
            "facility_reference_sha256": facility_source["reference_sha256"]
        })

    return pd.DataFrame(records).reset_index(drop=True)


_CALCULATE_PRIVATE_WORKFORCE_DISTRIBUTION_KPIS_DIMENSIONS = {
    "region": "region_name",
    "facility": "facility_type_name",
    "category": "category_name"
}



def _calculate_private_workforce_distribution_kpis(
    datasets: dict[str, pd.DataFrame],
    perspective: str
) -> pd.DataFrame:
    """Calculate workforce distribution by region, facility type or category."""

    dimensions = _CALCULATE_PRIVATE_WORKFORCE_DISTRIBUTION_KPIS_DIMENSIONS

    if perspective not in dimensions:
        raise ValueError("Invalid workforce perspective.")

    region, facility = _validate_private_workforce_data(datasets)

    return _calculate_private_workforce_distribution_kpis_from_validated(region, facility, perspective)


def _calculate_private_workforce_distribution_kpis_from_validated(
    region: pd.DataFrame, facility: pd.DataFrame, perspective: str
) -> pd.DataFrame:
    """Calculate using inputs validated by the caller."""

    dimensions = _CALCULATE_PRIVATE_WORKFORCE_DISTRIBUTION_KPIS_DIMENSIONS

    data = facility if perspective == "facility" else region
    dimension = dimensions[perspective]

    aggregations = {
        "workforce_count": ("workforce_count", "sum"),
        "source_record_count": ("workforce_count", "size"),
        "source_file": ("source_file", "first"),
        "source_sha256": ("source_sha256", "first")
    }

    if perspective == "facility":
        aggregations.update({
            "reference_file": ("reference_file", "first"),
            "reference_sha256": ("reference_sha256", "first")
        })

    result = (
        data.groupby(["year", dimension], as_index=False)
        .agg(**aggregations)
    )

    result["total_workforce"] = (
        result.groupby("year")["workforce_count"].transform("sum")
    )

    share_column = f"{perspective}_share_pct"
    rank_column = f"{perspective}_rank"

    result[share_column] = calculate_percentage(
        result["workforce_count"],
        result["total_workforce"]
    )

    result[rank_column] = (
        result.groupby("year")["workforce_count"]
        .rank(method="min", ascending=False)
        .astype("Int64")
    )

    result.loc[
        result["total_workforce"].eq(0), rank_column
    ] = pd.NA

    result["unit"] = "count"
    result["share_unit"] = "percent"
    result["scope"] = "Private healthcare workforce"

    return result.sort_values(
        ["year", rank_column, dimension]
    ).reset_index(drop=True)


def calculate_private_workforce_region_kpis(
    datasets: dict[str, pd.DataFrame]
) -> pd.DataFrame:
    """Calculate regional private workforce KPIs."""

    return _calculate_private_workforce_distribution_kpis(
        datasets, perspective="region"
    )


def calculate_private_workforce_facility_kpis(
    datasets: dict[str, pd.DataFrame]
) -> pd.DataFrame:
    """Calculate private workforce KPIs by facility type."""

    return _calculate_private_workforce_distribution_kpis(
        datasets, perspective="facility"
    )


def calculate_private_workforce_category_kpis(
    datasets: dict[str, pd.DataFrame]
) -> pd.DataFrame:
    """Calculate private workforce KPIs by occupational category."""

    return _calculate_private_workforce_distribution_kpis(
        datasets, perspective="category"
    )


_CALCULATE_PRIVATE_WORKFORCE_DEMOGRAPHIC_KPIS_DIMENSION_MAP = {
    "gender": ["gender_name"],
    "nationality": ["nationality_name"],
    "joint": ["gender_name", "nationality_name"]
}



_CALCULATE_PRIVATE_WORKFORCE_DEMOGRAPHIC_KPIS_LEVEL_MAP = {
    "annual": [],
    "region": ["region_name"],
    "facility": ["facility_type_name"],
    "category": ["category_name"]
}



def calculate_private_workforce_demographic_kpis(
    datasets: dict[str, pd.DataFrame],
    dimension: str,
    aggregation_level: str = "annual"
) -> pd.DataFrame:
    """Calculate private workforce demographic KPIs."""

    dimension_map = _CALCULATE_PRIVATE_WORKFORCE_DEMOGRAPHIC_KPIS_DIMENSION_MAP

    level_map = _CALCULATE_PRIVATE_WORKFORCE_DEMOGRAPHIC_KPIS_LEVEL_MAP

    if dimension not in dimension_map:
        raise ValueError("Invalid demographic dimension.")

    if aggregation_level not in level_map:
        raise ValueError("Invalid aggregation level.")

    region, facility = _validate_private_workforce_data(datasets)

    return _calculate_private_workforce_demographic_kpis_from_validated(region, facility, dimension, aggregation_level)


def _calculate_private_workforce_demographic_kpis_from_validated(
    region: pd.DataFrame, facility: pd.DataFrame, dimension: str, aggregation_level: str
) -> pd.DataFrame:
    """Calculate using inputs validated by the caller."""

    level_map = _CALCULATE_PRIVATE_WORKFORCE_DEMOGRAPHIC_KPIS_LEVEL_MAP

    dimension_map = _CALCULATE_PRIVATE_WORKFORCE_DEMOGRAPHIC_KPIS_DIMENSION_MAP

    data = facility if aggregation_level == "facility" else region

    parent_keys = ["year"] + level_map[aggregation_level]
    keys = parent_keys + dimension_map[dimension]

    aggregations = {
        "workforce_count": ("workforce_count", "sum"),
        "source_record_count": ("workforce_count", "size"),
        "source_file": ("source_file", "first"),
        "source_sha256": ("source_sha256", "first")
    }

    if aggregation_level == "facility":
        aggregations.update({
            "reference_file": ("reference_file", "first"),
            "reference_sha256": ("reference_sha256", "first")
        })

    result = (
        data.groupby(keys, as_index=False)
        .agg(**aggregations)
    )

    result["group_total_workforce"] = (
        result.groupby(parent_keys)["workforce_count"]
        .transform("sum")
    )

    result["demographic_share_pct"] = calculate_percentage(
        result["workforce_count"],
        result["group_total_workforce"]
    )

    result["aggregation_level"] = aggregation_level
    result["demographic_dimension"] = dimension
    result["unit"] = "count"
    result["share_unit"] = "percent"
    result["scope"] = "Private healthcare workforce"

    return result.sort_values(keys).reset_index(drop=True)
