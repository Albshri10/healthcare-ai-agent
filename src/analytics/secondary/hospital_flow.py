"""MoH hospital admission and discharge KPIs."""

import numpy as np
import pandas as pd

from src.analytics.metrics import calculate_percentage
from .validation import _validate_secondary_table


def _validate_moh_flow_data(
    datasets: dict[str, pd.DataFrame],
    flow: str
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Validate and reconcile MoH hospital flow datasets."""

    if flow not in {"admissions", "discharges"}:
        raise ValueError(f"Unsupported hospital flow: {flow}")

    gender_name = f"moh_{flow}_by_gender"
    nationality_name = f"moh_{flow}_by_nationality"

    value_column = f"{flow}_count"

    gender = _validate_secondary_table(
        df=datasets[gender_name],
        name=gender_name,
        keys=[
            "year",
            "health_cluster_name",
            "gender_name"
        ],
        value_column=value_column,
        expected_units={"count"},
        extra_columns=("scope", "source_row")
    )

    nationality = _validate_secondary_table(
        df=datasets[nationality_name],
        name=nationality_name,
        keys=[
            "year",
            "health_cluster_name",
            "nationality_name"
        ],
        value_column=value_column,
        expected_units={"count"},
        extra_columns=("scope", "source_row")
    )

    expected_scope = "MoH health clusters"

    for name, data in [
        (gender_name, gender),
        (nationality_name, nationality)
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

        invalid_clusters = (
            data["health_cluster_name"]
            .astype(str)
            .str.strip()
            .str.casefold()
            .isin({"total", "moh indicator"})
        )

        if invalid_clusters.any():
            raise ValueError(
                f"{name}: Aggregate rows are not allowed."
            )

    grouping_columns = [
        "year",
        "health_cluster_name",
        "scope",
        "unit"
    ]

    expected_genders = {
        "Male",
        "Female",
        "Undefined"
    }

    expected_nationalities = {
        "Saudi",
        "Non-Saudi"
    }

    for name, data, dimension, expected in [
        (
            gender_name,
            gender,
            "gender_name",
            expected_genders
        ),
        (
            nationality_name,
            nationality,
            "nationality_name",
            expected_nationalities
        )
    ]:

        for group_key, group in data.groupby(grouping_columns):

            actual = set(group[dimension])

            if actual != expected:
                raise ValueError(
                    f"{name}: Invalid {dimension} coverage "
                    f"for {group_key}. "
                    f"Missing: {sorted(expected - actual)}. "
                    f"Unexpected: {sorted(actual - expected, key=str)}."
                )

    gender_totals = (
        gender.groupby(grouping_columns)[value_column]
        .sum()
        .sort_index()
    )

    nationality_totals = (
        nationality.groupby(grouping_columns)[value_column]
        .sum()
        .sort_index()
    )

    if not gender_totals.index.equals(nationality_totals.index):

        missing_in_nationality = (
            gender_totals.index
            .difference(nationality_totals.index)
            .tolist()
        )

        missing_in_gender = (
            nationality_totals.index
            .difference(gender_totals.index)
            .tolist()
        )

        raise ValueError(
            f"MoH {flow}: Inconsistent cluster or year coverage. "
            f"Missing in nationality: {missing_in_nationality}. "
            f"Missing in gender: {missing_in_gender}."
        )

    mismatches = gender_totals.ne(nationality_totals)

    if mismatches.any():
        raise ValueError(
            f"MoH {flow}: Gender and nationality totals "
            f"do not match for "
            f"{gender_totals.index[mismatches].tolist()}."
        )

    return gender, nationality


def validate_moh_admissions_data(
    datasets: dict[str, pd.DataFrame]
) -> None:
    """Validate MoH hospital admission datasets."""

    _validate_moh_flow_data(
        datasets=datasets,
        flow="admissions"
    )


def _calculate_moh_flow_annual_kpis(
    datasets: dict[str, pd.DataFrame],
    flow: str
) -> pd.DataFrame:
    """Calculate annual KPIs for MoH hospital flows."""

    gender, nationality = _validate_moh_flow_data(
        datasets=datasets,
        flow=flow
    )

    return _calculate_moh_flow_annual_kpis_from_validated(gender, nationality, flow)


def _calculate_moh_flow_annual_kpis_from_validated(
    gender: pd.DataFrame, nationality: pd.DataFrame, flow: str
) -> pd.DataFrame:
    """Calculate using inputs validated by the caller."""

    value_column = f"{flow}_count"

    lineage_columns = [
        "source_file",
        "source_sha256",
        "source_row"
    ]

    def collect_source_records(
        data: pd.DataFrame
    ) -> tuple:
        """Collect unique source lineage records."""

        source_records = (
            data[lineage_columns]
            .drop_duplicates()
            .sort_values(lineage_columns)
            .itertuples(index=False, name=None)
        )

        return tuple(source_records)

    records = []

    nationality_groups = nationality.groupby("year")

    for year, gender_group in gender.groupby(
        "year",
        sort=True
    ):

        nationality_group = nationality_groups.get_group(
            year
        )

        total = int(
            gender_group[value_column].sum()
        )

        records.append({
            "year": int(year),
            f"total_{flow}": total,
            "health_cluster_count": int(
                gender_group["health_cluster_name"].nunique()
            ),
            "unit": "count",
            "scope": "MoH health clusters",
            "gender_source_records": collect_source_records(
                gender_group
            ),
            "nationality_source_records": collect_source_records(
                nationality_group
            )
        })

    return pd.DataFrame(records)


def calculate_moh_admissions_annual_kpis(
    datasets: dict[str, pd.DataFrame]
) -> pd.DataFrame:
    """Calculate annual MoH hospital admission KPIs."""

    return _calculate_moh_flow_annual_kpis(
        datasets=datasets,
        flow="admissions"
    )


def _calculate_moh_flow_cluster_kpis(
    datasets: dict[str, pd.DataFrame],
    flow: str
) -> pd.DataFrame:
    """Calculate hospital flow KPIs by MoH health cluster."""

    gender, nationality = _validate_moh_flow_data(
        datasets=datasets,
        flow=flow
    )

    return _calculate_moh_flow_cluster_kpis_from_validated(gender, nationality, flow)


def _calculate_moh_flow_cluster_kpis_from_validated(
    gender: pd.DataFrame, nationality: pd.DataFrame, flow: str
) -> pd.DataFrame:
    """Calculate using inputs validated by the caller."""

    value_column = f"{flow}_count"
    total_column = f"total_{flow}"

    grouping_columns = [
        "year",
        "health_cluster_name"
    ]

    lineage_columns = [
        "source_file",
        "source_sha256",
        "source_row"
    ]

    def collect_source_records(
        data: pd.DataFrame
    ) -> tuple:
        """Collect unique source lineage records."""

        return tuple(
            data[lineage_columns]
            .drop_duplicates()
            .sort_values(lineage_columns)
            .itertuples(index=False, name=None)
        )

    nationality_groups = nationality.groupby(
        grouping_columns
    )

    records = []

    for (year, cluster), gender_group in gender.groupby(
        grouping_columns,
        sort=True
    ):

        nationality_group = nationality_groups.get_group(
            (year, cluster)
        )

        records.append({
            "year": int(year),
            "health_cluster_name": cluster,
            value_column: int(
                gender_group[value_column].sum()
            ),
            "unit": "count",
            "scope": "MoH health clusters",
            "gender_source_records": collect_source_records(
                gender_group
            ),
            "nationality_source_records": collect_source_records(
                nationality_group
            )
        })

    result = pd.DataFrame(records)

    # Calculate annual totals

    result[total_column] = (
        result.groupby("year")[value_column]
        .transform("sum")
    )

    # Calculate cluster contribution percentages

    result["cluster_share_pct"] = calculate_percentage(
        result[value_column],
        result[total_column]
    )

    result["cluster_share_unit"] = "percent"

    # Validate calculated percentages

    valid_shares = result["cluster_share_pct"].dropna()

    if not valid_shares.between(0, 100).all():
        raise ValueError(
            f"MoH {flow}: Invalid cluster share percentages."
        )

    # Reconcile annual percentage totals

    for year, group in result.groupby("year"):

        annual_total = group[total_column].iloc[0]

        if annual_total > 0:

            if not np.isclose(
                group["cluster_share_pct"].sum(),
                100.0
            ):
                raise ValueError(
                    f"MoH {flow}: Cluster shares "
                    f"do not sum to 100% for {year}."
                )

        elif not group["cluster_share_pct"].isna().all():

            raise ValueError(
                f"MoH {flow}: Cluster shares must be "
                f"undefined for zero totals in {year}."
            )

    return result[
        [
            "year",
            "health_cluster_name",
            value_column,
            total_column,
            "cluster_share_pct",
            "unit",
            "cluster_share_unit",
            "scope",
            "gender_source_records",
            "nationality_source_records"
        ]
    ].reset_index(drop=True)


def calculate_moh_admissions_cluster_kpis(
    datasets: dict[str, pd.DataFrame]
) -> pd.DataFrame:
    """Calculate MoH hospital admission KPIs by health cluster."""

    return _calculate_moh_flow_cluster_kpis(
        datasets=datasets,
        flow="admissions"
    )


def _calculate_moh_flow_demographic_kpis(
    datasets: dict[str, pd.DataFrame],
    flow: str,
    dimension: str,
    aggregation_level: str = "cluster"
) -> pd.DataFrame:
    """Calculate demographic KPIs for MoH hospital flows."""

    if dimension not in {"gender", "nationality"}:
        raise ValueError(
            f"Unsupported demographic dimension: {dimension}"
        )

    if aggregation_level not in {"annual", "cluster"}:
        raise ValueError(
            f"Unsupported aggregation level: {aggregation_level}"
        )

    gender, nationality = _validate_moh_flow_data(
        datasets=datasets,
        flow=flow
    )

    return _calculate_moh_flow_demographic_kpis_from_validated(gender, nationality, flow, dimension, aggregation_level)


def _calculate_moh_flow_demographic_kpis_from_validated(
    gender: pd.DataFrame, nationality: pd.DataFrame, flow: str, dimension: str, aggregation_level: str
) -> pd.DataFrame:
    """Calculate using inputs validated by the caller."""

    data = gender if dimension == "gender" else nationality

    dimension_column = f"{dimension}_name"
    value_column = f"{flow}_count"
    total_column = f"group_total_{flow}"
    share_column = f"{dimension}_share_pct"

    grouping_columns = ["year"]

    if aggregation_level == "cluster":
        grouping_columns.append("health_cluster_name")

    lineage_columns = [
        "source_file",
        "source_sha256",
        "source_row"
    ]

    def collect_source_records(
        group: pd.DataFrame
    ) -> tuple:
        """Collect unique source lineage records."""

        return tuple(
            group[lineage_columns]
            .drop_duplicates()
            .sort_values(lineage_columns)
            .itertuples(index=False, name=None)
        )

    records = []

    for _, group in data.groupby(
        grouping_columns,
        sort=True
    ):

        group_keys = {
            column: group[column].iloc[0]
            for column in grouping_columns
        }

        group_keys["year"] = int(group_keys["year"])

        group_total = int(group[value_column].sum())

        group_source_records = collect_source_records(
            group
        )

        for category, detail in group.groupby(
            dimension_column,
            sort=True
        ):

            records.append({
                **group_keys,
                "aggregation_level": aggregation_level,
                dimension_column: category,
                value_column: int(
                    detail[value_column].sum()
                ),
                total_column: group_total,
                "unit": "count",
                "scope": "MoH health clusters",
                "source_records": collect_source_records(
                    detail
                ),
                "group_source_records": group_source_records
            })

    result = pd.DataFrame(records)

    # Calculate demographic percentages

    result[share_column] = calculate_percentage(
        result[value_column],
        result[total_column]
    )

    result["share_unit"] = "percent"

    # Validate calculated percentages

    valid_shares = result[share_column].dropna()

    if not valid_shares.between(0, 100).all():
        raise ValueError(
            f"MoH {flow}: Invalid {dimension} percentages."
        )

    # Reconcile totals and percentages

    for group_key, group in result.groupby(
        grouping_columns
    ):

        group_total = group[total_column].iloc[0]

        if group[value_column].sum() != group_total:
            raise ValueError(
                f"MoH {flow}: Demographic totals "
                f"do not reconcile for {group_key}."
            )

        if group_total > 0:

            if not np.isclose(
                group[share_column].sum(),
                100.0
            ):
                raise ValueError(
                    f"MoH {flow}: {dimension} shares "
                    f"do not sum to 100% for {group_key}."
                )

        elif not group[share_column].isna().all():

            raise ValueError(
                f"MoH {flow}: {dimension} shares must "
                f"be undefined for zero totals in {group_key}."
            )

    return result[
        [
            *grouping_columns,
            "aggregation_level",
            dimension_column,
            value_column,
            total_column,
            share_column,
            "unit",
            "share_unit",
            "scope",
            "source_records",
            "group_source_records"
        ]
    ].reset_index(drop=True)


def calculate_moh_admissions_gender_kpis(
    datasets: dict[str, pd.DataFrame],
    aggregation_level: str = "cluster"
) -> pd.DataFrame:
    """Calculate MoH hospital admission KPIs by gender."""

    return _calculate_moh_flow_demographic_kpis(
        datasets=datasets,
        flow="admissions",
        dimension="gender",
        aggregation_level=aggregation_level
    )


def calculate_moh_admissions_nationality_kpis(
    datasets: dict[str, pd.DataFrame],
    aggregation_level: str = "cluster"
) -> pd.DataFrame:
    """Calculate MoH hospital admission KPIs by nationality."""

    return _calculate_moh_flow_demographic_kpis(
        datasets=datasets,
        flow="admissions",
        dimension="nationality",
        aggregation_level=aggregation_level
    )


def validate_moh_discharges_data(
    datasets: dict[str, pd.DataFrame]
) -> None:
    """Validate MoH hospital discharge datasets."""

    _validate_moh_flow_data(
        datasets=datasets,
        flow="discharges"
    )


def calculate_moh_discharges_annual_kpis(
    datasets: dict[str, pd.DataFrame]
) -> pd.DataFrame:
    """Calculate annual MoH hospital discharge KPIs."""

    return _calculate_moh_flow_annual_kpis(
        datasets=datasets,
        flow="discharges"
    )


def calculate_moh_discharges_cluster_kpis(
    datasets: dict[str, pd.DataFrame]
) -> pd.DataFrame:
    """Calculate MoH hospital discharge KPIs by health cluster."""

    return _calculate_moh_flow_cluster_kpis(
        datasets=datasets,
        flow="discharges"
    )


def calculate_moh_discharges_gender_kpis(
    datasets: dict[str, pd.DataFrame],
    aggregation_level: str = "cluster"
) -> pd.DataFrame:
    """Calculate MoH hospital discharge KPIs by gender."""

    return _calculate_moh_flow_demographic_kpis(
        datasets=datasets,
        flow="discharges",
        dimension="gender",
        aggregation_level=aggregation_level
    )


def calculate_moh_discharges_nationality_kpis(
    datasets: dict[str, pd.DataFrame],
    aggregation_level: str = "cluster"
) -> pd.DataFrame:
    """Calculate MoH hospital discharge KPIs by nationality."""

    return _calculate_moh_flow_demographic_kpis(
        datasets=datasets,
        flow="discharges",
        dimension="nationality",
        aggregation_level=aggregation_level
    )
