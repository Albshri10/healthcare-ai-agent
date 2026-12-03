CREATE TABLE core.dim_region (
    region_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    region_name TEXT NOT NULL UNIQUE,

    CONSTRAINT chk_region_name_valid
        CHECK (
            region_name = BTRIM(region_name)
            AND region_name <> ''
            AND LOWER(region_name) <> 'total'
        )
);