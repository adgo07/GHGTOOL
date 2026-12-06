"""Context-driven parameter selection and immutable snapshot creation for G05."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from enum import Enum

from .decimal_policy import DecimalPolicy, DecimalPolicyError
from .errors import DomainValidationError, IssueLevel, ValidationProblem
from .models import (
    AccountingPeriod,
    ElectricityAcquisitionMode,
    ElectricityAttribute,
    ElectricityProofStatus,
    ElectricityProofType,
    Factor,
    NationalFactorSnapshot,
    ParameterSelectionMethod,
    ParameterSnapshot,
    ParameterType,
    PeriodType,
    ReviewStatus,
    ValueType,
)
from .repositories import ParameterRepository
from .rules import (
    EffectiveRuleResolver,
    EffectiveRuleSet,
    ParameterSelectionPolicy,
    RuleContext,
    RuleDefinition,
)
from .parameter_resolution_models import (
    ElectricityConsumptionDetail,
    ElectricityDetailResolution,
    ElectricityResolutionRoute,
    FactorApplicability,
    FactorRelation,
    FactorRelationType,
    FactorSourceMode,
    NATIONAL_ELECTRICITY_EXCLUDING_MARKET_NONFOSSIL_PARAMETER_ID,
    NATIONAL_ELECTRICITY_PARAMETER_ID,
    NATIONAL_FOSSIL_ELECTRICITY_PARAMETER_ID,
    NONFOSSIL_ELECTRICITY_PARAMETER_ID,
    NONFOSSIL_ZERO_FACTOR_ID,
    OFFICIAL_ELECTRICITY_PARAMETER_IDS,
    PROVINCIAL_ELECTRICITY_PARAMETER_ID,
    ParameterResolution,
    ParameterResolutionContext,
    ParameterValueCategory,
    REGIONAL_ELECTRICITY_PARAMETER_ID,
    ReferenceBindingEvidence,
    ReferenceBindingResolution,
    ResolvedParameterValue,
    UserProvidedParameterValue,
    UserProvidedResolvedFactor,
    _require_id,
    accounting_local_date,
)


def _source_mode(factor: Factor) -> FactorSourceMode:
    return {
        ValueType.MEASURED: FactorSourceMode.MEASURED,
        ValueType.DERIVED: FactorSourceMode.CALCULATED,
        ValueType.SCIENTIFIC_REFERENCE: FactorSourceMode.REFERENCE,
        ValueType.STANDARD_DEFAULT: FactorSourceMode.STANDARD_DEFAULT,
        ValueType.STANDARD_SPECIFIED: FactorSourceMode.STANDARD_DEFAULT,
        ValueType.GOVERNMENT_PUBLISHED: FactorSourceMode.OFFICIAL_PUBLISHED,
        ValueType.SYSTEM_CONSTANT: FactorSourceMode.SYSTEM_CONSTANT,
        ValueType.HISTORICAL: FactorSourceMode.REFERENCE,
    }[factor.value_type]


def _is_historical(factor: Factor, context: ParameterResolutionContext) -> bool:
    if factor.value_type is ValueType.HISTORICAL or factor.review_status is ReviewStatus.DEPRECATED:
        return True
    period = context.accounting_period
    return bool(period and factor.valid_to and factor.valid_to < period.start)


def _is_nonfossil_context(context: ParameterResolutionContext) -> bool:
    return context.electricity_attribute is ElectricityAttribute.NONFOSSIL


def _is_self_consumed_fossil_context(context: ParameterResolutionContext) -> bool:
    return (
        context.electricity_acquisition_mode is ElectricityAcquisitionMode.SELF_CONSUMED
        and context.electricity_attribute is ElectricityAttribute.FOSSIL
    )


def _is_nonfossil_zero_factor(factor: Factor) -> bool:
    return (
        factor.factor_id == NONFOSSIL_ZERO_FACTOR_ID
        and factor.parameter_id == NONFOSSIL_ELECTRICITY_PARAMETER_ID
        and factor.value == 0
        and factor.value_type is ValueType.STANDARD_SPECIFIED
        and factor.source_id == "SRC-32151-34-2024"
    )


class ParameterResolver:
    """Resolve one parameter through effective rules and immutable candidates."""

    def __init__(
        self,
        repository: ParameterRepository,
        *,
        common_rules: Sequence[RuleDefinition] = (),
        industry_rules: Sequence[RuleDefinition] = (),
        applicability: Sequence[FactorApplicability] = (),
        required_applicability_parameter_ids: Sequence[str] = (),
        relations: Sequence[FactorRelation] = (),
        reference_bindings: Sequence[ReferenceBindingEvidence] | None = None,
        unverified_binding_factor_ids: Sequence[str] = (),
        rule_resolver: EffectiveRuleResolver | None = None,
    ) -> None:
        self._repository = repository
        self._common_rules = tuple(common_rules)
        self._industry_rules = tuple(industry_rules)
        self._applicability = {item.factor_id: item for item in applicability}
        self._required_applicability_parameter_ids = frozenset(
            _require_id(item, "required_applicability_parameter_id")
            for item in required_applicability_parameter_ids
        )
        self._reference_bindings = None if reference_bindings is None else tuple(reference_bindings)
        self._unverified_binding_factor_ids = frozenset(unverified_binding_factor_ids)
        self._relations = tuple(relations)
        self._rule_resolver = rule_resolver or EffectiveRuleResolver()

    @property
    def repository(self) -> ParameterRepository:
        """Expose the immutable input catalog for provenance hashing."""
        return self._repository

    def reference_parameter_id(self, subject_id: str, parameter_type: ParameterType) -> str | None:
        """Look up an exact registered concept; never infer an ID from a name."""
        reader = getattr(self.repository, "list_parameters", None)
        if not callable(reader):
            return None
        matches = tuple(item.parameter_id for item in reader()
                        if item.subject_id == subject_id and item.parameter_type is parameter_type)
        return matches[0] if len(matches) == 1 else None

    def reference_binding_for(self, resolution: ParameterResolution) -> ReferenceBindingResolution:
        """Associate the actual resolved selection, never replace it by a default.

        PENDING distinguishes old/unconfigured providers or a blocked resolution
        from an explicitly checked missing association. Multiple bindings survive
        construction; no first/last-wins dictionary is used.
        """
        if self._reference_bindings is None:
            return ReferenceBindingResolution("PENDING")
        if resolution.blocked or resolution.recommended is None:
            errors = {item.code for item in resolution.warnings if item.level is IssueLevel.ERROR}
            if errors == {"GEN-PAR-NO-APPLICABLE-VALUE"}:
                return ReferenceBindingResolution("ABSENT")
            return ReferenceBindingResolution("PENDING")
        selected = resolution.recommended.factor
        if not isinstance(selected, Factor) or resolution.user_provided_value is not None:
            return ReferenceBindingResolution("PENDING")
        registered = self.repository.get_factor(selected.factor_id)
        if registered != selected:
            return ReferenceBindingResolution("PENDING")
        if resolution.context.confirmed_factor_id not in {None, selected.factor_id}:
            return ReferenceBindingResolution("PENDING")
        if selected.factor_id in self._unverified_binding_factor_ids:
            return ReferenceBindingResolution("PENDING")
        bindings = tuple(item for item in self._reference_bindings
                         if item.matches(resolution.context, selected))
        return ReferenceBindingResolution(
            "VERIFIED" if len(bindings) == 1 else "ABSENT" if not bindings else "AMBIGUOUS",
            bindings,
        )

    @property
    def rule_definitions(self) -> tuple[RuleDefinition, ...]:
        """Return the configured rule definitions without resolving a new context."""
        by_id = {rule.rule_id: rule for rule in (*self._common_rules, *self._industry_rules)}
        return tuple(by_id[key] for key in sorted(by_id))

    @classmethod
    def with_default_g05_rules(cls, repository: ParameterRepository) -> "ParameterResolver":
        common, industry = default_g05_rules()
        return cls(repository, common_rules=common, industry_rules=industry)

    def _effective_rules(self, context: ParameterResolutionContext) -> EffectiveRuleSet:
        return self._rule_resolver.resolve(
            self._common_rules,
            self._industry_rules,
            context.to_rule_context(),
        )

    def get_factor(self, factor_id: str) -> Factor | None:
        """Read an adopted factor's metadata for freezing provenance, not selection."""
        return self._repository.get_factor(factor_id)

    def _collect_factors(self, context: ParameterResolutionContext) -> tuple[Factor, ...]:
        factors = list(self._repository.list_factors(context.parameter_id))
        if context.measured_factor is not None and context.measured_factor.factor_id not in {
            factor.factor_id for factor in factors
        }:
            factors.append(context.measured_factor)
        return tuple(factor for factor in factors if self._factor_matches(factor, context))

    def _factor_matches(self, factor: Factor, context: ParameterResolutionContext) -> bool:
        if factor.parameter_id != context.parameter_id:
            return False
        if context.subject_id and factor.subject_id != context.subject_id:
            return False
        if context.parameter_type and factor.parameter_type is not context.parameter_type:
            return False
        if context.standard_id and factor.applicable_standard_ids and context.standard_id not in factor.applicable_standard_ids:
            return False
        applicability = self._applicability.get(factor.factor_id)
        if context.parameter_id in self._required_applicability_parameter_ids and applicability is None:
            return False
        if applicability is not None and not applicability.matches(context):
            return False
        period = context.accounting_period
        if period and period.period_type is PeriodType.CUSTOM:
            if factor.valid_from and period.start < factor.valid_from:
                return False
            if factor.valid_to and period.end > factor.valid_to:
                return False
            return True
        if period and factor.valid_from and factor.valid_from > period.end:
            return False
        if period and factor.valid_to and factor.valid_to < period.start:
            return False
        return True

    def _value(
        self,
        factor: Factor,
        context: ParameterResolutionContext,
        *,
        priority: int,
        reasons: tuple[str, ...],
    ) -> ResolvedParameterValue:
        if factor.value_type is ValueType.MEASURED:
            category = ParameterValueCategory.ENTERPRISE_MEASURED
        elif _is_historical(factor, context):
            category = ParameterValueCategory.HISTORICAL
        else:
            category = ParameterValueCategory.OTHER_APPLICABLE
        return ResolvedParameterValue(factor, category, priority, reasons)

    def _rank(
        self,
        factor: Factor,
        context: ParameterResolutionContext,
        policy: ParameterSelectionPolicy,
        rule: RuleDefinition | None,
    ) -> tuple[int, tuple[str, ...]]:
        if factor.source_id is None or factor.review_status in {ReviewStatus.PENDING_SOURCE, ReviewStatus.DEPRECATED}:
            return -1, ()
        if context.required_source_mode and _source_mode(factor) is not context.required_source_mode:
            return -1, ()
        if context.required_factor_version and factor.version != context.required_factor_version:
            return -1, ()
        if rule and rule.required_factor_version and factor.version != rule.required_factor_version:
            return -1, ()
        reasons: list[str] = []
        rank = 100
        required_factor_match = bool(rule and factor.factor_id in rule.required_factor_id_set)
        if required_factor_match and policy is ParameterSelectionPolicy.STANDARD_REQUIRED:
            rank += 10_000
            reasons.append(f"规则指定因子 {factor.factor_id}")
        if policy is ParameterSelectionPolicy.NO_AUTOMATIC_SELECTION:
            return -1, ()
        if policy is ParameterSelectionPolicy.STANDARD_REQUIRED:
            if context.standard_id and context.standard_id in factor.applicable_standard_ids:
                if factor.value_type is ValueType.STANDARD_SPECIFIED:
                    rank += 900
                    reasons.append("当前标准直接规定")
                elif factor.value_type is ValueType.STANDARD_DEFAULT:
                    rank += 850
                    reasons.append("当前标准缺省值")
            else:
                return -1, ()
        elif policy is ParameterSelectionPolicy.MEASURED_FIRST:
            if factor.value_type is ValueType.MEASURED and context.measured_evidence_available:
                rank += 10_000
                reasons.append("存在合格实测值")
            elif factor.value_type is ValueType.STANDARD_DEFAULT:
                rank += 800
                if required_factor_match:
                    rank += 500
                    reasons.append(f"规则指定缺省因子 {factor.factor_id}")
                reasons.append("无合格实测值，回退标准缺省值")
            else:
                return -1, ()
        elif policy is ParameterSelectionPolicy.OFFICIAL_LATEST:
            if factor.value_type is not ValueType.GOVERNMENT_PUBLISHED:
                return -1, ()
            # The rule may identify the mapped parameter, but it must never
            # freeze one old factor.  Applicability was filtered before this
            # method; among valid official candidates, the newest year wins.
            rank += 700 + (factor.factor_year or 0)
            reasons.append("主管部门官方发布值")
        elif policy is ParameterSelectionPolicy.SYSTEM_GWP:
            if factor.value_type is not ValueType.SCIENTIFIC_REFERENCE:
                return -1, ()
            rank += 700 + (factor.factor_year or 0)
            reasons.append("系统 GWP 通用推荐")
        if factor.factor_year:
            reasons.append(f"因子年度 {factor.factor_year}")
        return rank, tuple(reasons)

    def _problem(self, code: str, level: IssueLevel, message: str, field_id: str) -> ValidationProblem:
        return ValidationProblem(code, level, message, field_id)

    def _resolve_user_provided_value(
        self,
        context: ParameterResolutionContext,
        effective: EffectiveRuleSet,
        problems: list[ValidationProblem],
    ) -> ParameterResolution:
        override = context.user_provided_value
        assert override is not None
        national_parameters = {
            NATIONAL_ELECTRICITY_PARAMETER_ID,
            NATIONAL_ELECTRICITY_EXCLUDING_MARKET_NONFOSSIL_PARAMETER_ID,
            NATIONAL_FOSSIL_ELECTRICITY_PARAMETER_ID,
        }
        region_parameters = {
            REGIONAL_ELECTRICITY_PARAMETER_ID,
            PROVINCIAL_ELECTRICITY_PARAMETER_ID,
        }
        geography_matches = (
            context.parameter_id in national_parameters
            and context.region is None
        ) or (
            context.parameter_id in region_parameters
            and context.region is not None
        )
        if (
            context.parameter_id not in OFFICIAL_ELECTRICITY_PARAMETER_IDS
            or not geography_matches
            or context.parameter_type is not ParameterType.ELECTRICITY_EMISSION_FACTOR
            or context.electricity_acquisition_mode is not ElectricityAcquisitionMode.PURCHASED
            or context.electricity_attribute is not ElectricityAttribute.ORDINARY
        ):
            problems.append(self._problem(
                "GEN-VAL-USER-OVERRIDE-ROUTE",
                IssueLevel.ERROR,
                "用户填报的电力因子只适用于地区对应的普通购入电力路径。",
                context.parameter_id,
            ))
        parameter = self._repository.get_parameter(context.parameter_id)
        if parameter is None:
            problems.append(self._problem(
                "GEN-VAL-USER-OVERRIDE-PARAMETER",
                IssueLevel.ERROR,
                "当前参数目录中不存在用户填报因子对应的参数。",
                context.parameter_id,
            ))
        elif override.unit != parameter.default_unit:
            problems.append(self._problem(
                "GEN-VAL-USER-OVERRIDE-UNIT",
                IssueLevel.ERROR,
                f"用户填报因子单位必须为 {parameter.default_unit}。",
                context.parameter_id,
            ))
        if effective.blocked:
            problems.append(self._problem(
                "GEN-PAR-CONFLICT-BLOCKED",
                IssueLevel.ERROR,
                "当前规则集存在未解决冲突，不能形成用户填报因子的正式快照。",
                context.parameter_id,
            ))
        problems.append(self._problem(
            "GEN-VAL-USER-OVERRIDE-REVIEW",
            IssueLevel.WARNING,
            "请核实其他来源电力因子的适用性与有效年份；来源说明选填，本次按填写值计算。",
            context.parameter_id,
        ))
        if any(problem.level is IssueLevel.ERROR for problem in problems):
            return ParameterResolution(
                context=context, recommended=None, alternatives=(), historical=(),
                selection_method=None, selection_reason=override.selection_reason,
                warnings=tuple(problems), effective_rules=effective,
                user_provided_value=override,
            )
        assert parameter is not None
        factor = UserProvidedResolvedFactor(
            factor_id=None,
            parameter_id=context.parameter_id,
            subject_id=context.subject_id or parameter.subject_id,
            parameter_type=parameter.parameter_type,
            value=override.value,
            unit=override.unit,
            source_id=None,
            version=None,
            source_location=override.source_reference,
        )
        selected = ResolvedParameterValue(
            factor=factor,
            category=ParameterValueCategory.USER_PROVIDED,
            priority=0,
            match_reasons=("用户填报的普通购入电力因子",),
        )
        return ParameterResolution(
            context=context, recommended=selected, alternatives=(), historical=(),
            selection_method=ParameterSelectionMethod.MANUAL_OVERRIDE,
            selection_reason=override.selection_reason,
            warnings=tuple(problems), effective_rules=effective,
            user_provided_value=override,
        )

    def resolve(self, context: ParameterResolutionContext) -> ParameterResolution:
        effective = self._effective_rules(context)
        problems = list(effective.problems)
        if context.user_provided_value is not None:
            return self._resolve_user_provided_value(context, effective, problems)
        rule, policy = self._selection_rule(context, effective)
        factors = self._eligible_factors(context, policy, problems)
        ranked, current_values, historical = self._rank_candidates(factors, context, policy, rule, problems)
        recommended, selection_method, selection_reason, requires_confirmation = self._select_candidate(
            context, effective, policy, ranked, problems,
        )

        selected_id = recommended.factor.factor_id if recommended else None
        alternative_by_id = {
            item.factor.factor_id: item
            for item in (*ranked, *current_values)
            if item.factor.factor_id != selected_id
        }
        alternatives = tuple(
            sorted(
                alternative_by_id.values(),
                key=lambda item: (-item.priority, item.factor.factor_id),
            )
        )
        return ParameterResolution(
            context=context,
            recommended=recommended,
            alternatives=alternatives,
            historical=tuple(historical),
            selection_method=selection_method,
            selection_reason=selection_reason,
            warnings=tuple(problems),
            effective_rules=effective,
            requires_confirmation=requires_confirmation,
        )

    @staticmethod
    def _selection_rule(
        context: ParameterResolutionContext, effective: EffectiveRuleSet,
    ) -> tuple[RuleDefinition | None, ParameterSelectionPolicy]:
        rules = effective.rules_for_parameter(context.parameter_id)
        # Coverage/specialization rules may cover several parameter paths without
        # carrying a selection policy of their own.  Keep the explicit parameter
        # selection policy in the same effective set when one is available.
        policy_rules = [item for item in rules if item.selection_policy is not None]
        if not policy_rules:
            inherited_ids = set(effective.inherited_rule_ids)
            policy_rules = [
                item
                for item in effective.considered_rules
                if item.rule_id in inherited_ids
                and context.parameter_id in item.parameter_ids
                and item.selection_policy is not None
            ]
        rule = policy_rules[0] if policy_rules else (rules[0] if rules else None)
        policy = rule.selection_policy if rule and rule.selection_policy else ParameterSelectionPolicy.NO_AUTOMATIC_SELECTION
        return rule, policy

    def _eligible_factors(
        self, context: ParameterResolutionContext, policy: ParameterSelectionPolicy,
        problems: list[ValidationProblem],
    ) -> tuple[Factor, ...]:
        factors = self._collect_factors(context)
        if _is_self_consumed_fossil_context(context):
            problems.append(
                self._problem(
                    "GEN-VAL-SELF-CONSUMED-FOSSIL-ROUTE",
                    IssueLevel.ERROR,
                    "自发自用化石能源电力不得进入外购电力间接排放路径；应转交直接燃料排放路径。",
                    context.parameter_id,
                )
            )
            factors = ()
        if _is_nonfossil_context(context):
            if context.parameter_id != NONFOSSIL_ELECTRICITY_PARAMETER_ID:
                problems.append(
                    self._problem(
                        "GEN-VAL-NONFOSSIL-PARAMETER",
                        IssueLevel.ERROR,
                        "非化石电力必须使用独立的非化石能源电力参数，不能复用全国平均因子参数。",
                        context.parameter_id,
                    )
                )
                factors = ()
            else:
                factors = tuple(factor for factor in factors if _is_nonfossil_zero_factor(factor))
                if not factors:
                    problems.append(
                        self._problem(
                            "GEN-VAL-NONFOSSIL-ZERO-FACTOR-MISSING",
                            IssueLevel.ERROR,
                            "当前 Canonical 因子库没有登记适用的独立非化石电力零因子。",
                            context.parameter_id,
                        )
                    )

        if context.measured_factor is not None and not context.measured_evidence_available:
            problems.append(
                self._problem(
                    "GEN-VAL-MEASURED-NO-TEST-INFO",
                    IssueLevel.WARNING,
                    "实测值缺少合格检测或取样证据，不能按实测优先自动采用。",
                    context.parameter_id,
                )
            )
        if policy is ParameterSelectionPolicy.MEASURED_FIRST and context.measured_factor is None:
            problems.append(
                self._problem(
                    "GEN-PAR-MEASURED-FALLBACK",
                    IssueLevel.WARNING,
                    "当前规则要求实测优先，但未提供合格实测值，将回退到标准缺省值。",
                    context.parameter_id,
                )
            )
        return factors

    def _rank_candidates(
        self, factors: Sequence[Factor], context: ParameterResolutionContext,
        policy: ParameterSelectionPolicy, rule: RuleDefinition | None,
        problems: list[ValidationProblem],
    ) -> tuple[list[ResolvedParameterValue], list[ResolvedParameterValue], list[ResolvedParameterValue]]:
        ranked: list[ResolvedParameterValue] = []
        current_values: list[ResolvedParameterValue] = []
        historical: list[ResolvedParameterValue] = []
        for factor in factors:
            if factor.source_id is None:
                problems.append(
                    self._problem(
                        "GEN-VAL-FACTOR-NO-SOURCE",
                        IssueLevel.ERROR,
                        f"因子 {factor.factor_id} 缺少来源定位，不能自动采用。",
                        factor.factor_id,
                    )
                )
                continue
            if _is_historical(factor, context):
                historical.append(self._value(factor, context, priority=0, reasons=("历史或已弃用值",)))
                continue
            rank, reasons = self._rank(factor, context, policy, rule)
            if rank >= 0:
                ranked.append(self._value(factor, context, priority=rank, reasons=reasons))
            else:
                current_values.append(
                    self._value(
                        factor,
                        context,
                        priority=0,
                        reasons=("当前仍是可查看的适用值，但不满足自动推荐条件",),
                    )
                )

        ranked.sort(key=lambda item: (-item.priority, item.factor.factor_id))
        historical.sort(key=lambda item: (-(item.factor.factor_year or 0), item.factor.factor_id))
        return ranked, current_values, historical

    def _select_candidate(
        self, context: ParameterResolutionContext, effective: EffectiveRuleSet,
        policy: ParameterSelectionPolicy, ranked: Sequence[ResolvedParameterValue],
        problems: list[ValidationProblem],
    ) -> tuple[ResolvedParameterValue | None, ParameterSelectionMethod | None, str, bool]:
        recommended: ResolvedParameterValue | None = None
        selection_method: ParameterSelectionMethod | None = None
        selection_reason = "当前没有可以自动确定的唯一适用参数值。"
        requires_confirmation = False

        candidate_by_id = {item.factor.factor_id: item for item in ranked}
        if context.confirmed_factor_id is not None:
            if effective.blocked:
                problems.append(
                    self._problem(
                        "GEN-PAR-CONFLICT-BLOCKED",
                        IssueLevel.ERROR,
                        "当前规则集存在未解决冲突，即使用户已确认候选值也不能形成推荐快照。",
                        context.parameter_id,
                    )
                )
            elif not context.confirmation_reason:
                problems.append(
                    self._problem(
                        "GEN-PAR-CONFIRMATION-REASON",
                        IssueLevel.ERROR,
                        "用户确认采用其他参数值时必须保存选择理由。",
                        context.confirmed_factor_id,
                    )
                )
            elif context.confirmed_factor_id not in candidate_by_id:
                problems.append(
                    self._problem(
                        "GEN-PAR-CONFIRMATION-INVALID",
                        IssueLevel.ERROR,
                        "用户确认的参数值不是当前上下文中的可用值。",
                        context.confirmed_factor_id,
                    )
                )
            else:
                recommended = candidate_by_id[context.confirmed_factor_id]
                selection_method = ParameterSelectionMethod.USER_SELECTED_LIBRARY_VALUE
                selection_reason = context.confirmation_reason
        elif not effective.blocked and policy is not ParameterSelectionPolicy.NO_AUTOMATIC_SELECTION:
            if ranked:
                top_priority = ranked[0].priority
                top = [item for item in ranked if item.priority == top_priority]
                if len(top) == 1:
                    recommended = top[0]
                    recommended = ResolvedParameterValue(
                        recommended.factor,
                        ParameterValueCategory.RECOMMENDED,
                        recommended.priority,
                        recommended.match_reasons,
                        recommended.evidence_requirements,
                    )
                    selection_method = (
                        ParameterSelectionMethod.ENTERPRISE_MEASURED
                        if recommended.factor.value_type is ValueType.MEASURED
                        else ParameterSelectionMethod.STANDARD_REQUIRED
                        if policy is ParameterSelectionPolicy.STANDARD_REQUIRED
                        else ParameterSelectionMethod.SYSTEM_RECOMMENDED
                    )
                    selection_reason = "；".join(recommended.match_reasons) or "按有效规则唯一确定。"
                else:
                    requires_confirmation = True
                    problems.append(
                        self._problem(
                            "GEN-PAR-CONFIRMATION-REQUIRED",
                            IssueLevel.ERROR,
                            "多个参数值同样适用且无法唯一确定，必须由用户确认并保存理由。",
                            context.parameter_id,
                        )
                    )
            else:
                problems.append(
                    self._problem(
                        "GEN-PAR-NO-APPLICABLE-VALUE",
                        IssueLevel.ERROR,
                        "当前规则下没有可自动采用的参数值。",
                        context.parameter_id,
                    )
                )
        elif not effective.blocked:
            requires_confirmation = True
            problems.append(
                self._problem(
                    "GEN-PAR-CONFIRMATION-REQUIRED",
                    IssueLevel.ERROR,
                    "没有适用的正式推荐规则，不能静默猜选参数值。",
                    context.parameter_id,
                )
            )

        return recommended, selection_method, selection_reason, requires_confirmation

    def resolve_electricity_details(
        self,
        details: Sequence[ElectricityConsumptionDetail],
        *,
        snapshot_at: datetime,
    ) -> tuple[ElectricityDetailResolution, ...]:
        """Resolve every electricity line independently within one accounting context."""
        detail_values = tuple(details)
        if any(not isinstance(item, ElectricityConsumptionDetail) for item in detail_values):
            raise DomainValidationError("details must contain ElectricityConsumptionDetail values")
        if len({item.detail_id for item in detail_values}) != len(detail_values):
            raise DomainValidationError("electricity detail IDs must be unique")
        if detail_values:
            first = detail_values[0]
            if any(
                item.enterprise_id != first.enterprise_id
                or item.standard_id != first.standard_id
                or item.accounting_period != first.accounting_period
                for item in detail_values[1:]
            ):
                raise DomainValidationError("electricity details must share one accounting context")
        return tuple(self._resolve_electricity_detail(item, snapshot_at) for item in detail_values)

    def _resolve_electricity_detail(
        self,
        detail: ElectricityConsumptionDetail,
        snapshot_at: datetime,
    ) -> ElectricityDetailResolution:
        if (
            detail.acquisition_mode is ElectricityAcquisitionMode.SELF_CONSUMED
            and detail.attribute is ElectricityAttribute.FOSSIL
        ):
            problem = self._problem(
                "GEN-VAL-SELF-CONSUMED-FOSSIL-ROUTE",
                IssueLevel.ERROR,
                "自发自用化石能源电力不得进入外购电力间接排放路径；应转交直接燃料排放路径。",
                detail.detail_id,
            )
            return ElectricityDetailResolution(
                detail=detail,
                parameter_resolution=None,
                snapshot=None,
                route=ElectricityResolutionRoute.DELEGATE_DIRECT_FUEL_PATH,
                problems=(problem,),
            )
        parameter_context = replace(detail.to_parameter_context(), as_of=accounting_local_date(snapshot_at))
        if (
            detail.acquisition_mode is ElectricityAcquisitionMode.PURCHASED
            and detail.attribute is ElectricityAttribute.ORDINARY
        ):
            if detail.selected_factor_id is not None:
                selected_factor = self._repository.get_factor(detail.selected_factor_id)
                if selected_factor is not None and selected_factor.parameter_id in OFFICIAL_ELECTRICITY_PARAMETER_IDS:
                    national_parameters = {
                        NATIONAL_ELECTRICITY_PARAMETER_ID,
                        NATIONAL_ELECTRICITY_EXCLUDING_MARKET_NONFOSSIL_PARAMETER_ID,
                        NATIONAL_FOSSIL_ELECTRICITY_PARAMETER_ID,
                    }
                    if selected_factor.parameter_id in national_parameters and detail.region not in (None, "全国"):
                        problem = self._problem(
                            "GEN-VAL-ELECTRICITY-GEOGRAPHY-MISMATCH",
                            IssueLevel.ERROR,
                            "所选因子为全国口径，但当前电力地域不是全国；请改选与地域层级相符的目录因子。",
                            detail.detail_id,
                        )
                        return ElectricityDetailResolution(
                            detail=detail,
                            parameter_resolution=None,
                            snapshot=None,
                            route=ElectricityResolutionRoute.BLOCKED,
                            problems=(problem,),
                        )
                    parameter_context = replace(
                        parameter_context,
                        parameter_id=selected_factor.parameter_id,
                        region=None if selected_factor.parameter_id in national_parameters else detail.region,
                    )
            elif detail.region == "全国":
                parameter_context = replace(
                    parameter_context,
                    parameter_id=NATIONAL_ELECTRICITY_PARAMETER_ID,
                    region=None,
                )
            elif detail.region is not None:
                regional_parameter_ids = {
                    factor.parameter_id
                    for factor_id, applicability in self._applicability.items()
                    if applicability.region == detail.region
                    and (factor := self._repository.get_factor(factor_id)) is not None
                    and factor.parameter_id in {
                        REGIONAL_ELECTRICITY_PARAMETER_ID,
                        PROVINCIAL_ELECTRICITY_PARAMETER_ID,
                    }
                }
                if len(regional_parameter_ids) == 1:
                    parameter_context = replace(
                        parameter_context,
                        parameter_id=next(iter(regional_parameter_ids)),
                    )
        resolution = self.resolve(parameter_context)
        if resolution.blocked:
            route = ElectricityResolutionRoute.BLOCKED
            snapshot = None
        else:
            route = (
                ElectricityResolutionRoute.SELF_CONSUMED_NONFOSSIL
                if detail.acquisition_mode is ElectricityAcquisitionMode.SELF_CONSUMED
                else ElectricityResolutionRoute.PURCHASED_ELECTRICITY
            )
            snapshot = resolution.to_snapshot(
                f"{detail.detail_id}.parameter-snapshot",
                snapshot_at,
                detail_id=detail.detail_id,
            )
        return ElectricityDetailResolution(
            detail=detail,
            parameter_resolution=resolution,
            snapshot=snapshot,
            route=route,
            problems=resolution.warnings,
        )

    def resolve_recommended_value(self, context: ParameterResolutionContext) -> ParameterResolution:
        return self.resolve(context)

    def resolve_parameter(self, context: ParameterResolutionContext) -> ParameterResolution:
        return self.resolve(context)


def default_g05_rules() -> tuple[tuple[RuleDefinition, ...], tuple[RuleDefinition, ...]]:
    """Compatibility import for the standards-owned G05 rule catalog."""
    from packages.standards.g05_rule_catalog import default_g05_rules as load_rules

    return load_rules()
