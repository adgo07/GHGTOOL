# 2026 年国家库煤炭燃烧二氧化碳原表核对

2026 年 11 月 30 日收到的官网截图显示，数据发布年份为 2026，所选范围为行业企业排放因子、其他核算场景、按排放源类别、能源活动、化石燃料燃烧、煤炭、二氧化碳。本表转录该页面的「燃料类型」和「因子」列。原始截图保存在本地验收证据目录，未裁切原件的 SHA-256 为 `02ae822addeadbe9ff5f69ca0e733ea378a4134d00b80da0e59f46640fd60ac9`，大小为 379323 字节。仓库保留表格转录和官网定位。[国家温室气体排放因子数据库](https://data.ncsc.org.cn/factories/indexMod/indexModIlibrary?templateName=行业企业排放因子&templateId=3&scenario=other)

| 官网行序 | 燃料类型 | 因子（tCO₂/TJ） | 软件核验标识 |
| --- | --- | ---: | --- |
| 1 | 电煤 | 96.2 | `NCSC-2026-OTHER-COAL-POWER-CO2` |
| 2 | 无烟煤 | 98.3 | `NCSC-2026-OTHER-COAL-ANTHRACITE-CO2` |
| 3 | 炼焦烟煤 | 94.6 | `NCSC-2026-OTHER-COAL-COKING-BITUMINOUS-CO2` |
| 4 | 一般烟煤 | 94.6 | `NCSC-2026-OTHER-COAL-GENERAL-BITUMINOUS-CO2` |
| 5 | 褐煤 | 101.2 | `NCSC-2026-OTHER-COAL-LIGNITE-CO2` |
| 6 | 煤制品 | 97.5 | `NCSC-2026-OTHER-COAL-COAL-PRODUCTS-CO2` |
| 7 | 焦炭 | 107.1 | `NCSC-2026-OTHER-COAL-COKE-CO2` |
| 8 | 焦炉煤气 | 44.4 | `NCSC-2026-OTHER-COAL-COKE-OVEN-GAS-CO2` |
| 9 | 高炉煤气 | 259.6 | `NCSC-2026-OTHER-COAL-BLAST-FURNACE-GAS-CO2` |
| 10 | 转炉煤气 | 181.9 | `NCSC-2026-OTHER-COAL-CONVERTER-GAS-CO2` |
| 11 | 其他煤气 | 44.4 | `NCSC-2026-OTHER-COAL-OTHER-COAL-GAS-CO2` |

电煤详情标明本土化数据，来源为经核查的全国碳排放权交易市场火电企业实测数据，提供方为国家应对气候变化战略研究和国际合作中心。图中对应因子的变异系数为 3.4%。2026-11-30 补充逐项打开其余十项详情，十项分别标明来源为《2006 年 IPCC 清单指南》，提供方为国家应对气候变化战略研究和国际合作中心摘录。十一项活动数据年均未显示。附逐项核验回执在本地 `.accept-tmp/ncsc-evidence/combustion-119-details-2026.csv`，原件 SHA-256 为 `16cdb3afedfd2a901b5f4e6568f8ebd5b1847b149edf7d565605fd08f2ba26cd`。原始截图保留表值的先期独立核验。

11 项以 `tCO₂/TJ` 原单位记入离线浏览资料。其中两组数值相同，保留各自燃料身份。原表的低位发热量与变异系数是另外的列。当前浏览资料没有行业公式绑定，正式核算仍按既有来源准入规则校验。[国家库浏览资产](../../packages/standards/national_default_factors.json)
