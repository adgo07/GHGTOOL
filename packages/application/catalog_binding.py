"""Shared catalog identity checks for source-backed factor bindings."""

from __future__ import annotations

from packages.core.models import ReviewStatus
from packages.standards.catalog import (
    FactorCatalogRecord,
    ReferenceDataAssetCatalogRecord,
    ReferenceDataBindingCatalogRecord,
    SourceCatalogRecord,
    SourceTableCatalogRecord,
)


VERIFIED_CATALOG_REVIEWS = frozenset({ReviewStatus.VERIFIED, ReviewStatus.VERIFIED_WITH_INTERPRETATION})


def binding_matches_catalog(
    binding: ReferenceDataBindingCatalogRecord,
    factor: FactorCatalogRecord | None,
    asset: ReferenceDataAssetCatalogRecord | None,
    table: SourceTableCatalogRecord | None,
    source: SourceCatalogRecord | None,
    *,
    standard_id: str,
) -> bool:
    """Check matching identities, adopted values and the binding's source review."""
    return (
        factor is not None
        and asset is not None
        and table is not None
        and source is not None
        and binding.review_status in VERIFIED_CATALOG_REVIEWS
        and factor.review_status in VERIFIED_CATALOG_REVIEWS
        and source.review_status in VERIFIED_CATALOG_REVIEWS
        and table.source_id == factor.source_id
        and binding.factor_year == factor.factor_year
        and factor.parameter_id == asset.parameter_id
        and factor.subject_id == asset.subject_id
        and factor.normalized_value == asset.normalized_value
        and factor.normalized_unit == asset.normalized_unit
        and all(not ids or standard_id in ids for ids in (binding.applicable_standard_ids, factor.applicable_standard_ids))
    )
