CREATE TABLE IF NOT EXISTS core.fact_private_health_graduates (
    year INTEGER NOT NULL,
    institution_id INTEGER NOT NULL,
    institution_block_row INTEGER NOT NULL,
    source_row INTEGER NOT NULL,
    program TEXT NOT NULL,
    college_heading TEXT NOT NULL,
    gender_id INTEGER NOT NULL,
    nationality_id INTEGER NOT NULL,
    graduate_count BIGINT NOT NULL,
    unit TEXT NOT NULL,
    source_file TEXT NOT NULL,
    source_sha256 TEXT NOT NULL,

    CONSTRAINT pk_private_health_graduates
        PRIMARY KEY (
            year,
            institution_block_row,
            source_row,
            gender_id,
            nationality_id
        ),

    CONSTRAINT fk_private_graduates_year
        FOREIGN KEY (year)
        REFERENCES core.dim_year (year),

    CONSTRAINT fk_private_graduates_institution
        FOREIGN KEY (institution_id)
        REFERENCES core.dim_health_education_institution (institution_id),

    CONSTRAINT fk_private_graduates_gender
        FOREIGN KEY (gender_id)
        REFERENCES core.dim_gender (gender_id),

    CONSTRAINT fk_private_graduates_nationality
        FOREIGN KEY (nationality_id)
        REFERENCES core.dim_nationality (nationality_id),

    CONSTRAINT chk_private_graduates_count
        CHECK (graduate_count >= 0),

    CONSTRAINT chk_private_graduates_unit
        CHECK (unit = 'count'),

    CONSTRAINT chk_private_graduates_source_rows
        CHECK (institution_block_row > 0 AND source_row > 0)
);
