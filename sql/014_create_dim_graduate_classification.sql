CREATE TABLE core.dim_graduate_classification (
    classification_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    classification_name TEXT NOT NULL,
    classification_level TEXT NOT NULL,

    CONSTRAINT uq_graduate_classification
        UNIQUE (classification_name, classification_level),

    CONSTRAINT chk_graduate_classification_name_valid
        CHECK (
            classification_name = BTRIM(classification_name)
            AND classification_name <> ''
        ),

    CONSTRAINT chk_graduate_classification_level_valid
        CHECK (
            classification_level IN ('specialty_group', 'program')
        )
);
