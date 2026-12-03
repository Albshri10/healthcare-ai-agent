CREATE TABLE IF NOT EXISTS core.fact_private_sector_workforce_by_facility (
    year INTEGER NOT NULL,
    facility_type_id INTEGER NOT NULL,
    category_id INTEGER NOT NULL,
    gender_id INTEGER NOT NULL,
    nationality_id INTEGER NOT NULL,
    workforce_count BIGINT NOT NULL,
    unit TEXT NOT NULL,
    source_file TEXT NOT NULL,
    source_sha256 TEXT NOT NULL,
    reference_file TEXT NOT NULL,
    reference_sha256 TEXT NOT NULL,

    CONSTRAINT pk_private_workforce_facility
        PRIMARY KEY (
            year,
            facility_type_id,
            category_id,
            gender_id,
            nationality_id
        ),

    CONSTRAINT fk_private_workforce_facility_year
        FOREIGN KEY (year)
        REFERENCES core.dim_year (year),

    CONSTRAINT fk_private_workforce_facility_type
        FOREIGN KEY (facility_type_id)
        REFERENCES core.dim_facility_type (facility_type_id),

    CONSTRAINT fk_private_workforce_facility_category
        FOREIGN KEY (category_id)
        REFERENCES core.dim_workforce_category (category_id),

    CONSTRAINT fk_private_workforce_facility_gender
        FOREIGN KEY (gender_id)
        REFERENCES core.dim_gender (gender_id),

    CONSTRAINT fk_private_workforce_facility_nationality
        FOREIGN KEY (nationality_id)
        REFERENCES core.dim_nationality (nationality_id),

    CONSTRAINT chk_private_workforce_facility_count
        CHECK (workforce_count >= 0),

    CONSTRAINT chk_private_workforce_facility_unit
        CHECK (unit = 'count'),

    CONSTRAINT chk_private_workforce_facility_provenance
        CHECK (
            BTRIM(source_file) <> ''
            AND BTRIM(reference_file) <> ''
            AND source_sha256 ~ '^[0-9a-fA-F]{64}$'
            AND reference_sha256 ~ '^[0-9a-fA-F]{64}$'
        )
);
