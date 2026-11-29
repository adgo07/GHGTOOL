from __future__ import annotations

from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QTreeWidget, QTreeWidgetItem, QWidget
from shiboken6 import isValid


def dispose_test_widget(widget: QWidget) -> None:
    """Destroy an owned fixture after its original close/exit checks.

    Closing hides a QWidget; it does not release its children or popups.
    Dispatch requested DeferredDelete events after assertions have completed.
    Other live windows are never scheduled for deletion, and no product/layout
    refresh is forced. This also finishes earlier explicit deleteLater calls.
    """
    if not isValid(widget):
        return
    name = widget.objectName()
    widget.deleteLater()
    QCoreApplication.sendPostedEvents(widget, QEvent.Type.DeferredDelete)
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    if isValid(widget):
        raise AssertionError(f"测试夹具未完成销毁：{name}")


def tree_items(tree: QTreeWidget) -> list[QTreeWidgetItem]:
    items: list[QTreeWidgetItem] = []

    def visit(parent: QTreeWidgetItem | None) -> None:
        count = tree.topLevelItemCount() if parent is None else parent.childCount()
        for index in range(count):
            item = tree.topLevelItem(index) if parent is None else parent.child(index)
            items.append(item)
            visit(item)

    visit(None)
    return items


def tree_texts(tree: QTreeWidget) -> list[str]:
    return [item.text(0) for item in tree_items(tree)]


def desktop_standard_context():
    """Supply presentation dependencies to tests that exercise a standalone page."""
    from apps.carbon_accounting_desktop.standard_presentations import desktop_standard_presentations
    from packages.application.standard_profiles import default_standard_registry

    registry = default_standard_registry()
    return {"standard_registry": registry, "standard_presentations": desktop_standard_presentations(registry)}


def desktop_excel_page(*, catalog_service=None, record_repository=None, calculation_use_case=None, **kwargs):
    from packages.application.catalog_queries import CatalogQueryService
    from packages.application.formal_accounting import resolve_formal_record_repository
    from packages.application.standard_profiles import CARBON_MATERIAL_IDENTITY, standard_registry_for_profile
    from packages.application.standard_registry import StandardRuntime
    from apps.carbon_accounting_desktop.standard_presentations import desktop_standard_presentations
    from packages.ui.view_models import AppRoute

    catalog = catalog_service or CatalogQueryService.empty()
    records = resolve_formal_record_repository(calculation_use_case, record_repository)
    registry = standard_registry_for_profile("carbon-material")
    runtime = StandardRuntime(catalog, records, calculation_use_case, registry=registry)
    standard_id, version = CARBON_MATERIAL_IDENTITY
    factory = desktop_standard_presentations(registry)[CARBON_MATERIAL_IDENTITY].excel_page
    return factory(
        runtime, standard_id, standard_version=version, route=AppRoute.EXCEL_IMPORT,
        catalog_service=catalog, record_repository=records, calculation_use_case=calculation_use_case, **kwargs,
    )
