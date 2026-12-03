CREATE TABLE core.fact_moh_hospital_service_indicators_by_cluster (
    year INTEGER NOT NULL,
    health_cluster_id INTEGER NOT NULL,
    indicator_id INTEGER NOT NULL,
    indicator_value NUMERIC NOT NULL,
    source_row INTEGER NOT NULL,
    source_file TEXT NOT NULL,
    source_sha256 TEXT NOT NULL,
    scope TEXT NOT NULL DEFAULT 'MoH health clusters',

    CONSTRAINT pk_fact_moh_hospital_service_indicators_cluster
        PRIMARY KEY (year, health_cluster_id, indicator_id),

    CONSTRAINT fk_moh_service_indicators_cluster_year
        FOREIGN KEY (year)
        REFERENCES core.dim_year (year),

    CONSTRAINT fk_moh_service_indicators_cluster_cluster
        FOREIGN KEY (health_cluster_id)
        REFERENCES core.dim_health_cluster (health_cluster_id),

    CONSTRAINT fk_moh_service_indicators_cluster_indicator
        FOREIGN KEY (indicator_id)
        REFERENCES core.dim_hospital_service_indicator (indicator_id),

    CONSTRAINT chk_moh_service_indicators_cluster_value
        CHECK (indicator_value >= 0),

    CONSTRAINT chk_moh_service_indicators_cluster_source_row
        CHECK (source_row >= 2),

    CONSTRAINT chk_moh_service_indicators_cluster_source
        CHECK (
            source_file = BTRIM(source_file)
            AND source_file <> ''
            AND source_sha256 ~ '^[0-9a-f]{64}$'
        ),

    CONSTRAINT chk_moh_service_indicators_cluster_scope
        CHECK (scope = 'MoH health clusters')
);
