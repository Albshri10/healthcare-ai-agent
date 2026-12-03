CREATE TABLE core.dim_health_education_institution (
    institution_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    institution_name TEXT NOT NULL,
    institution_sector TEXT NOT NULL,

    CONSTRAINT uq_health_education_institution
        UNIQUE (institution_name, institution_sector),

    CONSTRAINT chk_education_institution_name_valid
        CHECK (
            institution_name = BTRIM(institution_name)
            AND institution_name <> ''
        ),

    CONSTRAINT chk_education_institution_sector_valid
        CHECK (
            institution_sector IN ('Governmental', 'Private')
        )
);
