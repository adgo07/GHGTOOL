"""Look up verified subcalculations by the edition selected in the catalog."""
from functools import lru_cache

from packages.standards.industry_formula import Formula, POLICY

from .standard_profiles import BUILDING_GYPSUM_IDENTITY


def accounting_year(value: str) -> int:
    """Use the annual form rule for both desktop feedback and workbook diagnostics."""
    from packages.standards.industry_enterprise_inputs import year_number
    return year_number(value)


def check_numeric_entry(value: str) -> None:
    """Check decimal syntax only. The selected calculator owns business validation."""
    POLICY.parse(value)


@lru_cache(maxsize=1)
def _index() -> dict[str, tuple[Formula, ...]]:
    from packages.standards.industry_energy import FORMULAS as energy
    from packages.standards.industry_existing import FORMULAS as existing
    from packages.standards.industry_regional import FORMULAS as regional

    from packages.standards.industry_remaining_a import FORMULAS as remaining_a
    from packages.standards.industry_remaining_b import FORMULAS as remaining_b
    from packages.standards.industry_remaining_c import FORMULAS as remaining_c

    result = {}
    for collection in (existing, energy, regional, remaining_a, remaining_b, remaining_c):
        for standard, formulas in collection.items():
            if standard in result or len({item.key for item in formulas}) != len(formulas):
                raise ValueError("行业分项或标准重复登记。")
            for item in formulas:
                if len({field.key for field in item.fields}) != len(item.fields):
                    raise ValueError("分项输入字段重复登记。")
            result[standard] = tuple(formulas)
    return result


def formulas_for(standard_id: str) -> tuple[Formula, ...]:
    if standard_id == BUILDING_GYPSUM_IDENTITY[0]:
        from packages.standards.building_gypsum import FORMULAS
        return FORMULAS
    return _index().get(standard_id, ())


@lru_cache
def numeric_formula_fields(standard_id: str) -> frozenset[tuple[str, str, str]]:
    """Match a declared form field by key, caption and unit before treating it as numeric."""
    return frozenset((field.key, field.label, field.unit)
                     for formula in formulas_for(standard_id) for field in formula.fields)
