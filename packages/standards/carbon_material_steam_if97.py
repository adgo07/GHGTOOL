"""炭素蒸汽物性入口，复用已批准的 IF97 状态求值。"""
from importlib import import_module

from . import steam_if97
from .steam_if97 import (
    BACKEND,
    CRITICAL_PRESSURE_MPA,
    CRITICAL_PRESSURE_PA,
    DEPENDENCY_VERSIONS,
    FLUID,
    IF97SteamEvaluation,
    IMPLEMENTATION,
    IMPLEMENTATION_REVISION,
    IMPLEMENTATION_VERSION,
    J_PER_KJ,
    KELVIN_OFFSET,
    METHOD_VERSION,
    MPA_TO_PA,
    PROPERTY_PROFILE_ID,
    SteamKind,
)


def _runtime():
    return steam_if97._runtime(import_module)


def evaluate_if97_steam(*, steam_kind, pressure_mpa, temperature_c, policy, numeric_profile_id):
    return steam_if97.evaluate_if97_steam(
        steam_kind=steam_kind, pressure_mpa=pressure_mpa, temperature_c=temperature_c,
        policy=policy, numeric_profile_id=numeric_profile_id, _load_runtime=_runtime,
    )


__all__ = ["IF97SteamEvaluation", "evaluate_if97_steam", "METHOD_VERSION",
           "PROPERTY_PROFILE_ID", "IMPLEMENTATION", "IMPLEMENTATION_VERSION",
           "IMPLEMENTATION_REVISION", "DEPENDENCY_VERSIONS"]
