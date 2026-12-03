CREATE TABLE core.dim_hospital_service_indicator (
    indicator_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    indicator_code TEXT NOT NULL UNIQUE,
    indicator_name TEXT NOT NULL,
    indicator_unit TEXT NOT NULL,

    CONSTRAINT chk_indicator_code_valid
        CHECK (
            indicator_code = BTRIM(indicator_code)
            AND indicator_code <> ''
        ),

    CONSTRAINT chk_indicator_name_valid
        CHECK (
            indicator_name = BTRIM(indicator_name)
            AND indicator_name <> ''
        ),

    CONSTRAINT chk_indicator_unit_valid
        CHECK (
            indicator_unit IN (
                'percent',
                'days',
                'turnovers_per_bed_per_month'
            )
        )
);
