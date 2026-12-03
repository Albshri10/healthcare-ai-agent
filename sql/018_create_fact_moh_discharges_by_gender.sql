CREATE TABLE core.fact_moh_discharges_by_gender (
    year INTEGER NOT NULL,
    health_cluster_id INTEGER NOT NULL,
    gender_id INTEGER NOT NULL,
    discharges_count BIGINT NOT NULL,
    source_row INTEGER NOT NULL,
    source_file TEXT NOT NULL,
    source_sha256 TEXT NOT NULL,
    unit TEXT NOT NULL DEFAULT 'count',
    scope TEXT NOT NULL DEFAULT 'MoH health clusters',

    CONSTRAINT pk_fact_moh_discharges_by_gender
        PRIMARY KEY (year, health_cluster_id, gender_id),

    CONSTRAINT fk_moh_discharges_gender_year
        FOREIGN KEY (year)
        REFERENCES core.dim_year (year),

    CONSTRAINT fk_moh_discharges_gender_cluster
        FOREIGN KEY (health_cluster_id)
        REFERENCES core.dim_health_cluster (health_cluster_id),

    CONSTRAINT fk_moh_discharges_gender_gender
        FOREIGN KEY (gender_id)
        REFERENCES core.dim_gender (gender_id),

    CONSTRAINT chk_moh_discharges_gender_count
        CHECK (discharges_count >= 0),

    CONSTRAINT chk_moh_discharges_gender_source_row
        CHECK (source_row >= 2),

    CONSTRAINT chk_moh_discharges_gender_source
        CHECK (
            source_file = BTRIM(source_file)
            AND source_file <> ''
            AND source_sha256 ~ '^[0-9a-f]{64}$'
        ),

    CONSTRAINT chk_moh_discharges_gender_unit
        CHECK (unit = 'count'),

    CONSTRAINT chk_moh_discharges_gender_scope
        CHECK (scope = 'MoH health clusters')
);
