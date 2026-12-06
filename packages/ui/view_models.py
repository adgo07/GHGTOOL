"""Platform-neutral view models used by the desktop presentation layer."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class AppRoute(str, Enum):
    """The stable route identifiers used by the desktop presentation layer."""

    HOME = "home"
    STANDARDS = "standards"
    NEW_ACCOUNTING = "new_accounting"
    EXCEL_IMPORT = "excel_import"
    RECORDS = "records"
    FACTORS = "factors"
    SETTINGS = "settings"


@dataclass(frozen=True, slots=True)
class NavigationItemViewModel:
    route: AppRoute
    label: str
    icon_name: str
    reserved: bool = False


@dataclass(frozen=True, slots=True)
class RecentRecordViewModel:
    company_name: str
    period: str
    standard: str
    emissions: str
    status: str


@dataclass(frozen=True, slots=True)
class RecentStandardViewModel:
    standard_id: str
    title: str


@dataclass(frozen=True, slots=True)
class ShellViewModel:
    product_name: str
    home_title: str
    navigation: tuple[NavigationItemViewModel, ...]
    recent_records: tuple[RecentRecordViewModel, ...] = ()
    recent_standards: tuple[RecentStandardViewModel, ...] = ()
    primary_action_label: str = "＋ 新建核算"
    standards_action_label: str = "查看标准库"
    excel_action_label: str = "表格导入"
    application_name: str = ""
    core_version: str = ""
    release_version: str = ""

    def __post_init__(self) -> None:
        routes = tuple(item.route for item in self.navigation)
        if len(routes) != len(AppRoute) or set(routes) != set(AppRoute):
            raise ValueError("navigation must contain each of the seven public routes exactly once")
