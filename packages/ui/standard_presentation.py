"""Desktop presentation contributions keyed by standard and version."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from .view_models import AppRoute


STANDARD_TESTING_LABEL = "测试"


def _new_accounting(_workspace) -> AppRoute:
    return AppRoute.NEW_ACCOUNTING


@dataclass(frozen=True, slots=True)
class StandardPresentation:
    accounting_page: Callable
    excel_page: Callable | None = None
    record_view: Callable | None = None
    project_route: Callable = _new_accounting
    trial_formulas: Callable | None = None
    requirements: tuple[str, ...] = ()
    testing: bool = False
    project_label: Callable | None = None

    def display_title(self, title: str) -> str:
        return f"{title}（{STANDARD_TESTING_LABEL}）" if self.testing else title

    def page_factory(self, route: AppRoute) -> Callable | None:
        if route is AppRoute.NEW_ACCOUNTING:
            return self.accounting_page
        if route is AppRoute.EXCEL_IMPORT:
            return self.excel_page
        return None

    def page_cache_route(self, route: AppRoute) -> AppRoute:
        if route is AppRoute.EXCEL_IMPORT and self.excel_page is self.accounting_page:
            return AppRoute.NEW_ACCOUNTING
        return route


StandardPresentations = Mapping[tuple[str, str], StandardPresentation]
