CREATE TABLE core.dim_gender (
    gender_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    gender_name TEXT NOT NULL UNIQUE,

    CONSTRAINT chk_gender_name_valid
        CHECK (
            gender_name = BTRIM(gender_name)
            AND gender_name IN ('Male', 'Female', 'Undefined')
        )
);