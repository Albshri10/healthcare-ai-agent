CREATE TABLE IF NOT EXISTS core.fact_private_sector_workforce_by_region (
    year INTEGER NOT NULL,
    region_id INTEGER NOT NULL,
    category_id INTEGER NOT NULL,
    gender_id INTEGER NOT NULL,
    nationality_id INTEGER NOT NULL,
    workforce_count BIGINT NOT NULL,
    unit TEXT NOT NULL,
    source_file TEXT NOT NULL,
    source_sha256 TEXT NOT NULL,

    CONSTRAINT pk_private_workforce_region
        PRIMARY KEY (
            year,
            region_id,
            category_id,
            gender_id,
            nationality_id
        ),

    CONSTRAINT fk_private_workforce_region_year
        FOREIGN KEY (year)
        REFERENCES core.dim_year (year),

    CONSTRAINT fk_private_workforce_region_region
        FOREIGN KEY (region_id)
        REFERENCES core.dim_region (region_id),

    CONSTRAINT fk_private_workforce_region_category
        FOREIGN KEY (category_id)
        REFERENCES core.dim_workforce_category (category_id),

    CONSTRAINT fk_private_workforce_region_gender
        FOREIGN KEY (gender_id)
        REFERENCES core.dim_gender (gender_id),

    CONSTRAINT fk_private_workforce_region_nationality
        FOREIGN KEY (nationality_id)
        REFERENCES core.dim_nationality (nationality_id),

    CONSTRAINT chk_private_workforce_region_count
        CHECK (workforce_count >= 0),

    CONSTRAINT chk_private_workforce_region_unit
        CHECK (unit = 'count'),

    CONSTRAINT chk_private_workforce_region_provenance
        CHECK (
            BTRIM(source_file) <> ''
            AND source_file = BTRIM(source_file)
            AND source_sha256 ~ '^[0-9a-fA-F]{64}$'
        )
);
