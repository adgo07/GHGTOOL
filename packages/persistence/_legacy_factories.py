"""Lazy compatibility wiring for standalone repository and query callers."""


def legacy_project_codec(standard_registry):
    from packages.application.project_payload_codec import ProjectPayloadCodec

    return ProjectPayloadCodec(standard_registry)


def legacy_catalog_query_service(repository, standard_registry):
    from packages.application.catalog_queries import CatalogQueryService

    return CatalogQueryService(repository, standard_registry=standard_registry)
