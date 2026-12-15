"""Compatibility entry point for secondary healthcare KPIs.

Implementations live in the domain-specific secondary package.
"""

import numpy as np
import pandas as pd

from src.analytics.metrics import calculate_percentage

from src.analytics.secondary.validation import (
    _validate_secondary_table,
)

from src.analytics.secondary.hospital_flow import (
    _validate_moh_flow_data,
    validate_moh_admissions_data,
    _calculate_moh_flow_annual_kpis,
    calculate_moh_admissions_annual_kpis,
    _calculate_moh_flow_cluster_kpis,
    calculate_moh_admissions_cluster_kpis,
    _calculate_moh_flow_demographic_kpis,
    calculate_moh_admissions_gender_kpis,
    calculate_moh_admissions_nationality_kpis,
    validate_moh_discharges_data,
    calculate_moh_discharges_annual_kpis,
    calculate_moh_discharges_cluster_kpis,
    calculate_moh_discharges_gender_kpis,
    calculate_moh_discharges_nationality_kpis,
)

from src.analytics.secondary.hospital_services import (
    MOH_SERVICE_INDICATOR_METADATA,
    _validate_moh_service_indicator_data,
    validate_moh_service_indicators_data,
    calculate_moh_service_indicator_comparison_kpis,
    calculate_moh_service_indicator_reference_kpis,
    calculate_moh_service_indicator_summary_kpis,
)

from src.analytics.secondary.governmental_graduates import (
    GOVERNMENTAL_GRADUATE_SPECIALTY_GROUPS,
    GOVERNMENTAL_INSTITUTION_ALIASES,
    _validate_governmental_health_graduates_data,
    validate_governmental_health_graduates_data,
    calculate_governmental_graduates_annual_kpis,
    calculate_governmental_graduates_institution_kpis,
    calculate_governmental_graduates_specialty_kpis,
    _calculate_governmental_graduate_demographic_kpis,
    calculate_governmental_graduates_gender_kpis,
    calculate_governmental_graduates_nationality_kpis,
    calculate_governmental_graduates_joint_demographic_kpis,
)

from src.analytics.secondary.private_graduates import (
    _validate_private_health_graduates_data,
    validate_private_health_graduates_data,
    calculate_private_graduates_annual_kpis,
    calculate_private_graduates_institution_kpis,
    calculate_private_graduates_program_kpis,
    calculate_private_graduates_demographic_kpis,
)

from src.analytics.secondary.private_workforce import (
    PRIVATE_WORKFORCE_CATEGORIES,
    PRIVATE_WORKFORCE_FACILITY_TYPES,
    _validate_private_workforce_data,
    validate_private_workforce_data,
    calculate_private_workforce_annual_kpis,
    _calculate_private_workforce_distribution_kpis,
    calculate_private_workforce_region_kpis,
    calculate_private_workforce_facility_kpis,
    calculate_private_workforce_category_kpis,
    calculate_private_workforce_demographic_kpis,
)

from src.analytics.secondary.lineage import (
    _graduate_source_records,
)
