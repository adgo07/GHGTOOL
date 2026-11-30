# 2026 年国家库化石燃料燃烧因子与 53 版核算适用性

本表核对其他核算场景、能源活动、化石燃料燃烧下的 11 项煤炭 CO₂、50 项煤炭 CH₄ 和 N₂O、16 项石油 CO₂、42 项石油固定源 CH₄。2026 为数据发布年。原表未显示活动数据年份。若标准允许有效期间内的通用因子，仍须核对其适用范围和计算口径。[煤炭 CO₂ 原表](NCSC_2026_OTHER_COAL_CO2_EVIDENCE.md) · [其余九张原表](NCSC_2026_OTHER_FOSSIL_COMBUSTION_EVIDENCE.md) · [生态环境部第二版发布说明](https://www.mee.gov.cn/ywgz/ydqhbh/wsqtkz/202603/t20260301_1145117.shtml)

## 核对结论

- 51 个年度行业版次中，26 版表单有 tCO₂/GJ 的燃料综合因子字段。其中 25 版原文由单位热值含碳量 × 碳氧化率 × 44/12 组成 CO₂ 因子，表单可接收这一计算的结果。国家库本批原表提供按热量计的综合数值，缺少足以核对原文组成参数及其计算口径的证据。低位发热量属于活动量换算的物性数据。
- 水泥版附录 E 式（E.1）的单列披露具有直接综合 CO₂ 因子角色。须分别核实实际使用的替代燃料或协同处置废弃物、条目与实际物料的同一性、因子是否适用非生物源比例折算且不会重复折算。本批已核证所列燃料及综合因子，尚缺上述适用证据。填报入口按表行物料精确查找国家库对象。水泥主体常规燃料仍按其组成参数取值。
- 民用航空版的航空汽油和航空煤油有同名国家库燃料。5.2.2.3 式（5）规定由含碳量和碳氧化率计算，掺混航空燃料仍需同法求全部使用化石燃料条件下的因子。水运版的船舶燃料角色按 tCO₂/t 使用，须核对油品是否符合实际船用分类及原文口径。热量因子转为质量因子还需要同燃料、同口径的净热值证据。
- 煤炭 CH₄、N₂O 和石油固定源 CH₄ 的分母均为燃料热量（TJ）。53 版现有正式和分项演算中未见同气体、同热量口径的固定源燃烧因子角色。矿井逸散、废水、填埋、农业氮投入、工艺副产、实测浓度等路径使用各自的活动量或测量方法。石油固定源表无航空汽油或喷气煤油条目。
- tCO₂/TJ 到 tCO₂/GJ 的数值除以 1000，例如电煤 96.2 → 0.0962。炼焦烟煤与一般烟煤、焦炉煤气与其他煤气分别匹配各自身份。电煤已核验详情中的火电企业实测来源仅适用该条。其他 118 项已核对原表分类，逐项细节待核验。本批 119 项正式公式绑定为零。

## 逐版核对

综合字段单位为 tCO₂/GJ，只列燃料燃烧字段。破折号表示该正式入口无此类字段。各版均无与本批固定源 CH₄ 或 N₂O 热量率绑定的角色。标准目录提供原文官方链接。

| 版次 | 行业 | 正式燃料综合 CO₂ 字段 | 原文及判断 |
| --- | --- | --- | --- |
| [GB/T 32150—2025](../../specs/common/GB_T_32150_2025_ACCOUNTING_MAPPING.md) | 工业企业温室气体排放核算和报告通则 | — | 7.2.2、7.4、7.5.2 提供通用因子法、证据选择和燃料分类规则，由行业版次落实。现有通则无独立正式计算入口。 |
| [GB/T 32151.1—2015](../../specs/carbon_accounting/GB_T_32151_1_2015_STAGE_A.md) | 发电企业 | — | 5.2.2.3.2，PDF 第 7～8 页，燃煤要求取样实测相关含碳量。现有路由使用组成参数。 |
| [GB/T 32151.2—2015](../../specs/carbon_accounting/GB_T_32151_2_2015_STAGE_A.md) | 电网企业 | — | 电网企业边界中无上述燃料燃烧因子角色。 |
| [GB/T 32151.3—2015](../../specs/carbon_accounting/GB_T_32151_3_2015_STAGE_A.md) | 镁冶炼企业 | `fuel_from_energy.factor` | 5.2.2，PDF 第 6～10 页。综合值的组成证据待补。 |
| [GB/T 32151.4—2026](../../specs/carbon_accounting/GB_T_32151_4_2026_STAGE_A.md) | 铝冶炼企业 | — | 当前输入未设置按热量直接采用综合 CO₂ 因子的燃料角色。 |
| [GB/T 32151.5—2026](../../specs/carbon_accounting/GB_T_32151_5_2026_STAGE_A.md) | 钢铁生产企业 | — | 当前输入未设置按热量直接采用综合 CO₂ 因子的燃料角色。 |
| [GB/T 32151.6—2015](../../specs/carbon_accounting/GB_T_32151_6_2015_STAGE_A.md) | 民用航空企业 | `fuel_from_energy.factor`、`blended_flight.factor`、`blended_flight_gas.factor` | 5.2.2.3 式（5），PDF 第 8 页。综合值的组成证据待补。 |
| [GB/T 32151.7—2023](../../specs/carbon_accounting/GB_T_32151_7_2023_STAGE_A.md) | 平板玻璃生产企业 | — | 当前输入未设置按热量直接采用综合 CO₂ 因子的燃料角色。 |
| [GB/T 32151.8—2023](../../specs/carbon_accounting/GB_T_32151_8_2023_STAGE_A.md) | 水泥生产企业 | `alternative_fuel_heat.factor` | 6.2.2.3、6.3.2.3、附录 E 式（E.1），PDF 第 15、18、43 页。附录 E 为条件候选。本批条目缺实际替代用途和边界依据。 |
| [GB/T 32151.9—2023](../../specs/carbon_accounting/GB_T_32151_9_2023_STAGE_A.md) | 陶瓷生产企业 | `fuel_from_energy.factor` | 6.2.2.3，PDF 第 12 页。综合值的组成证据待补。 |
| [GB/T 32151.10—2023](../../specs/carbon_accounting/GB_T_32151_10_2023_STAGE_A.md) | 化工生产企业 | — | 当前输入未设置按热量直接采用综合 CO₂ 因子的燃料角色。 |
| [GB/T 32151.11—2026](../../specs/carbon_accounting/GB_T_32151_11_2026_STAGE_A.md) | 煤炭生产企业 | — | 当前输入未设置按热量直接采用综合 CO₂ 因子的燃料角色。 |
| [GB/T 32151.12—2018](../../specs/carbon_accounting/GB_T_32151_12_2018_STAGE_A.md) | 纺织服装企业 | `fuel_from_energy.factor` | 5.2.2.3 式（4），PDF 第 8 页。综合值的组成证据待补。 |
| [GB/T 32151.13—2023](../../specs/carbon_accounting/GB_T_32151_13_2023_STAGE_A.md) | 独立焦化企业 | — | 当前输入未设置按热量直接采用综合 CO₂ 因子的燃料角色。 |
| [GB/T 32151.14—2023](../../specs/carbon_accounting/GB_T_32151_14_2023_STAGE_A.md) | 其他有色金属冶炼和压延加工企业 | `fuel_from_energy.factor` | 6.2.2.3.1 式（4），PDF 第 13～14 页。综合值的组成证据待补。 |
| [GB/T 32151.15—2023](../../specs/carbon_accounting/GB_T_32151_15_2023_STAGE_A.md) | 石油化工企业 | — | 当前输入未设置按热量直接采用综合 CO₂ 因子的燃料角色。 |
| [GB/T 32151.16—2023](../../specs/carbon_accounting/GB_T_32151_16_2023_STAGE_A.md) | 石油天然气生产企业 | — | 当前输入未设置按热量直接采用综合 CO₂ 因子的燃料角色。 |
| [GB/T 32151.17—2023](../../specs/carbon_accounting/GB_T_32151_17_2023_STAGE_A.md) | 氟化工企业 | — | 当前输入未设置按热量直接采用综合 CO₂ 因子的燃料角色。 |
| [GB/T 32151.18—2024](../../specs/carbon_accounting/GB_T_32151_18_2024_STAGE_A.md) | 锻造企业 | `fuel_from_energy.factor` | 6.2.2.3.1 式（4），PDF 第 11～12 页。综合值的组成证据待补。 |
| [GB/T 32151.19—2024](../../specs/carbon_accounting/GB_T_32151_19_2024_STAGE_A.md) | 热处理企业 | `main_fuel_from_energy.factor`、`auxiliary_fuel_from_energy.factor`、`ancillary_fuel_from_energy.factor` | 5.2.2.3.1 式（5），PDF 第 12～13 页。综合值的组成证据待补。 |
| [GB/T 32151.20—2024](../../specs/carbon_accounting/GB_T_32151_20_2024_STAGE_A.md) | 家具生产企业 | `fuel_from_energy.factor` | 6.2.2.5 式（4），PDF 第 11 页。综合值的组成证据待补。 |
| [GB/T 32151.21—2024](../../specs/carbon_accounting/GB_T_32151_21_2024_STAGE_A.md) | 铸造企业 | `fuel__measured_mass.factor`、`fuel__measured_gas.factor`、`fuel__fuel_energy.factor` | 6.2.2.3 式（4），PDF 第 15 页。综合值的组成证据待补。 |
| [GB/T 32151.22—2024](../../specs/carbon_accounting/GB_T_32151_22_2024_STAGE_A.md) | 畜禽养殖企业 | `fuel__measured_mass.factor`、`fuel__measured_gas.factor`、`fuel__fuel_energy.factor` | 5.2.2.3 式（4），PDF 第 13～14 页。综合值的组成证据待补。 |
| [GB/T 32151.23—2024](../../specs/carbon_accounting/GB_T_32151_23_2024_STAGE_A.md) | 种植业机构 | `fuel__measured_mass.factor`、`fuel__measured_gas.factor`、`fuel__fuel_energy.factor` | 5.2.2.3 式（4），PDF 第 13 页。综合值的组成证据待补。 |
| [GB/T 32151.24—2024](../../specs/carbon_accounting/GB_T_32151_24_2024_STAGE_A.md) | 电子设备制造企业 | `fuel_from_energy.factor` | 5.2.2.3.1 式（4），PDF 第 13 页。综合值的组成证据待补。 |
| [GB/T 32151.25—2024](../../specs/carbon_accounting/GB_T_32151_25_2024_STAGE_A.md) | 食品、烟草及酒、饮料和精制茶企业 | `fuel__measured_mass.factor`、`fuel__measured_gas.factor`、`fuel__fuel_energy.factor` | 5.2.2.3.1 式（4），PDF 第 13 页。综合值的组成证据待补。 |
| [GB/T 32151.27—2024](../../specs/carbon_accounting/GB_T_32151_27_2024_STAGE_A.md) | 陆上交通运输企业 | `measured_mass.factor`、`measured_gas.factor`、`solid_liquid_stock.factor`、`gas_stock.factor`、`mixed_mass.factor`、`mixed_gas.factor`、`passenger_turnover_liquid.factor`、`passenger_turnover_gas.factor`、`freight_turnover_liquid.factor`、`freight_turnover_gas.factor`、`fleet_distance_liquid.factor`、`fleet_distance_gas.factor` | 5.2.2.3 式（10），PDF 第 16 页。综合值的组成证据待补。 |
| [GB/T 32151.28—2024](../../specs/carbon_accounting/GB_T_32151_28_2024_STAGE_A.md) | 矿山企业 | — | 当前输入未设置按热量直接采用综合 CO₂ 因子的燃料角色。 |
| [GB/T 32151.29—2024](../../specs/carbon_accounting/GB_T_32151_29_2024_STAGE_A.md) | 机械设备制造企业 | — | 当前输入未设置按热量直接采用综合 CO₂ 因子的燃料角色。 |
| [GB/T 32151.30—2024](../../specs/carbon_accounting/GB_T_32151_30_2024_STAGE_A.md) | 水运企业 | — | 船舶燃料按质量使用 ship_fuel.factor（tCO₂/t），非船用燃料按组成参数。 |
| [GB/T 32151.31—2024](../../specs/carbon_accounting/GB_T_32151_31_2024_STAGE_A.md) | 木材加工企业 | — | 当前输入未设置按热量直接采用综合 CO₂ 因子的燃料角色。 |
| [GB/T 32151.32—2024](../../specs/carbon_accounting/GB_T_32151_32_2024_STAGE_A.md) | 涂料生产企业 | — | 当前输入未设置按热量直接采用综合 CO₂ 因子的燃料角色。 |
| [GB/T 32151.33—2025](../../specs/carbon_accounting/GB_T_32151_33_2025_STAGE_A.md) | 颜料生产企业 | — | 当前输入未设置按热量直接采用综合 CO₂ 因子的燃料角色。 |
| [GB/T 32151.34—2024](../../specs/carbon_accounting/GB_T_32151_34_2024_MAPPING.md) | 炭素材料生产企业 | — | 燃料含碳量按质量、体积或热量申报，再用碳氧化率与 44/12。综合因子无可匹配的公式角色。 |
| [GB/T 32151.35—2025](../../specs/carbon_accounting/GB_T_32151_35_2025_STAGE_A.md) | 玻璃纤维产品生产企业 | — | 当前输入未设置按热量直接采用综合 CO₂ 因子的燃料角色。 |
| [GB/T 32151.36—2024](../../specs/carbon_accounting/GB_T_32151_36_2024_STAGE_A.md) | 绝热材料生产企业 | — | 当前输入未设置按热量直接采用综合 CO₂ 因子的燃料角色。 |
| [GB/T 32151.37—2024](../../specs/carbon_accounting/GB_T_32151_37_2024_STAGE_A.md) | 烧结类墙体屋面及道路用建筑材料生产企业 | — | 当前输入未设置按热量直接采用综合 CO₂ 因子的燃料角色。 |
| [GB/T 32151.38—2024](../../specs/carbon_accounting/GB_T_32151_38_2024_STAGE_A.md) | 水泥制品生产企业 | — | 当前输入未设置按热量直接采用综合 CO₂ 因子的燃料角色。 |
| [GB/T 32151.39—2025](../../specs/carbon_accounting/GB_T_32151_39_2025_STAGE_A.md) | 建筑石膏生产企业 | — | 当前输入未设置按热量直接采用综合 CO₂ 因子的燃料角色。 |
| [GB/T 32151.40—2025](../../specs/carbon_accounting/GB_T_32151_40_2025_STAGE_A.md) | 建筑防水材料生产企业 | — | 当前输入未设置按热量直接采用综合 CO₂ 因子的燃料角色。 |
| [GB/T 32151.41—2024](../../specs/carbon_accounting/GB_T_32151_41_2024_STAGE_A.md) | 工业硅生产企业 | — | 当前输入未设置按热量直接采用综合 CO₂ 因子的燃料角色。 |
| [GB/T 32151.42—2024](../../specs/carbon_accounting/GB_T_32151_42_2024_STAGE_A.md) | 铜冶炼企业 | `fuel_heat.factor` | 6.2.2.3.1 式（4），PDF 第 15 页。综合值的组成证据待补。 |
| [GB/T 32151.43—2024](../../specs/carbon_accounting/GB_T_32151_43_2024_STAGE_A.md) | 铅冶炼企业 | `fuel_heat.factor` | 6.2.2.3.1 式（4），PDF 第 15 页。综合值的组成证据待补。 |
| [GB/T 32151.44—2024](../../specs/carbon_accounting/GB_T_32151_44_2024_STAGE_A.md) | 锌冶炼企业 | `fuel_heat.factor` | 6.2.2.3.1 式（4），PDF 第 15 页。综合值的组成证据待补。 |
| [GB/T 32151.45—2024](../../specs/carbon_accounting/GB_T_32151_45_2024_STAGE_A.md) | 磷酸及磷酸盐企业 | `fuel_heat.factor` | 6.2.2.3.1 式（4），PDF 第 14 页。综合值的组成证据待补。 |
| [GB/T 32151.46—2024](../../specs/carbon_accounting/GB_T_32151_46_2024_STAGE_A.md) | 废弃电池处理处置企业 | `fuel_heat.factor` | 6.2.2.3.1 式（4），PDF 第 14 页。综合值的组成证据待补。 |
| [GB/T 32151.47—2024](../../specs/carbon_accounting/GB_T_32151_47_2024_STAGE_A.md) | 化纤生产企业 | `fuel_heat.factor` | 6.2.2.3 式（4），PDF 第 13～14 页。综合值的组成证据待补。 |
| [GB/T 32151.48—2026](../../specs/carbon_accounting/GB_T_32151_48_2026_STAGE_A.md) | 城镇燃气供应企业 | `fuel_heat.factor` | 6.2.2.1 式（4），PDF 第 16 页。综合值的组成证据待补。 |
| [GB/T 32151.49—2026](../../specs/carbon_accounting/GB_T_32151_49_2026_STAGE_A.md) | 废弃物填埋处理企业 | `fuel_heat.factor` | 6.2.2.3 式（4），PDF 第 14 页。综合值的组成证据待补。 |
| [GB/T 32151.50—2025](../../specs/carbon_accounting/GB_T_32151_50_2025_STAGE_A.md) | 冷库运营企业 | `fuel_heat.factor` | 5.2.2.4，PDF 第 12 页。综合值的组成证据待补。 |
| [GB/T 32151.51—2025](../../specs/carbon_accounting/GB_T_32151_51_2025_STAGE_A.md) | 冲压企业 | `fuel_heat.factor` | 6.2.2.3.1 式（4），PDF 第 14 页。综合值的组成证据待补。 |
| [GB/T 32151.52—2025](../../specs/carbon_accounting/GB_T_32151_52_2025_STAGE_A.md) | 日用陶瓷企业 | `fuel_heat.factor` | 6.2.2.3 式（5），PDF 第 14 页。综合值的组成证据待补。 |
| [GB/T 32151.54—2025](../../specs/carbon_accounting/GB_T_32151_54_2025_STAGE_A.md) | 工业硫酸企业 | — | 当前输入未设置按热量直接采用综合 CO₂ 因子的燃料角色。 |

软件决定沿用问题 GHG-POL-NCSC-001。正式采用须核验与版次公式角色匹配的燃料身份、气体、活动基准与边界。[标准问题台账](../../STANDARD_ISSUES_REGISTER.md#ghg-pol-ncsc-001--全产品缺省排放因子采用国家因子库)
