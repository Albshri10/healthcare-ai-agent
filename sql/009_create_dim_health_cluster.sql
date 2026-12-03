CREATE TABLE core.dim_health_cluster (
    health_cluster_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    health_cluster_name TEXT NOT NULL UNIQUE,

    CONSTRAINT chk_health_cluster_name_valid
        CHECK (
            health_cluster_name = BTRIM(health_cluster_name)
            AND health_cluster_name <> ''
            AND health_cluster_name NOT IN ('Total', 'MOH Indicator')
        )
);