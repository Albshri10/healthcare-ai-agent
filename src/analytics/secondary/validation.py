"""Shared validation for secondary healthcare datasets."""

import numpy as np
import pandas as pd


def _validate_secondary_table(
    df: pd.DataFrame,
    name: str,
    keys: list[str],
    value_column: str,
    expected_units: set[str],
    integer_values: bool = True,
    extra_columns: tuple[str, ...] = ()
) -> pd.DataFrame:
    """Validate and normalize a secondary analytical dataset."""

    if df.empty:
        raise ValueError(f"{name}: Dataset is empty.")

    if not df.columns.is_unique:
        raise ValueError(f"{name}: Duplicate column names.")

    required_columns = list(dict.fromkeys([
        *keys,
        value_column,
        "unit",
        "source_file",
        "source_sha256",
        *extra_columns
    ]))

    missing_columns = set(required_columns) - set(df.columns)

    if missing_columns:
        raise ValueError(
            f"{name}: Missing columns: {sorted(missing_columns)}"
        )

    data = df.copy()

    if data[required_columns].isna().any().any():
        raise ValueError(
            f"{name}: Missing values detected."
        )

    if (
        not pd.api.types.is_integer_dtype(data["year"])
        or (data["year"] <= 0).any()
    ):
        raise ValueError(f"{name}: Invalid years.")

    if data.duplicated(subset=keys).any():
        raise ValueError(
            f"{name}: Duplicate records detected."
        )

    for column in keys:

        if data[column].astype(str).str.strip().eq("").any():
            raise ValueError(
                f"{name}: Empty key values in {column}."
            )

    if not data["unit"].isin(expected_units).all():

        invalid_units = set(data["unit"]) - expected_units

        raise ValueError(
            f"{name}: Invalid units: "
            f"{sorted(invalid_units, key=str)}."
        )

    if data["source_file"].astype(str).str.strip().eq("").any():
        raise ValueError(
            f"{name}: Empty source file names."
        )

    valid_hashes = (
        data["source_sha256"]
        .astype(str)
        .str.fullmatch(r"[0-9a-fA-F]{64}")
    )

    if not valid_hashes.all():
        raise ValueError(
            f"{name}: Invalid source SHA256 hashes."
        )

    if data[value_column].map(
        lambda value: isinstance(value, (bool, np.bool_))
    ).any():
        raise ValueError(
            f"{name}: Boolean values are not valid numeric values."
        )

    try:
        data[value_column] = pd.to_numeric(
            data[value_column],
            errors="raise"
        )

    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"{name}: Invalid numeric values in {value_column}."
        ) from exc

    values = data[value_column]

    if not np.isfinite(values).all():
        raise ValueError(
            f"{name}: Non-finite values detected."
        )

    if (values < 0).any():
        raise ValueError(
            f"{name}: Negative values detected."
        )

    if integer_values and (values % 1 != 0).any():
        raise ValueError(
            f"{name}: Counts must be integers."
        )

    return data
