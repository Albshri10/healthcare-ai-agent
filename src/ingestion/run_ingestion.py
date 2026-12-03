
from src.ingestion.load_years import (
    collect_years,
    load_years_to_db,
)
from src.ingestion.load_sectors import (
    collect_sectors,
    load_sectors_to_db,
)
from src.ingestion.load_workforce_categories import (
    collect_workforce_categories,
    load_workforce_categories_to_db,
)
from src.ingestion.load_nationalities import (
    collect_nationalities,
    load_nationalities_to_db,
)
from src.ingestion.load_genders import (
    collect_genders,
    load_genders_to_db,
)
from src.ingestion.load_regions import (
    collect_regions,
    load_regions_to_db,
)
from src.ingestion.load_facility_types import (
    collect_facility_types,
    load_facility_types_to_db,
)
from src.ingestion.load_health_education_institutions import (
    collect_health_education_institutions,
    load_health_education_institutions_to_db,
)
from src.ingestion.load_graduate_classifications import (
    collect_graduate_classifications,
    load_graduate_classifications_to_db,
)
from src.ingestion.load_governmental_health_graduates import (
    collect_governmental_health_graduates,
    load_governmental_health_graduates_to_db,
)
from src.ingestion.load_private_health_graduates import (
    collect_private_health_graduates,
    load_private_health_graduates_to_db,
)
from src.ingestion.load_private_workforce_by_facility import (
    collect_private_workforce_by_facility,
    load_private_workforce_by_facility_to_db,
)
from src.ingestion.load_private_workforce_by_region import (
    collect_private_workforce_by_region,
    load_private_workforce_by_region_to_db,
)
from src.ingestion.load_inpatients_by_sector import (
    collect_inpatients_by_sector,
    load_inpatients_to_db,
)
from src.ingestion.load_inpatients_total import (
    collect_inpatients_total,
    load_inpatients_total_to_db,
)
from src.ingestion.load_inpatients_admission_rate import (
    collect_inpatients_admission_rate,
    load_inpatients_admission_rate_to_db,
)
from src.ingestion.load_workforce_detail import (
    collect_workforce_detail,
    load_workforce_detail_to_db,
)


from src.ingestion.load_health_clusters import (
    collect_health_clusters,
    load_health_clusters_to_db,
)
from src.ingestion.load_hospital_service_indicators import (
    collect_hospital_service_indicators,
    load_hospital_service_indicators_to_db,
)
from src.ingestion.load_moh_admissions_by_gender import (
    collect_moh_admissions_by_gender,
    load_moh_admissions_by_gender_to_db,
)
from src.ingestion.load_moh_admissions_by_nationality import (
    collect_moh_admissions_by_nationality,
    load_moh_admissions_by_nationality_to_db,
)
from src.ingestion.load_moh_discharges_by_gender import (
    collect_moh_discharges_by_gender,
    load_moh_discharges_by_gender_to_db,
)
from src.ingestion.load_moh_discharges_by_nationality import (
    collect_moh_discharges_by_nationality,
    load_moh_discharges_by_nationality_to_db,
)
from src.ingestion.load_moh_service_indicators_by_cluster import (
    collect_moh_service_indicators_by_cluster,
    load_moh_service_indicators_by_cluster_to_db,
)
from src.ingestion.load_moh_service_indicators_reference import (
    collect_moh_service_indicators_reference,
    load_moh_service_indicators_reference_to_db,
)


def run_ingestion():
    validators = [
        ("Years", collect_years),
        ("Sectors", collect_sectors),
        ("Workforce categories", collect_workforce_categories),
        ("Nationalities", collect_nationalities),
        ("Genders", collect_genders),
        ("Regions", collect_regions),
        ("Facility types", collect_facility_types),
        ("Health education institutions", collect_health_education_institutions),
        ("Graduate classifications", collect_graduate_classifications),
        ("Health clusters", collect_health_clusters),
        ("Hospital service indicators", collect_hospital_service_indicators),
        ("Governmental health graduates", collect_governmental_health_graduates),
        ("Private health graduates", collect_private_health_graduates),
        ("Private workforce by facility", collect_private_workforce_by_facility),
        ("Private workforce by region", collect_private_workforce_by_region),
        ("Inpatients by sector", collect_inpatients_by_sector),
        ("Inpatients total", collect_inpatients_total),
        ("Admission rates", collect_inpatients_admission_rate),
        ("Workforce detail", collect_workforce_detail),
        ("MoH admissions by gender", collect_moh_admissions_by_gender),
        ("MoH admissions by nationality", collect_moh_admissions_by_nationality),
        ("MoH discharges by gender", collect_moh_discharges_by_gender),
        ("MoH discharges by nationality", collect_moh_discharges_by_nationality),
        ("MoH service indicators by cluster", collect_moh_service_indicators_by_cluster),
        ("MoH service indicators reference", collect_moh_service_indicators_reference),
    ]

    loaders = [
        ("Years", load_years_to_db),
        ("Sectors", load_sectors_to_db),
        ("Workforce categories", load_workforce_categories_to_db),
        ("Nationalities", load_nationalities_to_db),
        ("Genders", load_genders_to_db),
        ("Regions", load_regions_to_db),
        ("Facility types", load_facility_types_to_db),
        ("Health education institutions", load_health_education_institutions_to_db),
        ("Graduate classifications", load_graduate_classifications_to_db),
        ("Health clusters", load_health_clusters_to_db),
        ("Hospital service indicators", load_hospital_service_indicators_to_db),
        ("Governmental health graduates", load_governmental_health_graduates_to_db),
        ("Private health graduates", load_private_health_graduates_to_db),
        ("Private workforce by facility", load_private_workforce_by_facility_to_db),
        ("Private workforce by region", load_private_workforce_by_region_to_db),
        ("Inpatients by sector", load_inpatients_to_db),
        ("Inpatients total", load_inpatients_total_to_db),
        ("Admission rates", load_inpatients_admission_rate_to_db),
        ("Workforce detail", load_workforce_detail_to_db),
        ("MoH admissions by gender", load_moh_admissions_by_gender_to_db),
        ("MoH admissions by nationality", load_moh_admissions_by_nationality_to_db),
        ("MoH discharges by gender", load_moh_discharges_by_gender_to_db),
        ("MoH discharges by nationality", load_moh_discharges_by_nationality_to_db),
        ("MoH service indicators by cluster", load_moh_service_indicators_by_cluster_to_db),
        ("MoH service indicators reference", load_moh_service_indicators_reference_to_db),
    ]

    print("Step 1: Validating processed data...")

    for name, validator in validators:
        records = validator()
        print(f"  {name}: {len(records)} validated")

    print("\nStep 2: Loading data into PostgreSQL...")

    for name, loader in loaders:
        result = loader()

        count = (
            len(result)
            if isinstance(result, list)
            else result
        )

        print(f"  {name}: {count} processed")

    print("\nIngestion completed successfully.")


if __name__ == "__main__":
    run_ingestion()