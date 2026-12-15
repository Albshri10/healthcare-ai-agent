"""MoH hospital service indicator KPIs."""

import numpy as np
import pandas as pd

from src.analytics.metrics import calculate_percentage
from .validation import _validate_secondary_table


MOH_SERVICE_INDICATOR_METADATA = {
    "alos_days": (
        "ALOS (days)",
        "days"
    ),
    "bor_icu": (
        "BOR for ICUs (ICU)",
        "percent"
    ),
    "bor_nicu": (
        "BOR for ICUs (NICU)",
        "percent"
    ),
    "bor_overall": (
        "BOR %",
        "percent"
    ),
    "bor_picu": (
        "BOR for ICUs (PICU)",
        "percent"
    ),
    "btr_monthly": (
        "BTR / month",
        "turnovers_per_bed_per_month"
    )
}


def _validate_moh_service_indicator_data(
    datasets: dict[str, pd.DataFrame]
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Validate MoH cluster and published service indicators."""

    cluster_name = "moh_service_indicators_by_cluster"

    reference_name = "moh_service_indicators_reference"

    expected_units = {
        unit
        for _, unit in MOH_SERVICE_INDICATOR_METADATA.values()
    }

    expected_codes = set(
        MOH_SERVICE_INDICATOR_METADATA
    )

    # Validate dataset structures

    cluster = _validate_secondary_table(
        df=datasets[cluster_name],
        name=cluster_name,
        keys=[
            "year",
            "health_cluster_name",
            "indicator_code"
        ],
        value_column="indicator_value",
        expected_units=expected_units,
        integer_values=False,
        extra_columns=(
            "indicator_name",
            "scope",
            "source_row"
        )
    )

    reference = _validate_secondary_table(
        df=datasets[reference_name],
        name=reference_name,
        keys=[
            "year",
            "indicator_code"
        ],
        value_column="indicator_value",
        expected_units=expected_units,
        integer_values=False,
        extra_columns=(
            "indicator_name",
            "reference_name",
            "scope",
            "source_row"
        )
    )

    # Validate metadata, units and healthcare scopes

    for name, data, expected_scope in [
        (
            cluster_name,
            cluster,
            "MoH health clusters"
        ),
        (
            reference_name,
            reference,
            "MoH published indicator"
        )
    ]:

        if not data["scope"].eq(expected_scope).all():
            raise ValueError(
                f"{name}: Invalid healthcare scope."
            )

        if (
            not pd.api.types.is_integer_dtype(data["source_row"])
            or (data["source_row"] <= 0).any()
        ):
            raise ValueError(
                f"{name}: Invalid source row numbers."
            )

        unknown_codes = (
            set(data["indicator_code"]) - expected_codes
        )

        if unknown_codes:
            raise ValueError(
                f"{name}: Unknown indicator codes: "
                f"{sorted(unknown_codes, key=str)}."
            )

        for code, (indicator_name, unit) in (
            MOH_SERVICE_INDICATOR_METADATA.items()
        ):

            rows = data.loc[
                data["indicator_code"].eq(code)
            ]

            if not rows["indicator_name"].eq(
                indicator_name
            ).all():
                raise ValueError(
                    f"{name}: Invalid indicator name for {code}."
                )

            if not rows["unit"].eq(unit).all():
                raise ValueError(
                    f"{name}: Incorrect unit for {code}."
                )

        # Validate occupancy percentages

        percentages = data.loc[
            data["unit"].eq("percent"),
            "indicator_value"
        ]

        if not percentages.between(0, 100).all():
            raise ValueError(
                f"{name}: Occupancy percentages "
                "must be between 0 and 100."
            )

    # Reject aggregate rows in cluster data

    invalid_clusters = (
        cluster["health_cluster_name"]
        .astype(str)
        .str.strip()
        .str.casefold()
        .isin({"total", "moh indicator"})
    )

    if invalid_clusters.any():
        raise ValueError(
            f"{cluster_name}: Aggregate rows are not allowed."
        )

    # Validate published reference labels

    if not reference["reference_name"].eq(
        "MOH Indicator"
    ).all():
        raise ValueError(
            f"{reference_name}: Invalid reference name."
        )

    # Validate indicator coverage for each cluster and year

    for group_key, group in cluster.groupby(
        ["year", "health_cluster_name"]
    ):

        actual_codes = set(group["indicator_code"])

        if actual_codes != expected_codes:
            raise ValueError(
                f"{cluster_name}: Incomplete indicator coverage "
                f"for {group_key}. "
                f"Missing: {sorted(expected_codes - actual_codes)}."
            )

    # Validate published indicator coverage for each year

    for year, group in reference.groupby("year"):

        actual_codes = set(group["indicator_code"])

        if actual_codes != expected_codes:
            raise ValueError(
                f"{reference_name}: Incomplete indicator coverage "
                f"for {year}. "
                f"Missing: {sorted(expected_codes - actual_codes)}."
            )

    # Reconcile year coverage

    if set(cluster["year"]) != set(reference["year"]):
        raise ValueError(
            "MoH service indicators: Inconsistent year coverage."
        )

    # Reconcile source lineage for each year

    lineage_columns = [
        "year",
        "source_file",
        "source_sha256"
    ]

    cluster_sources = set(
        cluster[lineage_columns]
        .drop_duplicates()
        .itertuples(index=False, name=None)
    )

    reference_sources = set(
        reference[lineage_columns]
        .drop_duplicates()
        .itertuples(index=False, name=None)
    )

    if cluster_sources != reference_sources:
        raise ValueError(
            "MoH service indicators: "
            "Cluster and reference source lineage do not match."
        )

    return cluster, reference


def validate_moh_service_indicators_data(
    datasets: dict[str, pd.DataFrame]
) -> None:
    """Validate all MoH hospital service indicator datasets."""

    _validate_moh_service_indicator_data(datasets)


def calculate_moh_service_indicator_comparison_kpis(
    datasets: dict[str, pd.DataFrame]
) -> pd.DataFrame:
    """Compare cluster service indicators with published MoH references."""

    cluster, reference = _validate_moh_service_indicator_data(
        datasets
    )

    return _calculate_moh_service_indicator_comparison_kpis_from_validated(cluster, reference)


def _calculate_moh_service_indicator_comparison_kpis_from_validated(
    cluster: pd.DataFrame, reference: pd.DataFrame
) -> pd.DataFrame:
    """Calculate using inputs validated by the caller."""

    # Define matching keys

    matching_columns = [
        "year",
        "indicator_code",
        "indicator_name",
        "unit"
    ]

    # Preserve cluster metadata

    cluster = cluster.rename(columns={
        "indicator_value": "cluster_indicator_value",
        "scope": "cluster_scope",
        "source_file": "cluster_source_file",
        "source_sha256": "cluster_source_sha256",
        "source_row": "cluster_source_row"
    })

    # Preserve published reference metadata

    reference = reference.rename(columns={
        "indicator_value": "moh_reference_value",
        "scope": "reference_scope",
        "source_file": "reference_source_file",
        "source_sha256": "reference_source_sha256",
        "source_row": "reference_source_row"
    })

    # Match each cluster indicator to its published reference

    result = cluster.merge(
        reference,
        on=matching_columns,
        how="left",
        validate="many_to_one",
        indicator=True
    )

    if not result["_merge"].eq("both").all():
        raise ValueError(
            "MoH service indicators: "
            "Missing matching published reference."
        )

    result = result.drop(columns="_merge")

    if len(result) != len(cluster):
        raise ValueError(
            "MoH service indicators: "
            "Unexpected record count after merging."
        )

    # Calculate signed differences

    result["difference_from_reference"] = (
        result["cluster_indicator_value"]
        - result["moh_reference_value"]
    )

    # Preserve the correct difference units

    difference_units = {
        "percent": "percentage_points",
        "days": "days",
        "turnovers_per_bed_per_month": (
            "turnovers_per_bed_per_month"
        )
    }

    result["difference_unit"] = (
        result["unit"].map(difference_units)
    )

    # Classify reference comparison

    equal_values = np.isclose(
        result["cluster_indicator_value"],
        result["moh_reference_value"],
        rtol=0,
        atol=1e-9
    )

    result["comparison_status"] = np.select(
        [
            equal_values,
            result["difference_from_reference"].gt(0)
        ],
        [
            "equal_to_reference",
            "above_reference"
        ],
        default="below_reference"
    )

    # Validate output uniqueness

    if result.duplicated(
        subset=[
            "year",
            "health_cluster_name",
            "indicator_code"
        ]
    ).any():
        raise ValueError(
            "MoH service indicators: "
            "Duplicate comparison records."
        )

    return result[
        [
            "year",
            "health_cluster_name",
            "indicator_code",
            "indicator_name",
            "cluster_indicator_value",
            "moh_reference_value",
            "unit",
            "difference_from_reference",
            "difference_unit",
            "comparison_status",
            "reference_name",
            "cluster_scope",
            "reference_scope",
            "cluster_source_file",
            "cluster_source_sha256",
            "cluster_source_row",
            "reference_source_file",
            "reference_source_sha256",
            "reference_source_row"
        ]
    ].sort_values(
        ["year", "health_cluster_name", "indicator_code"]
    ).reset_index(drop=True)


def calculate_moh_service_indicator_reference_kpis(
    datasets: dict[str, pd.DataFrame]
) -> pd.DataFrame:
    """Return validated published MoH service indicator KPIs."""

    _, reference = _validate_moh_service_indicator_data(
        datasets
    )

    return _calculate_moh_service_indicator_reference_kpis_from_validated(reference)


def _calculate_moh_service_indicator_reference_kpis_from_validated(
    reference: pd.DataFrame
) -> pd.DataFrame:
    """Calculate using inputs validated by the caller."""

    result = reference.rename(columns={
        "indicator_value": "moh_reference_value",
        "scope": "reference_scope",
        "source_file": "reference_source_file",
        "source_sha256": "reference_source_sha256",
        "source_row": "reference_source_row"
    })

    return result[
        [
            "year",
            "indicator_code",
            "indicator_name",
            "moh_reference_value",
            "unit",
            "reference_name",
            "reference_scope",
            "reference_source_file",
            "reference_source_sha256",
            "reference_source_row"
        ]
    ].sort_values(
        ["year", "indicator_code"]
    ).reset_index(drop=True)


def calculate_moh_service_indicator_summary_kpis(
    datasets: dict[str, pd.DataFrame]
) -> pd.DataFrame:
    """Calculate descriptive statistics across MoH health clusters."""

    comparison = (
        calculate_moh_service_indicator_comparison_kpis(
            datasets
        )
    )

    return _calculate_moh_service_indicator_summary_kpis_from_validated(comparison)


def _calculate_moh_service_indicator_summary_kpis_from_validated(
    comparison: pd.DataFrame
) -> pd.DataFrame:
    """Calculate using inputs validated by the caller."""

    grouping_columns = [
        "year",
        "indicator_code",
        "indicator_name",
        "unit"
    ]

    lineage_columns = [
        "health_cluster_name",
        "cluster_source_file",
        "cluster_source_sha256",
        "cluster_source_row"
    ]

    records = []

    for group_key, group in comparison.groupby(
        grouping_columns,
        sort=True
    ):

        year, code, indicator_name, unit = group_key

        values = group["cluster_indicator_value"]

        first = group.iloc[0]

        cluster_count = int(
            group["health_cluster_name"].nunique()
        )

        minimum = float(values.min())
        maximum = float(values.max())

        q1 = float(
            values.quantile(0.25)
        )

        q3 = float(
            values.quantile(0.75)
        )

        # Preserve all clusters tied at minimum or maximum

        minimum_clusters = tuple(sorted(
            group.loc[
                values.eq(minimum),
                "health_cluster_name"
            ].unique()
        ))

        maximum_clusters = tuple(sorted(
            group.loc[
                values.eq(maximum),
                "health_cluster_name"
            ].unique()
        ))

        # Count comparison classifications

        above_count = int(
            group["comparison_status"]
            .eq("above_reference")
            .sum()
        )

        equal_count = int(
            group["comparison_status"]
            .eq("equal_to_reference")
            .sum()
        )

        below_count = int(
            group["comparison_status"]
            .eq("below_reference")
            .sum()
        )

        if (
            above_count + equal_count + below_count
            != cluster_count
        ):
            raise ValueError(
                "MoH service indicators: "
                f"Comparison counts do not reconcile "
                f"for {year}, {code}."
            )

        # Preserve cluster source lineage

        cluster_source_records = tuple(
            group[lineage_columns]
            .drop_duplicates()
            .sort_values(lineage_columns)
            .itertuples(index=False, name=None)
        )

        # Build indicator summary record

        records.append({
            "year": int(year),
            "indicator_code": code,
            "indicator_name": indicator_name,
            "unit": unit,

            "health_cluster_count": cluster_count,

            "minimum_value": minimum,
            "maximum_value": maximum,

            "unweighted_cluster_mean": float(
                values.mean()
            ),

            "median_value": float(
                values.median()
            ),

            "population_std": float(
                values.std(ddof=0)
            ),

            "value_range": maximum - minimum,

            "q1_value": q1,
            "q3_value": q3,
            "iqr_value": q3 - q1,

            "dispersion_unit": first["difference_unit"],

            "minimum_clusters": minimum_clusters,
            "maximum_clusters": maximum_clusters,

            "moh_reference_value": float(
                first["moh_reference_value"]
            ),

            "above_reference_count": above_count,
            "equal_reference_count": equal_count,
            "below_reference_count": below_count,

            "cluster_scope": first["cluster_scope"],
            "reference_scope": first["reference_scope"],
            "reference_name": first["reference_name"],

            "cluster_source_records": cluster_source_records,

            "reference_source_file": (
                first["reference_source_file"]
            ),

            "reference_source_sha256": (
                first["reference_source_sha256"]
            ),

            "reference_source_row": (
                first["reference_source_row"]
            ),

            "aggregation_method": (
                "unweighted_descriptive_statistics"
            )
        })

    return pd.DataFrame(records).sort_values(
        ["year", "indicator_code"]
    ).reset_index(drop=True)
