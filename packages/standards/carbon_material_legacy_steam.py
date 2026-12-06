"""Historical Appendix C.4/C.5 lookup for compatibility and conformance evidence."""

from decimal import Decimal
from typing import Sequence

from packages.core.decimal_policy import DecimalPolicy

from ._numeric_authority import _declared_d as _d


_SATURATED_STEAM = (
    (Decimal("0.001"), Decimal("2513.8")), (Decimal("0.002"), Decimal("2533.2")),
    (Decimal("0.003"), Decimal("2545.2")), (Decimal("0.004"), Decimal("2554.1")),
    (Decimal("0.005"), Decimal("2561.2")), (Decimal("0.007"), Decimal("2572.2")),
    (Decimal("0.008"), Decimal("2576.7")), (Decimal("0.009"), Decimal("2580.8")),
    (Decimal("0.010"), Decimal("2584.4")), (Decimal("0.015"), Decimal("2598.9")),
    (Decimal("0.020"), Decimal("2609.6")), (Decimal("0.025"), Decimal("2618.1")),
    (Decimal("0.030"), Decimal("2625.3")), (Decimal("0.040"), Decimal("2636.8")),
    (Decimal("0.050"), Decimal("2645.0")), (Decimal("0.060"), Decimal("2653.6")),
    (Decimal("0.070"), Decimal("2660.2")), (Decimal("0.080"), Decimal("2666.0")),
    (Decimal("0.090"), Decimal("2671.1")), (Decimal("0.10"), Decimal("2675.7")),
    (Decimal("0.12"), Decimal("2683.8")), (Decimal("0.14"), Decimal("2690.8")),
    (Decimal("0.16"), Decimal("2696.8")), (Decimal("0.18"), Decimal("2702.1")),
    (Decimal("0.20"), Decimal("2706.9")), (Decimal("0.25"), Decimal("2717.2")),
    (Decimal("0.30"), Decimal("2725.5")), (Decimal("0.35"), Decimal("2732.5")),
    (Decimal("0.40"), Decimal("2738.5")), (Decimal("0.45"), Decimal("2743.8")),
    (Decimal("0.50"), Decimal("2748.5")), (Decimal("0.60"), Decimal("2756.4")),
    (Decimal("0.70"), Decimal("2762.9")), (Decimal("0.80"), Decimal("2768.4")),
    (Decimal("0.90"), Decimal("2773.0")), (Decimal("1.00"), Decimal("2777.0")),
    (Decimal("1.10"), Decimal("2780.4")), (Decimal("1.20"), Decimal("2783.4")),
    (Decimal("1.30"), Decimal("2786.0")), (Decimal("1.40"), Decimal("2788.4")),
    (Decimal("1.60"), Decimal("2792.2")), (Decimal("1.70"), Decimal("2793.8")),
    (Decimal("1.80"), Decimal("2795.1")), (Decimal("1.90"), Decimal("2796.4")),
    (Decimal("2.00"), Decimal("2797.4")), (Decimal("2.20"), Decimal("2799.1")),
    (Decimal("2.40"), Decimal("2800.4")), (Decimal("2.60"), Decimal("2801.2")),
    (Decimal("2.80"), Decimal("2801.7")), (Decimal("3.00"), Decimal("2801.9")),
    (Decimal("3.50"), Decimal("2801.3")), (Decimal("4.00"), Decimal("2799.4")),
    (Decimal("5.00"), Decimal("2792.8")), (Decimal("6.00"), Decimal("2783.3")),
    (Decimal("7.00"), Decimal("2771.4")), (Decimal("8.00"), Decimal("2757.5")),
    (Decimal("9.00"), Decimal("2741.8")), (Decimal("10.0"), Decimal("2724.4")),
    (Decimal("11.0"), Decimal("2705.4")), (Decimal("12.0"), Decimal("2684.8")),
    (Decimal("13.0"), Decimal("2662.4")), (Decimal("14.0"), Decimal("2638.3")),
    (Decimal("15.0"), Decimal("2611.6")), (Decimal("16.0"), Decimal("2582.7")),
    (Decimal("17.0"), Decimal("2550.8")), (Decimal("18.0"), Decimal("2514.4")),
    (Decimal("19.0"), Decimal("2470.1")), (Decimal("20.0"), Decimal("2413.9")),
    (Decimal("21.0"), Decimal("2340.2")), (Decimal("22.0"), Decimal("2192.5")),
)

_SUPERHEATED_PRESSURES = tuple(
    Decimal(value) for value in ("0.01", "0.1", "0.5", "1", "3", "5", "7", "10", "14", "20", "25", "30")
)
_SUPERHEATED_STEAM = tuple(
    (Decimal(temperature), tuple(Decimal(value) for value in values.split()))
    for temperature, values in (
        ("0", "0 0.1 0.5 1 3 5 7.1 10.1 14.1 20.1 25.1 30"),
        ("10", "42 42.1 42.5 43 44.9 46.9 48.8 51.7 55.6 61.3 66.1 70.8"),
        ("20", "83.9 84 84.3 84.8 86.7 88.6 90.4 93.2 97 102.5 107.1 111.7"),
        ("40", "167.4 167.5 167.9 168.3 170.1 171.9 173.6 176.3 179.8 185.1 189.4 193.8"),
        ("60", "2611.3 251.2 251.2 251.9 253.6 255.3 256.9 259.4 262.8 267.8 272 276.1"),
        ("80", "2649.3 335 335.3 335.7 337.3 338.8 340.4 342.8 346 350.8 354.8 358.7"),
        ("100", "2687.3 2676.5 419.4 419.7 421.2 422.7 424.2 426.5 429.5 434 437.8 441.6"),
        ("120", "2725.4 2716.8 503.9 504.3 505.7 507.1 508.5 510.6 513.5 517.7 521.3 524.9"),
        ("140", "2763.6 2756.6 589.2 589.5 590.8 592.1 593.4 595.4 598 602 605.4 603.1"),
        ("160", "2802 2796.2 2767.3 675.7 676.9 678 679.2 681 683.4 687.1 690.2 693.3"),
        ("180", "2840.6 2835.7 2812.1 2777.3 764.1 765.2 766.2 767.8 769.9 773.1 775.9 778.7"),
        ("200", "2879.3 2875.2 2855.5 2827.5 853 853.8 854.6 855.9 857.7 860.4 862.8 856.2"),
        ("220", "2918.3 2914.7 2898 2874.9 943.9 944.4 945.0 946 947.2 949.3 951.2 953.1"),
        ("240", "2957.4 2954.3 2939.9 2920.5 2823 1037.8 1038.0 1038.4 1039.1 1040.3 1041.5 1024.8"),
        ("260", "2996.8 2994.1 2981.5 2964.8 2885.5 1135 1134.7 1134.3 1134.1 1134 1134.3 1134.8"),
        ("280", "3036.5 3034 3022.9 3008.3 2941.8 2857 1236.7 1235.2 1233.5 1231.6 1230.5 1229.9"),
        ("300", "3076.3 3074.1 3064.2 3051.3 2994.2 2925.4 2839.2 1343.7 1339.5 1334.6 1331.5 1329"),
        ("350", "3177 3175.3 3167.6 3157.7 3115.7 3069.2 3017.0 2924.2 2753.5 1648.4 1626.4 1611.3"),
        ("400", "3279.4 3278 3217.8 3264 3231.6 3196.9 3159.7 3098.5 3004 2820.1 2583.2 2159.1"),
        ("420", "3320.96 3319.68 3313.8 3306.6 3276.9 3245.4 3211.0 3155.98 3072.72 2917.02 2730.76 2424.7"),
        ("440", "3362.52 3361.36 3355.9 3349.3 3321.9 3293.2 3262.3 3213.46 3141.44 3013.94 2878.32 2690.3"),
        ("450", "3383.3 3382.2 3377.1 3370.7 3344.4 3316.8 3288.0 3242.2 3175.8 3062.4 2952.1 2823.1"),
        ("460", "3404.42 3403.34 3398.3 3392.1 3366.8 3340.4 3312.4 3268.58 3205.24 3097.96 2994.68 2875.26"),
        ("480", "3446.66 3445.62 3440.9 3435.1 3411.6 3387.2 3361.3 3321.34 3264.12 3169.08 3079.84 2979.58"),
        ("500", "3488.9 3487.9 3483.7 3478.3 3456.4 3433.8 3410.2 3374.1 3323 3240.2 3165 3083.9"),
        ("520", "3531.82 3530.9 3526.9 3521.86 3501.28 3480.12 3458.6 3425.1 3378.4 3303.7 3237 3166.1"),
        ("540", "3574.74 3573.9 3570.1 3565.42 3546.16 3526.44 3506.4 3475.4 3432.5 3364.6 3304.7 3241.7"),
        ("550", "3593.2 3595.4 3591.7 3587.2 3568.6 3549.6 3530.2 3500.4 3459.2 3394.3 3337.3 3277.7"),
        ("560", "3618 3617.22 3613.64 3609.24 3591.18 3572.76 3554.1 3525.4 3485.8 3423.6 3369.2 3312.6"),
        ("580", "3661.6 3660.86 3657.52 3653.32 3636.34 3619.08 3601.6 3574.9 3538.2 3480.9 3431.2 3379.8"),
        ("600", "3705.2 3704.5 3701.4 3697.4 3681.5 3665.4 3649.0 3624 3589.8 3536.9 3491.2 3444.2"),
    )
)


def _bracket(value: Decimal, keys: Sequence[Decimal]) -> tuple[int, int, bool]:
    if value < keys[0] or value > keys[-1]:
        raise ValueError("steam state is outside the C.5 table")
    for index, key in enumerate(keys):
        if value == key:
            return index, index, True
        if value < key:
            return index - 1, index, False
    raise ValueError("steam state is outside the C.5 table")


def _linear_interpolate(
    value: Decimal,
    low_key: Decimal,
    high_key: Decimal,
    low_value: Decimal,
    high_value: Decimal,
    *,
    policy: DecimalPolicy,
) -> Decimal:
    if low_key == high_key:
        return low_value
    position = policy.divide(policy.subtract(value, low_key), policy.subtract(high_key, low_key))
    delta = policy.subtract(high_value, low_value)
    return policy.add(low_value, policy.multiply(position, delta))


def superheated_steam_enthalpy(
    pressure_mpa: object,
    temperature_c: object,
    *,
    policy: DecimalPolicy | None = None,
) -> tuple[Decimal, bool, tuple[Decimal, Decimal]]:
    profile = policy or DecimalPolicy()
    pressure = _d(pressure_mpa)
    temperature = _d(temperature_c)
    pressure_low, pressure_high, pressure_exact = _bracket(pressure, _SUPERHEATED_PRESSURES)
    temperatures = tuple(row[0] for row in _SUPERHEATED_STEAM)
    temperature_low, temperature_high, temperature_exact = _bracket(temperature, temperatures)
    if pressure_exact and temperature_exact:
        return _SUPERHEATED_STEAM[temperature_low][1][pressure_low], False, (pressure, pressure)
    low_row = _linear_interpolate(
        pressure,
        _SUPERHEATED_PRESSURES[pressure_low],
        _SUPERHEATED_PRESSURES[pressure_high],
        _SUPERHEATED_STEAM[temperature_low][1][pressure_low],
        _SUPERHEATED_STEAM[temperature_low][1][pressure_high],
        policy=profile,
    )
    if temperature_exact:
        return low_row, True, (_SUPERHEATED_PRESSURES[pressure_low], _SUPERHEATED_PRESSURES[pressure_high])
    high_row = _linear_interpolate(
        pressure,
        _SUPERHEATED_PRESSURES[pressure_low],
        _SUPERHEATED_PRESSURES[pressure_high],
        _SUPERHEATED_STEAM[temperature_high][1][pressure_low],
        _SUPERHEATED_STEAM[temperature_high][1][pressure_high],
        policy=profile,
    )
    return _linear_interpolate(
        temperature,
        temperatures[temperature_low],
        temperatures[temperature_high],
        low_row,
        high_row,
        policy=profile,
    ), True, (_SUPERHEATED_PRESSURES[pressure_low], _SUPERHEATED_PRESSURES[pressure_high])


def saturated_steam_enthalpy(
    pressure_mpa: object,
    *,
    policy: DecimalPolicy | None = None,
) -> tuple[Decimal, bool, tuple[Decimal, Decimal]]:
    profile = policy or DecimalPolicy()
    pressure = _d(pressure_mpa)
    for key, enthalpy in _SATURATED_STEAM:
        if pressure == key:
            return enthalpy, False, (key, key)
    for (low_pressure, low_enthalpy), (high_pressure, high_enthalpy) in zip(_SATURATED_STEAM, _SATURATED_STEAM[1:]):
        if low_pressure <= pressure <= high_pressure:
            pressure_delta = profile.subtract(pressure, low_pressure)
            span = profile.subtract(high_pressure, low_pressure)
            ratio = profile.divide(pressure_delta, span)
            enthalpy_delta = profile.subtract(high_enthalpy, low_enthalpy)
            return profile.add(low_enthalpy, profile.multiply(ratio, enthalpy_delta)), True, (low_pressure, high_pressure)
    raise ValueError("steam pressure is outside the C.4 table")


def steam_reference_table_rows(table_id: str) -> tuple[tuple[Decimal, ...], ...]:
    """Return read-only projections of the historical C.4/C.5 tables."""

    if table_id == "C.4":
        return tuple((pressure, enthalpy) for pressure, enthalpy in _SATURATED_STEAM)
    if table_id == "C.5":
        return tuple(
            (temperature, pressure, enthalpy)
            for temperature, enthalpies in _SUPERHEATED_STEAM
            for pressure, enthalpy in zip(_SUPERHEATED_PRESSURES, enthalpies)
        )
    raise ValueError("table_id must be C.4 or C.5")
