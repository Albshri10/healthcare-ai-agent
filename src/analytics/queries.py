"""Database queries for healthcare analytics."""

import pandas as pd

from src.ingestion.db_connection import get_connection


PRIMARY_QUERIES = {
    "inpatients_by_sector": """
        SELECT
            f.year,
            s.sector_name,
            f.inpatient_count,
            f.unit,
            f.source_file
        FROM core.fact_inpatients_by_sector f
        JOIN core.dim_sector s USING (sector_id)
        ORDER BY f.year, s.sector_name;
    """,

    "inpatients_total": """
        SELECT
            year,
            total_inpatients,
            unit,
            source_file
        FROM core.fact_inpatients_total
        ORDER BY year;
    """,

    "inpatients_admission_rate": """
        SELECT
            year,
            admissions_per_100,
            unit,
            source_file
        FROM core.fact_inpatients_admission_rate
        ORDER BY year;
    """,

    "phc_workforce": """
        SELECT
            f.year,
            c.category_name,
            n.nationality_name,
            f.workforce_count,
            f.unit,
            f.source_file
        FROM core.fact_workforce_detail f
        JOIN core.dim_workforce_category c USING (category_id)
        JOIN core.dim_nationality n USING (nationality_id)
        ORDER BY f.year, c.category_name, n.nationality_name;
    """
}


def _fetch_datasets(queries):
    """Retrieve analytical datasets in a read-only transaction."""

    datasets = {}
    conn = get_connection()

    try:
        cursor = conn.cursor()

        try:
            cursor.execute(
                "SET TRANSACTION ISOLATION LEVEL "
                "REPEATABLE READ, READ ONLY"
            )

            for name, query in queries.items():
                cursor.execute(query)

                columns = [
                    column[0]
                    for column in cursor.description
                ]

                rows = cursor.fetchall()

                if not rows:
                    raise ValueError(
                        f"No data found for dataset: {name}"
                    )

                datasets[name] = pd.DataFrame(
                    rows,
                    columns=columns
                )

        finally:
            cursor.close()

    finally:
        conn.close()

    return datasets


def load_primary_data():
    """Load all available primary healthcare datasets."""

    return _fetch_datasets(PRIMARY_QUERIES)


SECONDARY_QUERIES = {
    "moh_admissions_by_gender": """
        SELECT
            f.year,
            c.health_cluster_name,
            g.gender_name,
            f.admissions_count,
            f.unit,
            f.scope,
            f.source_row,
            f.source_file,
            f.source_sha256
        FROM core.fact_moh_admissions_by_gender f
        JOIN core.dim_health_cluster c USING (health_cluster_id)
        JOIN core.dim_gender g USING (gender_id)
        ORDER BY f.year, c.health_cluster_name, g.gender_name;
    """,

    "moh_admissions_by_nationality": """
        SELECT
            f.year,
            c.health_cluster_name,
            n.nationality_name,
            f.admissions_count,
            f.unit,
            f.scope,
            f.source_row,
            f.source_file,
            f.source_sha256
        FROM core.fact_moh_admissions_by_nationality f
        JOIN core.dim_health_cluster c USING (health_cluster_id)
        JOIN core.dim_nationality n USING (nationality_id)
        ORDER BY f.year, c.health_cluster_name, n.nationality_name;
    """,

    "moh_discharges_by_gender": """
        SELECT
            f.year,
            c.health_cluster_name,
            g.gender_name,
            f.discharges_count,
            f.unit,
            f.scope,
            f.source_row,
            f.source_file,
            f.source_sha256
        FROM core.fact_moh_discharges_by_gender f
        JOIN core.dim_health_cluster c USING (health_cluster_id)
        JOIN core.dim_gender g USING (gender_id)
        ORDER BY f.year, c.health_cluster_name, g.gender_name;
    """,

    "moh_discharges_by_nationality": """
        SELECT
            f.year,
            c.health_cluster_name,
            n.nationality_name,
            f.discharges_count,
            f.unit,
            f.scope,
            f.source_row,
            f.source_file,
            f.source_sha256
        FROM core.fact_moh_discharges_by_nationality f
        JOIN core.dim_health_cluster c USING (health_cluster_id)
        JOIN core.dim_nationality n USING (nationality_id)
        ORDER BY f.year, c.health_cluster_name, n.nationality_name;
    """,

    "moh_service_indicators_by_cluster": """
        SELECT
            f.year,
            c.health_cluster_name,
            i.indicator_code,
            i.indicator_name,
            i.indicator_unit AS unit,
            f.indicator_value,
            f.scope,
            f.source_row,
            f.source_file,
            f.source_sha256
        FROM core.fact_moh_hospital_service_indicators_by_cluster f
        JOIN core.dim_health_cluster c USING (health_cluster_id)
        JOIN core.dim_hospital_service_indicator i USING (indicator_id)
        ORDER BY f.year, c.health_cluster_name, i.indicator_code;
    """,

    "moh_service_indicators_reference": """
        SELECT
            f.year,
            i.indicator_code,
            i.indicator_name,
            i.indicator_unit AS unit,
            f.reference_name,
            f.indicator_value,
            f.scope,
            f.source_row,
            f.source_file,
            f.source_sha256
        FROM core.fact_moh_hospital_service_indicators_moh_reference f
        JOIN core.dim_hospital_service_indicator i USING (indicator_id)
        ORDER BY f.year, i.indicator_code, f.reference_name;
    """,

    "governmental_health_graduates": """
        SELECT
            f.year,
            c.classification_name AS specialty_group,
            c.classification_level,
            i.institution_name,
            i.institution_sector,
            g.gender_name,
            n.nationality_name,
            f.graduate_count,
            f.unit,
            f.source_file,
            f.source_sha256
        FROM core.fact_governmental_health_graduates f
        JOIN core.dim_graduate_classification c USING (classification_id)
        JOIN core.dim_health_education_institution i USING (institution_id)
        JOIN core.dim_gender g USING (gender_id)
        JOIN core.dim_nationality n USING (nationality_id)
        ORDER BY f.year, c.classification_name,
                 i.institution_name, g.gender_name, n.nationality_name;
    """,

    "private_health_graduates": """
        SELECT
            f.year,
            i.institution_name,
            i.institution_sector,
            f.institution_block_row,
            f.source_row,
            f.program,
            f.college_heading,
            g.gender_name,
            n.nationality_name,
            f.graduate_count,
            f.unit,
            f.source_file,
            f.source_sha256
        FROM core.fact_private_health_graduates f
        JOIN core.dim_health_education_institution i USING (institution_id)
        JOIN core.dim_gender g USING (gender_id)
        JOIN core.dim_nationality n USING (nationality_id)
        ORDER BY f.year, f.institution_block_row,
                 f.source_row, g.gender_name, n.nationality_name;
    """,

    "private_workforce_by_region": """
        SELECT
            f.year,
            r.region_name,
            c.category_name,
            g.gender_name,
            n.nationality_name,
            f.workforce_count,
            f.unit,
            f.source_file,
            f.source_sha256
        FROM core.fact_private_sector_workforce_by_region f
        JOIN core.dim_region r USING (region_id)
        JOIN core.dim_workforce_category c USING (category_id)
        JOIN core.dim_gender g USING (gender_id)
        JOIN core.dim_nationality n USING (nationality_id)
        ORDER BY f.year, r.region_name, c.category_name,
                 g.gender_name, n.nationality_name;
    """,

    "private_workforce_by_facility": """
        SELECT
            f.year,
            t.facility_type_name,
            c.category_name,
            g.gender_name,
            n.nationality_name,
            f.workforce_count,
            f.unit,
            f.source_file,
            f.source_sha256,
            f.reference_file,
            f.reference_sha256
        FROM core.fact_private_sector_workforce_by_facility f
        JOIN core.dim_facility_type t USING (facility_type_id)
        JOIN core.dim_workforce_category c USING (category_id)
        JOIN core.dim_gender g USING (gender_id)
        JOIN core.dim_nationality n USING (nationality_id)
        ORDER BY f.year, t.facility_type_name, c.category_name,
                 g.gender_name, n.nationality_name;
    """
}


def load_secondary_data():
    """Load all available secondary healthcare datasets."""

    return _fetch_datasets(SECONDARY_QUERIES)

def load_all_data():
    """Load primary and secondary data from a consistent snapshot."""

    overlapping_keys = (
        PRIMARY_QUERIES.keys() & SECONDARY_QUERIES.keys()
    )

    if overlapping_keys:
        raise ValueError(
            f"Duplicate dataset names: {sorted(overlapping_keys)}"
        )

    all_queries = {
        **PRIMARY_QUERIES,
        **SECONDARY_QUERIES
    }

    datasets = _fetch_datasets(all_queries)

    return {
        "primary": {
            name: datasets[name]
            for name in PRIMARY_QUERIES
        },
        "secondary": {
            name: datasets[name]
            for name in SECONDARY_QUERIES
        }
    }