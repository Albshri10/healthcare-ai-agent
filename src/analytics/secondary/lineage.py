"""Shared source lineage helpers."""

import pandas as pd


def _graduate_source_records(
    data: pd.DataFrame
) -> tuple:
    """Extract unique graduate source lineage."""

    return tuple(
        data[["source_file", "source_sha256"]]
        .drop_duplicates()
        .sort_values(["source_file", "source_sha256"])
        .itertuples(index=False, name=None)
    )
