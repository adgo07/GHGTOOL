# 年度国家库匹配草表

[逐版候选 JSON](NCSC_ANNUAL_MATCHING_DRAFT.json)仅列运行时可以查询国家库的位置，覆盖 51 个年度版次。旧演算、原标准缺省值和国家库候选的来源核对见[年度输入覆盖对账](NCSC_ANNUAL_INPUT_COVERAGE.md)及[主审计](NCSC_FACTOR_AUDIT.md)。本草表不含已获批准的条目绑定和因子数值。

每次映射应核对版本、表及行定位、气体、活动主体、公式角色、单位、报告期间、适用地域和方向。没有完整记录时保留待核。官网确有条目但这些维度不符时，明确记录口径不符。JSON 中空的对象表示等待逐条确定条目适用对象。空方向为当前 Resolver 的精确无方向槽。热力以 `heat` 为对象，购入、输出分开核。电力以 `electricity` 为对象，地域取可核实的适用发布范围，省、区域及全国不得交叉借用。官网发布年份不得冒充因子的活动基准年份。

火电煤炭综合 CO₂ 燃烧因子和 GB/T 32151.1—2015 的单位热值含碳量（tC/GJ）、碳氧化率分属不同公式角色。综合因子即使可做 TJ 到 GJ 的量纲换算，也须保留原工艺适用对象和原分母，不能填入两项燃煤参数。外部已核分项、实测必填的磷矿、固定化学计量系数和合规零因子不列为国家库候选。

## 电网候选索引

电网企业第 2 部分为省级企业线损核算，标准要求选六区域公布的区域供电因子，年度槽单位为 `tCO₂e/MWh`。发电企业第 1 部分的购电槽为六区域供电，槽单位为 `tCO₂/MWh`。二者都须复核发布区域和供电边界。电力消费全国平均、电网环节供电、扣除市场化非化石电量、电力生命周期碳足迹及专用生产线分别核对。生产线槽的空方向也不得用于外购或外送数据。

| 字段 role | 方向 | 软件采用单位 | 地域输入 | 版次（部分.年份） |
| --- | --- | --- | --- | --- |
| `ancillary_bought_power.factor` | purchase | tCO₂/MWh | `factor_region` | 19.2024 |
| `auxiliary_bought_power.factor` | purchase | tCO₂/MWh | `factor_region` | 19.2024 |
| `bought_power.factor` | purchase | tCO₂/MWh | `factor_region` | 3.2015、4.2026、5.2026、6.2015、7.2023、8.2023、9.2023、12.2018、13.2023、14.2023、17.2023、18.2024、20.2024、24.2024、28.2024、41.2024 |
| `exported_power__metered.factor` | export | tCO₂/MWh | `factor_region` | 21.2024、22.2024、23.2024、25.2024 |
| `header.electricity_factor` | 无 | tCO₂e/MWh | `factor_region` | 2.2015 |
| `main_bought_power.factor` | purchase | tCO₂/MWh | `factor_region` | 19.2024 |
| `power_in.factor` | purchase | tCO₂/MWh | `factor_region` | 10.2023、11.2026、15.2023、16.2023、29.2024、30.2024、31.2024、32.2024、33.2025、35.2025、36.2024、37.2024、38.2024、39.2025、40.2025、42.2024、43.2024、44.2024、45.2024、46.2024、47.2024、48.2026、49.2026、50.2025、51.2025、52.2025、54.2025 |
| `power_metered.factor` | export | tCO₂/MWh | `factor_region` | 27.2024 |
| `power_metered.factor` | purchase | tCO₂/MWh | `factor_region` | 27.2024 |
| `power_out.factor` | export | tCO₂/MWh | `factor_region` | 10.2023、11.2026、15.2023、16.2023、29.2024、30.2024、31.2024、32.2024、33.2025、35.2025、36.2024、37.2024、38.2024、40.2025、42.2024、43.2024、44.2024、45.2024、47.2024、48.2026、49.2026、50.2025 |
| `production_power.factor` | 无 | tCO₂/MWh | `factor_region` | 7.2023、8.2023 |
| `purchased_power.factor` | purchase | tCO₂/MWh | `region` | 1.2015 |
| `purchased_power__metered.factor` | purchase | tCO₂/MWh | `factor_region` | 21.2024、22.2024、23.2024、25.2024 |
| `sold_power.factor` | export | tCO₂/MWh | `factor_region` | 3.2015、4.2026、5.2026、6.2015、7.2023、8.2023、9.2023、12.2018、13.2023、14.2023、17.2023、24.2024、28.2024、41.2024 |
