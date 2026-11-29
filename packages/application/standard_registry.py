"""Local composition of versioned standard services and offline capabilities."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from enum import Enum
from typing import Any

from .formal_accounting import FormalAccountingUseCase, PreviewAccountingUseCase


class OfflineEdition(str, Enum):
    DESKTOP_FULL = "DESKTOP_FULL"
    MOBILE_LITE = "MOBILE_LITE"
    MINI_LITE = "MINI_LITE"


class OfflineCapability(str, Enum):
    LOCAL_DRAFT = "LOCAL_DRAFT"
    # A versioned business payload in the local project format.
    DRAFT = "DRAFT"
    PREVIEW = "PREVIEW"
    FORMAL = "FORMAL"
    EXCEL = "EXCEL"
    REPORT = "REPORT"


_DESKTOP_CAPABILITIES = frozenset({
    OfflineCapability.PREVIEW,
    OfflineCapability.FORMAL,
    OfflineCapability.EXCEL,
    OfflineCapability.REPORT,
})
DESKTOP_PROJECT_CAPABILITIES = _DESKTOP_CAPABILITIES | {OfflineCapability.LOCAL_DRAFT}


@dataclass(frozen=True)
class StandardImplementation:
    standard_id: str
    version: str
    title: str
    editor_key: str
    calculator_factory: Callable[[Any], Any]
    excel_factory: Callable[[Any, Any], Any] | None = None
    reference_providers: tuple[tuple[str, Callable], ...] = ()
    report_factory: Callable | None = None
    accepts_input: Callable[[object], bool] | None = None
    input_codec_factory: Callable | None = None
    preview_factory: Callable = PreviewAccountingUseCase
    formal_factory: Callable = FormalAccountingUseCase
    draft_versions: tuple[int, ...] = ()
    offline_capabilities: tuple[tuple[OfflineEdition, frozenset[OfflineCapability]], ...] = (
        (OfflineEdition.DESKTOP_FULL, _DESKTOP_CAPABILITIES),
    )

    @property
    def identity(self) -> tuple[str, str]:
        return self.standard_id, self.version

    def supports(self, edition: OfflineEdition, capability: OfflineCapability) -> bool:
        if capability is OfflineCapability.EXCEL and self.excel_factory is None:
            return False
        if capability is OfflineCapability.REPORT and self.report_factory is None:
            return False
        if capability is OfflineCapability.DRAFT and not self.draft_versions:
            return False
        return any(candidate is edition and capability in allowed for candidate, allowed in self.offline_capabilities)


class StandardRegistry:
    def __init__(
        self,
        implementations: Iterable[StandardImplementation],
        *,
        preferred_identity: tuple[str, str] | None = None,
    ):
        self._items: dict[tuple[str, str], StandardImplementation] = {}
        for item in implementations:
            if not item.standard_id or not item.version or item.identity in self._items:
                raise ValueError("标准与版本不能为空，且不得重复登记。")
            self._items[item.identity] = item
        if preferred_identity is not None and preferred_identity not in self._items:
            raise ValueError("默认核算标准及版本必须已登记。")
        self.preferred_identity = preferred_identity

    def require(self, standard_id: str, version: str | None = None) -> StandardImplementation:
        if type(standard_id) is not str or (version is not None and type(version) is not str):
            raise ValueError("标准与版本必须使用有效的文本标识。")
        if version is not None and (item := self._items.get((standard_id, version))) is not None:
            return item
        if version is None:
            matches = [item for item in self._items.values() if item.standard_id == standard_id]
            if len(matches) == 1:
                return matches[0]
            if matches:
                raise ValueError("请明确选择核算标准版本。")
        raise ValueError("此标准或版本尚未开放正式核算。")

    def supports(self, standard_id: str, version: str | None = None) -> bool:
        try:
            self.require(standard_id, version)
        except ValueError:
            return False
        return True

    @property
    def implementations(self) -> tuple[StandardImplementation, ...]:
        return tuple(self._items.values())

    @property
    def default_implementation(self) -> StandardImplementation:
        if self.preferred_identity is not None:
            return self._items[self.preferred_identity]
        if len(self._items) != 1:
            raise ValueError("请明确选择核算标准及版本。")
        return next(iter(self._items.values()))

    @property
    def default_standard_id(self) -> str:
        return self.default_implementation.standard_id

    def reference_view(self, table, source_label):
        selected = None
        for item in self._items.values():
            for provider_id, provider in item.reference_providers:
                if provider_id != table.provider_id:
                    continue
                if selected is not None and selected is not provider:
                    raise ValueError("该参考资料对应多个实现，请核对标准资料配置。")
                selected = provider
        return selected(table, source_label) if selected is not None else None


def default_standard_registry() -> StandardRegistry:
    """Compatibility entry point for callers of the longstanding default composition."""
    from .standard_profiles import default_standard_registry as compose
    return compose()


class StandardRuntime:
    """Compose services for one local host, with no Office dependency at import."""

    def __init__(
        self,
        catalog,
        record_repository=None,
        calculation_use_case=None,
        registry: StandardRegistry | None = None,
        *,
        edition: OfflineEdition = OfflineEdition.DESKTOP_FULL,
        injected_standard: tuple[str, str] | None = None,
    ):
        self.catalog = catalog
        self.records = record_repository
        self.registry = registry if registry is not None else default_standard_registry()
        self.edition = edition
        self._services = {}
        if calculation_use_case is not None:
            selected = self.registry.require(*injected_standard) if injected_standard is not None else self.registry.default_implementation
            self._injected_standard = selected.identity
        else:
            self._injected_standard = None
        self._injected_use_case = calculation_use_case

    def supports(self, standard_id: str, version: str, capability: OfflineCapability) -> bool:
        try:
            implementation = self.registry.require(standard_id, version)
        except ValueError:
            return False
        return implementation.supports(self.edition, capability)

    def services(self, standard_id: str, version: str | None = None):
        implementation = self.registry.require(standard_id, version)
        key = implementation.identity
        if key not in self._services:
            can_formal = implementation.supports(self.edition, OfflineCapability.FORMAL)
            can_preview = implementation.supports(self.edition, OfflineCapability.PREVIEW)
            if not (can_formal or can_preview):
                return None, None, None
            formal = self._injected_use_case if key == self._injected_standard else None
            calculator = formal.calculator if formal is not None else implementation.calculator_factory(self.catalog)
            if not can_formal:
                formal = None
            elif formal is None and callable(getattr(self.records, "create_with_details", None)):
                formal = implementation.formal_factory(calculator, self.records, standard_identity=key)
            preview = (
                implementation.preview_factory(calculator)
                if can_preview else None
            )
            self._services[key] = calculator, formal, preview
        return self._services[key]

    def excel(self, standard_id: str, version: str | None = None):
        implementation = self.registry.require(standard_id, version)
        if not implementation.supports(self.edition, OfflineCapability.EXCEL):
            raise ValueError("当前客户端无此标准的表格导入能力。")
        preview = self.services(*implementation.identity)[2]
        if preview is None:
            raise ValueError("当前客户端无此标准的预览能力。")
        return implementation.excel_factory(self.catalog, preview)

    def report(self, standard_id: str, version: str, *args, **kwargs):
        implementation = self.registry.require(standard_id, version)
        if not implementation.supports(self.edition, OfflineCapability.REPORT):
            raise ValueError("当前客户端无此标准的报告能力。")
        return implementation.report_factory(*args, **kwargs)
