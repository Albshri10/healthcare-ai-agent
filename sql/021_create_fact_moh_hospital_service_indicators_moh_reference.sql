CREATE TABLE core.fact_moh_hospital_service_indicators_moh_reference (
    year INTEGER NOT NULL,
    indicator_id INTEGER NOT NULL,
    reference_name TEXT NOT NULL,
    indicator_value NUMERIC NOT NULL,
    source_row INTEGER NOT NULL,
    source_file TEXT NOT NULL,
    source_sha256 TEXT NOT NULL,
    scope TEXT NOT NULL,

    CONSTRAINT pk_fact_moh_service_indicators_reference
        PRIMARY KEY (year, indicator_id, reference_name),

    CONSTRAINT fk_moh_service_reference_year
        FOREIGN KEY (year)
        REFERENCES core.dim_year (year),

    CONSTRAINT fk_moh_service_reference_indicator
        FOREIGN KEY (indicator_id)
        REFERENCES core.dim_hospital_service_indicator (indicator_id),

    CONSTRAINT chk_moh_service_reference_name
        CHECK (
            reference_name = BTRIM(reference_name)
            AND reference_name <> ''
        ),

    CONSTRAINT chk_moh_service_reference_value
        CHECK (indicator_value >= 0),

    CONSTRAINT chk_moh_service_reference_source_row
        CHECK (source_row >= 2),

    CONSTRAINT chk_moh_service_reference_source
        CHECK (
            source_file = BTRIM(source_file)
            AND source_file <> ''
            AND source_sha256 ~ '^[0-9a-f]{64}$'
        ),

    CONSTRAINT chk_moh_service_reference_scope
        CHECK (
            scope = BTRIM(scope)
            AND scope <> ''
        )
);
