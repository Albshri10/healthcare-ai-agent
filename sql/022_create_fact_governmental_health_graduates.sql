CREATE TABLE core.fact_governmental_health_graduates (
    year INTEGER NOT NULL,
    classification_id INTEGER NOT NULL,
    institution_id INTEGER NOT NULL,
    gender_id INTEGER NOT NULL,
    nationality_id INTEGER NOT NULL,
    graduate_count BIGINT NOT NULL,
    unit TEXT NOT NULL,
    source_file TEXT NOT NULL,
    source_sha256 TEXT NOT NULL,

    CONSTRAINT pk_fact_governmental_health_graduates
        PRIMARY KEY (
            year,
            classification_id,
            institution_id,
            gender_id,
            nationality_id
        ),

    CONSTRAINT fk_gov_graduates_year
        FOREIGN KEY (year)
        REFERENCES core.dim_year (year),

    CONSTRAINT fk_gov_graduates_classification
        FOREIGN KEY (classification_id)
        REFERENCES core.dim_graduate_classification (classification_id),

    CONSTRAINT fk_gov_graduates_institution
        FOREIGN KEY (institution_id)
        REFERENCES core.dim_health_education_institution (institution_id),

    CONSTRAINT fk_gov_graduates_gender
        FOREIGN KEY (gender_id)
        REFERENCES core.dim_gender (gender_id),

    CONSTRAINT fk_gov_graduates_nationality
        FOREIGN KEY (nationality_id)
        REFERENCES core.dim_nationality (nationality_id),

    CONSTRAINT chk_gov_graduates_count
        CHECK (graduate_count >= 0),

    CONSTRAINT chk_gov_graduates_unit
        CHECK (
            unit = BTRIM(unit)
            AND unit <> ''
        ),

    CONSTRAINT chk_gov_graduates_source
        CHECK (
            source_file = BTRIM(source_file)
            AND source_file <> ''
            AND source_sha256 ~ '^[0-9a-f]{64}$'
        )
);
