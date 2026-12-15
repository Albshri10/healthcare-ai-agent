"""Private health graduate KPIs."""

import numpy as np
import pandas as pd

from src.analytics.metrics import calculate_percentage
from .validation import _validate_secondary_table
from .lineage import _graduate_source_records


def _validate_private_health_graduates_data(
    datasets: dict[str, pd.DataFrame]
) -> pd.DataFrame:
    """Validate private graduate records and institution identity."""

    name = "private_health_graduates"

    block_keys = ["year", "institution_block_row"]
    row_keys = block_keys + ["source_row"]

    dimensions = ["gender_name", "nationality_name"]

    data = _validate_secondary_table(
        df=datasets[name],
        name=name,
        keys=row_keys + dimensions,
        value_column="graduate_count",
        expected_units={"count"},
        integer_values=True,
        extra_columns=(
            "institution_name",
            "institution_sector",
            "program",
            "college_heading"
        )
    )

    if not data["institution_sector"].eq("Private").all():
        raise ValueError(f"{name}: Invalid institution sector.")

    # Validate source row identifiers

    for column in ["institution_block_row", "source_row"]:

        if (
            not pd.api.types.is_integer_dtype(data[column])
            or not data[column].gt(0).all()
        ):
            raise ValueError(f"{name}: Invalid {column}.")

    if not data["source_row"].gt(data["institution_block_row"]).all():
        raise ValueError(f"{name}: Invalid source row position.")

    # Validate descriptive fields

    aggregate_labels = {
        "total", "grand total", "subtotal",
        "sub total", "all institutions", "all programs"
    }

    for column in ["institution_name", "program"]:

        labels = data[column].str.strip().str.casefold()

        if labels.eq("").any() or labels.isin(aggregate_labels).any():
            raise ValueError(f"{name}: Invalid {column} labels.")

    # Validate annual source identity

    source_counts = (
        data[["year", "source_file", "source_sha256"]]
        .drop_duplicates()
        .groupby("year")
        .size()
    )

    if not source_counts.eq(1).all():
        raise ValueError(f"{name}: Multiple source identities per year.")

    # Validate institution block consistency

    if not data.groupby(block_keys)["institution_name"].nunique().eq(1).all():
        raise ValueError(f"{name}: Inconsistent institution block names.")

    if not data.groupby(
        ["year", "source_row"]
    )["institution_block_row"].nunique().eq(1).all():
        raise ValueError(f"{name}: Source row assigned to multiple blocks.")

    # Validate source row metadata

    metadata = ["institution_name", "program", "college_heading"]

    if not data.groupby(row_keys)[metadata].nunique().eq(1).all().all():
        raise ValueError(f"{name}: Inconsistent source row metadata.")

    # Validate demographic categories and combinations

    expected = {
        (gender, nationality)
        for gender in ["Female", "Male"]
        for nationality in ["Saudi", "Non-Saudi"]
    }

    for group_key, group in data.groupby(row_keys):

        actual = set(
            group[dimensions].itertuples(index=False, name=None)
        )

        if actual != expected:
            raise ValueError(
                f"{name}: Invalid or incomplete demographic "
                f"coverage for {group_key}."
            )

    # Detect repeated institution names without merging blocks

    normalized_names = (
        data["institution_name"]
        .str.strip()
        .str.casefold()
        .str.replace(r"\s+", " ", regex=True)
    )

    block_counts = (
        data.groupby(
            [data["year"], normalized_names]
        )["institution_block_row"]
        .transform("nunique")
    )

    data["institution_ranking_eligible"] = block_counts.eq(1)

    data["institution_identity_status"] = np.where(
        data["institution_ranking_eligible"],
        "unique_source_name",
        "ambiguous_repeated_name"
    )

    return data


def validate_private_health_graduates_data(
    datasets: dict[str, pd.DataFrame]
) -> None:
    """Validate private health graduate datasets."""

    _validate_private_health_graduates_data(datasets)


def calculate_private_graduates_annual_kpis(
    datasets: dict[str, pd.DataFrame]
) -> pd.DataFrame:
    """Calculate annual reported private health graduate KPIs."""

    data = _validate_private_health_graduates_data(datasets)

    return _calculate_private_graduates_annual_kpis_from_validated(data)


def _calculate_private_graduates_annual_kpis_from_validated(
    data: pd.DataFrame
) -> pd.DataFrame:
    """Calculate using inputs validated by the caller."""

    records = []

    for year, group in data.groupby("year", sort=True):

        eligible = group.loc[group["institution_ranking_eligible"]]
        ambiguous = group.loc[~group["institution_ranking_eligible"]]

        records.append({
            "year": int(year),

            "total_reported_graduates": int(
                group["graduate_count"].sum()
            ),

            "eligible_graduates": int(
                eligible["graduate_count"].sum()
            ),

            "ambiguous_graduates": int(
                ambiguous["graduate_count"].sum()
            ),

            "institution_block_count": group["institution_block_row"].nunique(),
            "source_institution_count": group["institution_name"].nunique(),

            "eligible_block_count": eligible["institution_block_row"].nunique(),
            "ambiguous_block_count": ambiguous["institution_block_row"].nunique(),

            "program_label_count": group["program"].nunique(),
            "source_program_row_count": group["source_row"].nunique(),
            "source_record_count": len(group),

            "institution_sector": "Private",
            "classification_level": "program",
            "unit": "count",
            "scope": "Private health colleges",

            "source_records": _graduate_source_records(group)
        })

    return pd.DataFrame(records).sort_values(
        "year"
    ).reset_index(drop=True)


def calculate_private_graduates_institution_kpis(
    datasets: dict[str, pd.DataFrame]
) -> pd.DataFrame:
    """Calculate private graduate KPIs by source institution block."""

    data = _validate_private_health_graduates_data(datasets)

    return _calculate_private_graduates_institution_kpis_from_validated(data)


def _calculate_private_graduates_institution_kpis_from_validated(
    data: pd.DataFrame
) -> pd.DataFrame:
    """Calculate using inputs validated by the caller."""

    keys = ["year", "institution_block_row", "institution_name"]

    records = []

    for _, group in data.groupby(keys, sort=True):

        first = group.iloc[0]

        records.append({
            **{key: first[key] for key in keys},
            "graduate_count": int(group["graduate_count"].sum()),
            "program_label_count": group["program"].nunique(),
            "source_program_row_count": group["source_row"].nunique(),
            "source_record_count": len(group),
            "institution_ranking_eligible": first[
                "institution_ranking_eligible"
            ],
            "institution_identity_status": first[
                "institution_identity_status"
            ],
            "source_records": _graduate_source_records(group)
        })

    result = pd.DataFrame(records)

    result["total_reported_graduates"] = (
        result.groupby("year")["graduate_count"].transform("sum")
    )

    eligible = result["institution_ranking_eligible"]

    result["eligible_graduates"] = (
        result["graduate_count"].where(eligible, 0)
        .groupby(result["year"]).transform("sum")
    )

    result["institution_share_pct"] = calculate_percentage(
        result["graduate_count"],
        result["total_reported_graduates"]
    )

    rankable = eligible & result["eligible_graduates"].gt(0)

    result["institution_rank"] = (
        result["graduate_count"].where(rankable)
        .groupby(result["year"])
        .rank(method="min", ascending=False)
        .astype("Int64")
    )

    result["institution_sector"] = "Private"
    result["classification_level"] = "program"
    result["unit"] = "count"
    result["share_unit"] = "percent"
    result["scope"] = "Private health colleges"

    return result.sort_values(
        ["year", "institution_rank", "institution_block_row"],
        na_position="last"
    ).reset_index(drop=True)


def calculate_private_graduates_program_kpis(
    datasets: dict[str, pd.DataFrame]
) -> pd.DataFrame:
    """Calculate private graduate KPIs by reported program label."""

    data = _validate_private_health_graduates_data(datasets)

    return _calculate_private_graduates_program_kpis_from_validated(data)


def _calculate_private_graduates_program_kpis_from_validated(
    data: pd.DataFrame
) -> pd.DataFrame:
    """Calculate using inputs validated by the caller."""

    records = []

    for (year, program), group in data.groupby(
        ["year", "program"], sort=True
    ):

        eligible = group["institution_ranking_eligible"]

        records.append({
            "year": int(year),
            "program": program,
            "graduate_count": int(group["graduate_count"].sum()),
            "eligible_graduates": int(
                group.loc[eligible, "graduate_count"].sum()
            ),
            "ambiguous_graduates": int(
                group.loc[~eligible, "graduate_count"].sum()
            ),
            "institution_block_count": group["institution_block_row"].nunique(),
            "source_program_row_count": group["source_row"].nunique(),
            "source_record_count": len(group),
            "source_records": _graduate_source_records(group)
        })

    result = pd.DataFrame(records)

    result["total_reported_graduates"] = (
        result.groupby("year")["graduate_count"].transform("sum")
    )

    result["program_share_pct"] = calculate_percentage(
        result["graduate_count"],
        result["total_reported_graduates"]
    )

    result["program_rank"] = (
        result.groupby("year")["graduate_count"]
        .rank(method="min", ascending=False)
        .astype("Int64")
    )

    result.loc[
        result["total_reported_graduates"].eq(0),
        "program_rank"
    ] = pd.NA

    result["institution_sector"] = "Private"
    result["classification_level"] = "program"
    result["unit"] = "count"
    result["share_unit"] = "percent"
    result["scope"] = "Private health colleges"

    return result.sort_values(
        ["year", "program_rank", "program"]
    ).reset_index(drop=True)


_CALCULATE_PRIVATE_GRADUATES_DEMOGRAPHIC_KPIS_DIMENSION_MAP = {
    "gender": ["gender_name"],
    "nationality": ["nationality_name"],
    "joint": ["gender_name", "nationality_name"]
}



def calculate_private_graduates_demographic_kpis(
    datasets: dict[str, pd.DataFrame],
    dimension: str,
    aggregation_level: str = "annual"
) -> pd.DataFrame:
    """Calculate private graduate demographic KPIs."""

    dimension_map = _CALCULATE_PRIVATE_GRADUATES_DEMOGRAPHIC_KPIS_DIMENSION_MAP

    if dimension not in dimension_map:
        raise ValueError("Invalid demographic dimension.")

    if aggregation_level not in {"annual", "program"}:
        raise ValueError("Invalid aggregation level.")

    data = _validate_private_health_graduates_data(datasets)

    return _calculate_private_graduates_demographic_kpis_from_validated(data, dimension, aggregation_level)


def _calculate_private_graduates_demographic_kpis_from_validated(
    data: pd.DataFrame, dimension: str, aggregation_level: str
) -> pd.DataFrame:
    """Calculate using inputs validated by the caller."""

    dimension_map = _CALCULATE_PRIVATE_GRADUATES_DEMOGRAPHIC_KPIS_DIMENSION_MAP

    parent_keys = ["year"]

    if aggregation_level == "program":
        parent_keys.append("program")

    dimensions = dimension_map[dimension]
    keys = parent_keys + dimensions

    records = []

    for _, parent in data.groupby(parent_keys, sort=True):

        total = int(parent["graduate_count"].sum())
        parent_sources = _graduate_source_records(parent)

        for _, group in parent.groupby(dimensions, sort=True):

            first = group.iloc[0]
            eligible = group["institution_ranking_eligible"]

            records.append({
                **{key: first[key] for key in keys},
                "graduate_count": int(group["graduate_count"].sum()),
                "eligible_graduates": int(
                    group.loc[eligible, "graduate_count"].sum()
                ),
                "ambiguous_graduates": int(
                    group.loc[~eligible, "graduate_count"].sum()
                ),
                "group_total_reported_graduates": total,
                "source_record_count": len(group),
                "source_records": _graduate_source_records(group),
                "group_source_records": parent_sources
            })

    result = pd.DataFrame(records)

    result["demographic_share_pct"] = calculate_percentage(
        result["graduate_count"],
        result["group_total_reported_graduates"]
    )

    result["aggregation_level"] = aggregation_level
    result["institution_sector"] = "Private"
    result["classification_level"] = "program"
    result["unit"] = "count"
    result["share_unit"] = "percent"
    result["scope"] = "Private health colleges"

    return result.sort_values(keys).reset_index(drop=True)
