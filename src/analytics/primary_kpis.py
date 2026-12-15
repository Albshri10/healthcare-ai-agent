"""Validation and KPI calculations for primary healthcare datasets."""

import numpy as np
import pandas as pd

from src.analytics.metrics import (
    calculate_percentage,
    calculate_yoy_growth,
    calculate_cagr,
    calculate_historical_index,
)
def _validate_primary_table(
    df: pd.DataFrame,
    name: str,
    keys: list[str],
    value_column: str,
    expected_unit: str,
    integer_values: bool = True
) -> pd.DataFrame:
    """Validate and normalize a primary analytical dataset."""

    if df.empty:
        raise ValueError(f"{name}: Dataset is empty.")

    if not df.columns.is_unique:
        raise ValueError(f"{name}: Duplicate column names.")

    required_columns = [
        *keys,
        value_column,
        "unit",
        "source_file"
    ]

    missing_columns = set(required_columns) - set(df.columns)

    if missing_columns:
        raise ValueError(
            f"{name}: Missing columns: {sorted(missing_columns)}"
        )

    data = df.copy()

    if data[required_columns].isna().any().any():
        raise ValueError(f"{name}: Missing values detected.")

    if data.duplicated(subset=keys).any():
        raise ValueError(f"{name}: Duplicate records detected.")

    if (
        not pd.api.types.is_integer_dtype(data["year"])
        or (data["year"] <= 0).any()
    ):
        raise ValueError(f"{name}: Invalid years.")

    if not data["unit"].eq(expected_unit).all():
        raise ValueError(
            f"{name}: Expected unit '{expected_unit}'."
        )

    if data["source_file"].astype(str).str.strip().eq("").any():
        raise ValueError(f"{name}: Empty source file names.")

    data[value_column] = pd.to_numeric(
        data[value_column],
        errors="raise"
    )

    values = data[value_column]

    if not np.isfinite(values).all():
        raise ValueError(f"{name}: Non-finite values detected.")

    if (values < 0).any():
        raise ValueError(f"{name}: Negative values detected.")

    if integer_values and (values % 1 != 0).any():
        raise ValueError(f"{name}: Counts must be integers.")

    return data


def validate_inpatients_data(
    datasets: dict[str, pd.DataFrame]
) -> None:
    """Validate inpatient datasets and reconcile annual totals."""

    sectors = _validate_primary_table(
        df=datasets["inpatients_by_sector"],
        name="inpatients_by_sector",
        keys=["year", "sector_name"],
        value_column="inpatient_count",
        expected_unit="count"
    )

    totals = _validate_primary_table(
        df=datasets["inpatients_total"],
        name="inpatients_total",
        keys=["year"],
        value_column="total_inpatients",
        expected_unit="count"
    )

    rates = _validate_primary_table(
        df=datasets["inpatients_admission_rate"],
        name="inpatients_admission_rate",
        keys=["year"],
        value_column="admissions_per_100",
        expected_unit="admissions_per_100_persons",
        integer_values=False
    )

    sector_years = set(sectors["year"])
    total_years = set(totals["year"])
    rate_years = set(rates["year"])

    if not sector_years == total_years == rate_years:
        raise ValueError(
            "Inpatients: Inconsistent year coverage."
        )

    expected_sectors = {
        "MoH",
        "Other Governmental Sector",
        "Private Sector"
    }

    for year, group in sectors.groupby("year"):

        actual_sectors = set(group["sector_name"])

        if actual_sectors != expected_sectors:
            raise ValueError(
                f"Inpatients: Invalid sector coverage for {year}. "
                f"Expected {sorted(expected_sectors)}, "
                f"found {sorted(actual_sectors)}."
            )

    calculated_totals = (
        sectors.groupby("year")["inpatient_count"]
        .sum()
        .sort_index()
    )

    reported_totals = (
        totals.set_index("year")["total_inpatients"]
        .sort_index()
    )

    mismatched_years = calculated_totals.index[
        calculated_totals.ne(reported_totals)
    ].tolist()

    if mismatched_years:
        raise ValueError(
            "Inpatients: Sector totals do not match reported "
            f"totals for years {mismatched_years}."
        )

def calculate_inpatients_annual_kpis(
    datasets: dict[str, pd.DataFrame]
) -> pd.DataFrame:
    """Calculate annual inpatient KPIs after data validation."""

    validate_inpatients_data(datasets)

    return _calculate_inpatients_annual_kpis_from_validated(datasets)


def _calculate_inpatients_annual_kpis_from_validated(
    datasets: dict[str, pd.DataFrame]
) -> pd.DataFrame:
    """Calculate using inputs validated by the caller."""

    totals = datasets["inpatients_total"][
        [
            "year",
            "total_inpatients",
            "unit",
            "source_file"
        ]
    ].copy()

    rates = datasets["inpatients_admission_rate"][
        [
            "year",
            "admissions_per_100",
            "unit",
            "source_file"
        ]
    ].copy()

    totals = totals.rename(
        columns={
            "unit": "inpatients_unit",
            "source_file": "inpatients_source_file"
        }
    )

    rates = rates.rename(
        columns={
            "unit": "admission_rate_unit",
            "source_file": "admission_rate_source_file"
        }
    )

    totals["total_inpatients"] = pd.to_numeric(
        totals["total_inpatients"],
        errors="raise"
    )

    rates["admissions_per_100"] = pd.to_numeric(
        rates["admissions_per_100"],
        errors="raise"
    )

    annual = totals.merge(
        rates,
        on="year",
        how="inner",
        validate="one_to_one"
    )

    annual = annual.set_index("year").sort_index()

    annual["inpatients_yoy_pct"] = calculate_yoy_growth(
        annual["total_inpatients"]
    )

    base_year = int(annual.index.min())

    annual["inpatients_index_base100"] = (
        calculate_historical_index(
            annual["total_inpatients"],
            base_year=base_year
        )
    )

    annual["index_base_year"] = base_year

    annual["scope"] = "KSA hospitals - all health sectors"

    return annual.reset_index()

def calculate_inpatients_sector_kpis(
    datasets: dict[str, pd.DataFrame]
) -> pd.DataFrame:
    """Calculate annual inpatient shares by healthcare sector."""

    validate_inpatients_data(datasets)

    return _calculate_inpatients_sector_kpis_from_validated(datasets)


def _calculate_inpatients_sector_kpis_from_validated(
    datasets: dict[str, pd.DataFrame]
) -> pd.DataFrame:
    """Calculate using inputs validated by the caller."""

    sectors = datasets["inpatients_by_sector"][
        [
            "year",
            "sector_name",
            "inpatient_count",
            "unit",
            "source_file"
        ]
    ].copy()

    totals = datasets["inpatients_total"][
        [
            "year",
            "total_inpatients",
            "unit",
            "source_file"
        ]
    ].copy()

    sectors = sectors.rename(
        columns={
            "unit": "sector_inpatients_unit",
            "source_file": "sector_source_file"
        }
    )

    totals = totals.rename(
        columns={
            "unit": "total_inpatients_unit",
            "source_file": "total_source_file"
        }
    )

    sectors["inpatient_count"] = pd.to_numeric(
        sectors["inpatient_count"],
        errors="raise"
    )

    totals["total_inpatients"] = pd.to_numeric(
        totals["total_inpatients"],
        errors="raise"
    )

    result = sectors.merge(
        totals,
        on="year",
        how="inner",
        validate="many_to_one"
    )

    result["sector_share_pct"] = calculate_percentage(
        result["inpatient_count"],
        result["total_inpatients"]
    )

    positive_totals = result.loc[
        result["total_inpatients"].gt(0)
    ]

    shares = positive_totals["sector_share_pct"]

    if not shares.between(0, 100).all():
        raise ValueError(
            "Inpatients: Sector shares must be between 0 and 100."
        )

    annual_shares = (
        positive_totals.groupby("year")["sector_share_pct"]
        .sum()
    )

    if not np.isclose(
        annual_shares,
        100.0,
        rtol=0,
        atol=1e-8
    ).all():
        raise ValueError(
            "Inpatients: Annual sector shares must sum to 100."
        )

    result["sector_share_unit"] = "percent"

    result["scope"] = "KSA hospitals - all health sectors"

    return result.sort_values(
        ["year", "sector_name"]
    ).reset_index(drop=True)

def calculate_inpatients_cagr_kpis(
    datasets: dict[str, pd.DataFrame]
) -> pd.DataFrame:
    """Calculate inpatient CAGR for national totals and sectors."""

    validate_inpatients_data(datasets)

    return _calculate_inpatients_cagr_kpis_from_validated(datasets)


def _calculate_inpatients_cagr_kpis_from_validated(
    datasets: dict[str, pd.DataFrame]
) -> pd.DataFrame:
    """Calculate using inputs validated by the caller."""

    records = []

    def build_record(
        data: pd.DataFrame,
        value_column: str,
        aggregation_level: str,
        sector_name: str
    ) -> dict:
        """Build a CAGR record from validated annual data."""

        data = data.sort_values("year")

        first = data.iloc[0]
        last = data.iloc[-1]

        start_year = int(first["year"])
        end_year = int(last["year"])

        start_value = int(first[value_column])
        end_value = int(last[value_column])

        return {
            "aggregation_level": aggregation_level,
            "sector_name": sector_name,
            "start_year": start_year,
            "end_year": end_year,
            "elapsed_years": end_year - start_year,
            "observed_years": len(data),
            "start_inpatients": start_value,
            "end_inpatients": end_value,
            "inpatients_unit": "count",
            "inpatients_cagr_pct": calculate_cagr(
                start_value,
                end_value,
                start_year,
                end_year
            ),
            "cagr_unit": "percent",
            "start_source_file": first["source_file"],
            "end_source_file": last["source_file"],
            "scope": "KSA hospitals - all health sectors"
        }

    totals = datasets["inpatients_total"].copy()

    totals["total_inpatients"] = pd.to_numeric(
        totals["total_inpatients"],
        errors="raise"
    )

    records.append(
        build_record(
            data=totals,
            value_column="total_inpatients",
            aggregation_level="national_total",
            sector_name="All Sectors"
        )
    )

    sectors = datasets["inpatients_by_sector"].copy()

    sectors["inpatient_count"] = pd.to_numeric(
        sectors["inpatient_count"],
        errors="raise"
    )

    for sector_name, group in sectors.groupby(
        "sector_name",
        sort=True
    ):
        records.append(
            build_record(
                data=group,
                value_column="inpatient_count",
                aggregation_level="sector",
                sector_name=sector_name
            )
        )

    return pd.DataFrame(records)

def validate_phc_workforce_data(
    datasets: dict[str, pd.DataFrame]
) -> None:
    """Validate PHC workforce data and annual category coverage."""

    workforce = _validate_primary_table(
        df=datasets["phc_workforce"],
        name="phc_workforce",
        keys=[
            "year",
            "category_name",
            "nationality_name"
        ],
        value_column="workforce_count",
        expected_unit="count"
    )

    expected_categories = {
        "Allied health Personnel",
        "Dentists",
        "Midwives",
        "Nurses",
        "Pharmacists",
        "Physicians"
    }

    expected_nationalities = {
        "Saudi",
        "Non-Saudi"
    }

    expected_combinations = {
        (category, nationality)
        for category in expected_categories
        for nationality in expected_nationalities
    }

    for year, group in workforce.groupby("year"):

        actual_categories = set(
            group["category_name"]
        )

        actual_nationalities = set(
            group["nationality_name"]
        )

        if actual_categories != expected_categories:
            raise ValueError(
                f"PHC Workforce: Invalid category coverage "
                f"for {year}. "
                f"Expected {sorted(expected_categories)}, "
                f"found {sorted(actual_categories, key=str)}."
            )

        if actual_nationalities != expected_nationalities:
            raise ValueError(
                f"PHC Workforce: Invalid nationality coverage "
                f"for {year}. "
                f"Expected {sorted(expected_nationalities)}, "
                f"found {sorted(actual_nationalities, key=str)}."
            )

        actual_combinations = set(
            group[
                ["category_name", "nationality_name"]
            ].itertuples(index=False, name=None)
        )

        missing_combinations = (
            expected_combinations - actual_combinations
        )

        unexpected_combinations = (
            actual_combinations - expected_combinations
        )

        if missing_combinations or unexpected_combinations:
            raise ValueError(
                f"PHC Workforce: Invalid category-nationality "
                f"coverage for {year}. "
                f"Missing: {sorted(missing_combinations)}. "
                f"Unexpected: {sorted(unexpected_combinations)}."
            )


def calculate_phc_workforce_annual_kpis(
    datasets: dict[str, pd.DataFrame]
) -> pd.DataFrame:
    """Calculate annual PHC workforce KPIs after data validation."""

    validate_phc_workforce_data(datasets)

    return _calculate_phc_workforce_annual_kpis_from_validated(datasets)


def _calculate_phc_workforce_annual_kpis_from_validated(
    datasets: dict[str, pd.DataFrame]
) -> pd.DataFrame:
    """Calculate using inputs validated by the caller."""

    workforce = datasets["phc_workforce"].copy()

    workforce["workforce_count"] = pd.to_numeric(
        workforce["workforce_count"],
        errors="raise"
    )

    annual = (
        workforce.groupby("year")
        .agg(
            total_workforce=("workforce_count", "sum"),
            source_files=(
                "source_file",
                lambda values: tuple(sorted(set(values)))
            )
        )
        .sort_index()
    )

    annual["workforce_yoy_pct"] = calculate_yoy_growth(
        annual["total_workforce"]
    )

    base_year = int(annual.index.min())

    annual["workforce_index_base100"] = (
        calculate_historical_index(
            annual["total_workforce"],
            base_year=base_year
        )
    )

    annual["index_base_year"] = base_year

    annual["workforce_unit"] = "count"

    annual["scope"] = "MoH primary healthcare centers"

    return annual.reset_index()

def calculate_phc_workforce_nationality_kpis(
    datasets: dict[str, pd.DataFrame]
) -> pd.DataFrame:
    """Calculate annual PHC workforce nationality shares."""

    validate_phc_workforce_data(datasets)

    return _calculate_phc_workforce_nationality_kpis_from_validated(datasets)


def _calculate_phc_workforce_nationality_kpis_from_validated(
    datasets: dict[str, pd.DataFrame]
) -> pd.DataFrame:
    """Calculate using inputs validated by the caller."""

    workforce = datasets["phc_workforce"].copy()

    workforce["workforce_count"] = pd.to_numeric(
        workforce["workforce_count"],
        errors="raise"
    )

    annual = (
        workforce.groupby(
            ["year", "nationality_name"]
        )["workforce_count"]
        .sum()
        .unstack("nationality_name")
        .rename(
            columns={
                "Saudi": "saudi_workforce",
                "Non-Saudi": "non_saudi_workforce"
            }
        )
        .sort_index()
    )

    annual.columns.name = None

    annual["total_workforce"] = (
        annual["saudi_workforce"]
        + annual["non_saudi_workforce"]
    )

    annual["saudization_rate_pct"] = calculate_percentage(
        annual["saudi_workforce"],
        annual["total_workforce"]
    )

    annual["non_saudi_share_pct"] = calculate_percentage(
        annual["non_saudi_workforce"],
        annual["total_workforce"]
    )

    positive_totals = annual.loc[
        annual["total_workforce"].gt(0)
    ]

    share_columns = [
        "saudization_rate_pct",
        "non_saudi_share_pct"
    ]

    for column in share_columns:

        if not positive_totals[column].between(0, 100).all():
            raise ValueError(
                f"PHC Workforce: Invalid percentage in {column}."
            )

    combined_shares = positive_totals[share_columns].sum(axis=1)

    if not np.isclose(
        combined_shares,
        100.0,
        rtol=0,
        atol=1e-8
    ).all():
        raise ValueError(
            "PHC Workforce: Nationality shares must sum to 100."
        )

    annual["source_files"] = (
        workforce.groupby("year")["source_file"]
        .agg(lambda values: tuple(sorted(set(values))))
    )

    annual["workforce_unit"] = "count"

    annual["nationality_share_unit"] = "percent"

    annual["scope"] = "MoH primary healthcare centers"

    return annual.reset_index()

def calculate_phc_workforce_category_kpis(
    datasets: dict[str, pd.DataFrame]
) -> pd.DataFrame:
    """Calculate workforce distribution and nationality shares by category."""

    validate_phc_workforce_data(datasets)

    return _calculate_phc_workforce_category_kpis_from_validated(datasets)


def _calculate_phc_workforce_category_kpis_from_validated(
    datasets: dict[str, pd.DataFrame]
) -> pd.DataFrame:
    """Calculate using inputs validated by the caller."""

    workforce = datasets["phc_workforce"].copy()

    workforce["workforce_count"] = pd.to_numeric(
        workforce["workforce_count"],
        errors="raise"
    )

    categories = (
        workforce.groupby(
            ["year", "category_name", "nationality_name"]
        )["workforce_count"]
        .sum()
        .unstack("nationality_name")
        .rename(
            columns={
                "Saudi": "saudi_workforce",
                "Non-Saudi": "non_saudi_workforce"
            }
        )
        .reset_index()
    )

    categories.columns.name = None

    categories["category_workforce"] = (
        categories["saudi_workforce"]
        + categories["non_saudi_workforce"]
    )

    annual_totals = (
        workforce.groupby("year")
        .agg(
            total_workforce=("workforce_count", "sum"),
            total_source_files=(
                "source_file",
                lambda values: tuple(sorted(set(values)))
            )
        )
        .reset_index()
    )

    result = categories.merge(
        annual_totals,
        on="year",
        how="inner",
        validate="many_to_one"
    )

    result["category_share_pct"] = calculate_percentage(
        result["category_workforce"],
        result["total_workforce"]
    )

    result["saudization_rate_pct"] = calculate_percentage(
        result["saudi_workforce"],
        result["category_workforce"]
    )

    result["non_saudi_share_pct"] = calculate_percentage(
        result["non_saudi_workforce"],
        result["category_workforce"]
    )

    positive_totals = result.loc[
        result["total_workforce"].gt(0)
    ]

    if not positive_totals["category_share_pct"].between(
        0, 100
    ).all():
        raise ValueError(
            "PHC Workforce: Invalid category shares."
        )

    annual_shares = (
        positive_totals.groupby("year")["category_share_pct"]
        .sum()
    )

    if not np.isclose(
        annual_shares,
        100.0,
        rtol=0,
        atol=1e-8
    ).all():
        raise ValueError(
            "PHC Workforce: Annual category shares must sum to 100."
        )

    positive_categories = result.loc[
        result["category_workforce"].gt(0)
    ]

    nationality_columns = [
        "saudization_rate_pct",
        "non_saudi_share_pct"
    ]

    for column in nationality_columns:

        if not positive_categories[column].between(0, 100).all():
            raise ValueError(
                f"PHC Workforce: Invalid percentage in {column}."
            )

    nationality_shares = positive_categories[
        nationality_columns
    ].sum(axis=1)

    if not np.isclose(
        nationality_shares,
        100.0,
        rtol=0,
        atol=1e-8
    ).all():
        raise ValueError(
            "PHC Workforce: Category nationality shares "
            "must sum to 100."
        )

    category_sources = (
        workforce.groupby(["year", "category_name"])["source_file"]
        .agg(lambda values: tuple(sorted(set(values))))
        .rename("category_source_files")
        .reset_index()
    )

    result = result.merge(
        category_sources,
        on=["year", "category_name"],
        how="left",
        validate="one_to_one"
    )

    result["workforce_unit"] = "count"

    result["category_share_unit"] = "percent"

    result["nationality_share_unit"] = "percent"

    result["scope"] = "MoH primary healthcare centers"

    return result.sort_values(
        ["year", "category_name"]
    ).reset_index(drop=True)

def calculate_phc_workforce_cagr_kpis(
    datasets: dict[str, pd.DataFrame]
) -> pd.DataFrame:
    """Calculate PHC workforce CAGR across aggregation levels."""

    validate_phc_workforce_data(datasets)

    return _calculate_phc_workforce_cagr_kpis_from_validated(datasets)


def _calculate_phc_workforce_cagr_kpis_from_validated(
    datasets: dict[str, pd.DataFrame]
) -> pd.DataFrame:
    """Calculate using inputs validated by the caller."""

    workforce = datasets["phc_workforce"].copy()

    workforce["workforce_count"] = pd.to_numeric(
        workforce["workforce_count"],
        errors="raise"
    )

    records = []

    def build_record(
        data: pd.DataFrame,
        aggregation_level: str,
        group_name: str
    ) -> dict:
        """Aggregate annual workforce and calculate CAGR."""

        annual = (
            data.groupby("year")
            .agg(
                workforce_count=("workforce_count", "sum"),
                source_files=(
                    "source_file",
                    lambda values: tuple(sorted(set(values)))
                )
            )
            .sort_index()
        )

        start_year = int(annual.index.min())
        end_year = int(annual.index.max())

        first = annual.iloc[0]
        last = annual.iloc[-1]

        start_value = int(first["workforce_count"])
        end_value = int(last["workforce_count"])

        return {
            "aggregation_level": aggregation_level,
            "group_name": group_name,
            "start_year": start_year,
            "end_year": end_year,
            "elapsed_years": end_year - start_year,
            "observed_years": len(annual),
            "start_workforce": start_value,
            "end_workforce": end_value,
            "workforce_unit": "count",
            "workforce_cagr_pct": calculate_cagr(
                start_value,
                end_value,
                start_year,
                end_year
            ),
            "cagr_unit": "percent",
            "start_source_files": first["source_files"],
            "end_source_files": last["source_files"],
            "scope": "MoH primary healthcare centers"
        }

    records.append(
        build_record(
            data=workforce,
            aggregation_level="total",
            group_name="All Workforce"
        )
    )

    for nationality, group in workforce.groupby(
        "nationality_name",
        sort=True
    ):
        records.append(
            build_record(
                data=group,
                aggregation_level="nationality",
                group_name=nationality
            )
        )

    for category, group in workforce.groupby(
        "category_name",
        sort=True
    ):
        records.append(
            build_record(
                data=group,
                aggregation_level="category",
                group_name=category
            )
        )

    return pd.DataFrame(records)
