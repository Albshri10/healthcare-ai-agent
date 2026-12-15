"""Central orchestration engine for healthcare analytical KPIs."""

import pandas as pd

from src.analytics import primary_kpis as primary
from src.analytics.secondary import (
    governmental_graduates,
    hospital_flow,
    hospital_services,
    private_graduates,
    private_workforce,
)
from src.analytics import advanced_kpis as advanced
from src.analytics.queries import load_all_data


def calculate_primary_kpis(
    datasets: dict[str, pd.DataFrame]
) -> dict[str, pd.DataFrame]:
    """Validate each primary domain once and calculate all its outputs."""

    primary.validate_inpatients_data(datasets)
    outputs = {
        "inpatients_annual": primary._calculate_inpatients_annual_kpis_from_validated(datasets),
        "inpatients_sector": primary._calculate_inpatients_sector_kpis_from_validated(datasets),
        "inpatients_cagr": primary._calculate_inpatients_cagr_kpis_from_validated(datasets),
    }

    primary.validate_phc_workforce_data(datasets)
    outputs.update({
        "phc_workforce_annual": primary._calculate_phc_workforce_annual_kpis_from_validated(datasets),
        "phc_workforce_nationality": primary._calculate_phc_workforce_nationality_kpis_from_validated(datasets),
        "phc_workforce_category": primary._calculate_phc_workforce_category_kpis_from_validated(datasets),
        "phc_workforce_cagr": primary._calculate_phc_workforce_cagr_kpis_from_validated(datasets),
    })
    return outputs


def calculate_secondary_kpis(
    datasets: dict[str, pd.DataFrame]
) -> dict[str, pd.DataFrame]:
    """Reuse validated domain inputs within this invocation only."""

    outputs = {}
    flows = {}

    for flow in ("admissions", "discharges"):
        validated = hospital_flow._validate_moh_flow_data(datasets, flow)
        flows[flow] = validated
        outputs[f"moh_{flow}_annual"] = (
            hospital_flow._calculate_moh_flow_annual_kpis_from_validated(*validated, flow)
        )
        outputs[f"moh_{flow}_cluster"] = (
            hospital_flow._calculate_moh_flow_cluster_kpis_from_validated(*validated, flow)
        )

    cluster, reference = hospital_services._validate_moh_service_indicator_data(datasets)
    comparison = hospital_services._calculate_moh_service_indicator_comparison_kpis_from_validated(
        cluster, reference
    )
    outputs.update({
        "moh_service_indicator_comparison": comparison,
        "moh_service_indicator_reference": hospital_services._calculate_moh_service_indicator_reference_kpis_from_validated(reference),
        "moh_service_indicator_summary": hospital_services._calculate_moh_service_indicator_summary_kpis_from_validated(comparison),
    })

    government = governmental_graduates._validate_governmental_health_graduates_data(datasets)
    outputs.update({
        "governmental_graduates_annual": governmental_graduates._calculate_governmental_graduates_annual_kpis_from_validated(government),
        "governmental_graduates_institution": governmental_graduates._calculate_governmental_graduates_institution_kpis_from_validated(government),
        "governmental_graduates_specialty": governmental_graduates._calculate_governmental_graduates_specialty_kpis_from_validated(government),
    })

    private = private_graduates._validate_private_health_graduates_data(datasets)
    outputs.update({
        "private_graduates_annual": private_graduates._calculate_private_graduates_annual_kpis_from_validated(private),
        "private_graduates_institution": private_graduates._calculate_private_graduates_institution_kpis_from_validated(private),
        "private_graduates_program": private_graduates._calculate_private_graduates_program_kpis_from_validated(private),
    })

    workforce = private_workforce._validate_private_workforce_data(datasets)
    outputs["private_workforce_annual"] = (
        private_workforce._calculate_private_workforce_annual_kpis_from_validated(*workforce)
    )
    for perspective in ("region", "facility", "category"):
        outputs[f"private_workforce_{perspective}"] = (
            private_workforce._calculate_private_workforce_distribution_kpis_from_validated(*workforce, perspective)
        )

    # Preserve the original output order and public output keys.
    for flow, validated in flows.items():
        for dimension in ("gender", "nationality"):
            for level in ("annual", "cluster"):
                outputs[f"moh_{flow}_{dimension}_{level}"] = (
                    hospital_flow._calculate_moh_flow_demographic_kpis_from_validated(
                        *validated, flow, dimension, level
                    )
                )

    dimensions = {
        "gender": ("gender_name",),
        "nationality": ("nationality_name",),
        "joint": ("gender_name", "nationality_name"),
    }
    for dimension, columns in dimensions.items():
        for level in ("annual", "specialty"):
            outputs[f"governmental_graduates_{dimension}_{level}"] = (
                governmental_graduates._calculate_governmental_graduate_demographic_kpis_from_validated(
                    government, columns, level
                )
            )

    for dimension in dimensions:
        for level in ("annual", "program"):
            outputs[f"private_graduates_{dimension}_{level}"] = (
                private_graduates._calculate_private_graduates_demographic_kpis_from_validated(
                    private, dimension, level
                )
            )

    for dimension in dimensions:
        for level in ("annual", "region", "facility", "category"):
            outputs[f"private_workforce_{dimension}_{level}"] = (
                private_workforce._calculate_private_workforce_demographic_kpis_from_validated(
                    *workforce, dimension, level
                )
            )
    return outputs


def calculate_advanced_kpis(
    kpis: dict[str, dict[str, pd.DataFrame]]
) -> dict[str, pd.DataFrame]:
    """Calculate advanced metrics from existing KPI outputs."""

    calculators = {
        "healthcare_concentration":
            advanced.calculate_healthcare_concentration_kpis,
        "nationality_share_gap":
            advanced.calculate_nationality_share_gap_kpis,
        "hospital_flow_share_gap":
            advanced.calculate_hospital_flow_share_gap_kpis
    }

    return {
        name: calculate(kpis)
        for name, calculate in calculators.items()
    }


def run_all_kpis() -> dict[str, dict[str, pd.DataFrame]]:
    """Load healthcare datasets and execute all KPI calculations."""

    datasets = load_all_data()

    results = {
        "primary": calculate_primary_kpis(datasets["primary"]),
        "secondary": calculate_secondary_kpis(datasets["secondary"])
    }

    results["advanced"] = calculate_advanced_kpis(results)

    return results
