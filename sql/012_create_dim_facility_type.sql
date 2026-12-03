CREATE TABLE core.dim_facility_type (
    facility_type_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    facility_type_name TEXT NOT NULL UNIQUE,

    CONSTRAINT chk_facility_type_name_valid
        CHECK (
            facility_type_name = BTRIM(facility_type_name)
            AND facility_type_name <> ''
            AND LOWER(facility_type_name) <> 'total'
        )
);
