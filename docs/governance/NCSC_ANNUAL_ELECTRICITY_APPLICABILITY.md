# 国家库电力消费二氧化碳因子的年度核算适用性

本表逐版核对 51 个年度行业版次的 96 个电力公式角色及方向。正式映射覆盖 51 版和 95 个角色及方向，共 1131 个绑定。第 41 部分的独立输出电力因子需补原始选用口径。通则和炭素企业的计算及证据单独核对。

## 原表和实际选用

- 国家库「其他核算场景／行业企业排放因子／净购入电力与热力／电力消费」原表分全国、区域、省级地理平均、扣除市场化非化石电量的全国平均以及全国化石能源电力。2026 发布版含 2023 活动数据年的 40 条，2025 发布版含 2021 和 2022 活动数据年的 80 条。国家库逐值详情与三份官方公告配对。2023 年全国地理平均是 0.5306 kgCO₂/kWh，市场残余为 0.6096，全国化石能源电力为 0.8273。原单位按同物理量换算到 tCO₂/MWh 时数值不变。企业采购范围及报告方法决定应选哪一种。[国家库原表](https://data.ncsc.org.cn/factories/indexMod/indexModIlibrary?templateName=行业企业排放因子&templateId=3&scenario=other) · [2023 年附件表 1～5](https://www.mee.gov.cn/xxgk2018/xxgk/xxgk01/202512/W020251231726284332528.pdf) · [生态环境部口径说明](https://www.mee.gov.cn/ywdt/zbft/202601/t20260105_1139911.shtml)
- 2026-11-30 复核生态环境部公开目录。同口径的最近公告为 2025 年第 47 号，由生态环境部与国家统计局于 2025-12-31 发布 2023 活动数据年的电力消费 CO₂ 因子。后查获的 2024 电力碳足迹公告用于产品全生命周期，单位为 CO₂ 当量。国家库第一版于 2025-01-10 上线，第二版于 2026-03-01 发布。[公开目录](https://www.mee.gov.cn/xxgk2018/203/214/index_6700.html) · [2025 年第 47 号公告](https://www.mee.gov.cn/xxgk2018/xxgk/xxgk01/202512/t20251231_1139517.html) · [2024 电力碳足迹公告](https://www.mee.gov.cn/xxgk2018/xxgk/xxgk01/202510/t20251024_1130734.html) · [国家库第一版](https://www.mee.gov.cn/ywgz/ydqhbh/wsqtkz/202501/t20250110_1100380.shtml) · [国家库第二版](https://www.mee.gov.cn/ywgz/ydqhbh/wsqtkz/202603/t20260301_1145117.shtml)
- 标准明确采用最新公布的，按正式计算或历史复算的时点选最新同口径公告。公告已更新、对应国家库版本尚未上线时停在缺项，包括 2025-12-31 至 2026-02-28。标准仅规定相应年度供电因子的，按完整核算年度匹配。报告记录保持核算年度、标准版本、因子活动数据年、原公告发布日期、国家库版次及可用日、采用时点和来源可追踪。
- 行业原文明确采用旧六区时，华北、东北、华东、西北、南方与官方 2021～2023 年的地理范围相符。旧华中包含四川、重庆。新华中仅含河南、湖北、湖南、江西，四川、重庆转为西南。表中旧六区入口仅允许五个地理边界相同的区域。原文只要求相应区域、没有固化旧六区时，按现行七区的实际区域选择。[旧六区官方边界表 4](https://english.mee.gov.cn/Resources/standards/others1/others3/201603/W020160303513874078931.pdf) · [现行七区官方边界表 1](https://www.mee.gov.cn/xxgk2018/xxgk/xxgk01/202404/W020240412827267566470.pdf) · [统计方法延续说明](https://www.mee.gov.cn/xxgk2018/xxgk/xxgk01/202512/t20251231_1139517.html)
- 2025 版国库“供电企业／输配电引起的二氧化碳排放”的四张行业表与同年按源表的 78 个数据格一致；2026 版“电网企业”五张行业表与 2023 年按源表的 40 格一致。第 2 部分使用同报告年、同边界的区域平均值，2021、2022、2023 年分别开放。企业填写省级边界匹配对应区域，填写的区域须与省级边界一致。内蒙古需明确蒙东或蒙西边界。CO₂ 质量率换算为 tCO₂/MWh 后，由式（3）的 GWP＝1 实施表征。全国、省级、市场剩余及电力碳足迹按各自用途使用。 [首版供电企业原表](ncsc-source/grid-transmission-2025.csv) · [第二版电网企业原表](ncsc-source/grid-transmission-2026.csv) · [官方区域平均方法](https://www.mee.gov.cn/xxgk2018/xxgk/xxgk01/202404/W020240412827267566470.pdf)
- 年度工作簿或应用表单保留实际计量的购入、输出或生产净用电分行，并填对应地域和「国家库」取值依据。规则指定全国的填写「全国」。多个方向各自按本版公式查找。备注和手填的因子值无法替代所选版本。部分版次还须填写「电力核算口径」。普通地理平均与市场剩余网电按原文分开。规定附录统一采用全国残余因子的版次直接选择市场剩余网电。其他市场化支路须在采购表分列已结算非化石电量和剩余用电，填合同、结算凭证及绿证编号。原文允许的未并网直供按实际证明取零。煤炭版兜底须填写供方无适用实测值的依据。软件读取旧 V3 工作簿，选择已分口径的国家库项时提示补填相应信息。

## 逐版来源与方向

下表明确列出每个年度角色和方向。国家库电力质量因子以 tCO₂/MWh 采用，第 2 部分线损由式（3）表征为 tCO₂e。

| 版次 | 电力角色和方向 | 同口径生产映射 | 原文定位与证据 |
| --- | --- | --- | --- |
| [GB/T 32151.1—2015](../../specs/carbon_accounting/GB_T_32151_1_2015_STAGE_A.md) | `purchased_power.factor`（购入） | 同期年度，5 个区域 | 5.2.4.1、5.2.4.3，PDF 第10页。购入电力按企业生产地选取原六区域的同期供电因子。 |
| [GB/T 32151.2—2015](../../specs/carbon_accounting/GB_T_32151_2_2015_STAGE_A.md) | `header.electricity_factor`（输配电线损） | 同一报告年，5 个区域 | 5.2.3.1～5.2.3.2，PDF 第7页。国家库按行业明确展示输配电用途。只接同边界的华北、东北、华东、西北和南方。式（3）以 CO₂ GWP＝1 表征。 |
| [GB/T 32151.3—2015](../../specs/carbon_accounting/GB_T_32151_3_2015_STAGE_A.md) | `bought_power.factor`（购入）/`sold_power.factor`（输出） | 公布最新，5 个区域 | 5.2.5.1、5.2.5.3，PDF 第9～10页。以企业生产地六区域划分，购入和输出共用最近公布的同边界区域平均。 |
| [GB/T 32151.4—2026](../../specs/carbon_accounting/GB_T_32151_4_2026_STAGE_A.md) | `bought_power.factor`（购入）/`sold_power.factor`（输出） | 按原文分口径 | 6.2.4.1～6.2.4.5，PDF 第12～14页。电网普通支路允许全国、区域或省级，按实际购出电网适用地域。 附录 D.1，PDF 第24页。按标准分行核对已结算市场化非化石电量，剩余购入部分用全国残余因子。 |
| [GB/T 32151.5—2026](../../specs/carbon_accounting/GB_T_32151_5_2026_STAGE_A.md) | `bought_power.factor`（购入）/`sold_power.factor`（输出） | 按原文分口径 | 5.2.4.1～5.2.4.3，PDF 第16～17页。普通电力可采用官方公布的全国电力平均。 附录 B.1，PDF 第26页。按标准分行核对已结算市场化非化石电量，剩余购入部分用全国残余因子。 |
| [GB/T 32151.6—2015](../../specs/carbon_accounting/GB_T_32151_6_2015_STAGE_A.md) | `bought_power.factor`（购入）/`sold_power.factor`（输出） | 同期年度，5 个区域 | 5.2.3.1、5.2.3.3，PDF 第8～9页。购入和输出按企业生产地选取同边界的同期六区域供电因子。 |
| [GB/T 32151.7—2023](../../specs/carbon_accounting/GB_T_32151_7_2023_STAGE_A.md) | `bought_power.factor`（购入）/`sold_power.factor`（输出）/`production_power.factor`（公式独立） | 公布最新，全国 | 6.2.4.1、6.2.4.3、6.3.4.3，PDF 第16、18页。购入、输出与平板玻璃净用电分别使用同一全国因子。外购绿电单列。 |
| [GB/T 32151.8—2023](../../specs/carbon_accounting/GB_T_32151_8_2023_STAGE_A.md) | `bought_power.factor`（购入）/`sold_power.factor`（输出）/`production_power.factor`（公式独立） | 公布最新，全国 | 6.2.4.1、6.2.4.3、6.3.4.3，PDF 第16～18页。购入、输出及熟料净用电分别使用同一全国因子。外购绿电单列。 |
| [GB/T 32151.9—2023](../../specs/carbon_accounting/GB_T_32151_9_2023_STAGE_A.md) | `bought_power.factor`（购入）/`sold_power.factor`（输出） | 公布最新，全国 | 6.2.4.1、6.2.4.3，PDF 第13～14页。购入和输出共用全国统一电网平均因子。 |
| [GB/T 32151.10—2023](../../specs/carbon_accounting/GB_T_32151_10_2023_STAGE_A.md) | `power_in.factor`（购入）/`power_out.factor`（输出） | 公布最新，全国 | 6.2.5.1、6.2.5.3，PDF 第22～23页。购入和输出使用全国统一电网平均因子。 |
| [GB/T 32151.11—2026](../../specs/carbon_accounting/GB_T_32151_11_2026_STAGE_A.md) | `power_in.factor`（购入）/`power_out.factor`（输出） | 按原文分口径 | 6.2.6.1、6.2.6.3，PDF 第28～29页。供电单位实测优先，填报无适用实测的依据后可选全国平均。 6.2.6.3、附录 D.1，PDF 第29、48页。按标准分行核对已结算市场化非化石电量，剩余购入部分用全国残余因子。 |
| [GB/T 32151.12—2018](../../specs/carbon_accounting/GB_T_32151_12_2018_STAGE_A.md) | `bought_power.factor`（购入）/`sold_power.factor`（输出） | 按报告期与地域 | 5.2.5.1、5.2.5.3，PDF 第10～11页。购入及输出采用国家主管部门公布的同期电网因子，按实际适用地域选。 |
| [GB/T 32151.13—2023](../../specs/carbon_accounting/GB_T_32151_13_2023_STAGE_A.md) | `bought_power.factor`（购入）/`sold_power.factor`（输出） | 公布最新，全国 | 6.2.5.1、6.2.5.3，PDF 第18～19页。购入和输出使用全国统一电网平均因子。 |
| [GB/T 32151.14—2023](../../specs/carbon_accounting/GB_T_32151_14_2023_STAGE_A.md) | `bought_power.factor`（购入）/`sold_power.factor`（输出） | 公布最新，全国 | 6.2.5.1、6.2.5.3，PDF 第15～16页。购入和输出使用全国统一电网平均因子。 |
| [GB/T 32151.15—2023](../../specs/carbon_accounting/GB_T_32151_15_2023_STAGE_A.md) | `power_in.factor`（购入）/`power_out.factor`（输出） | 公布最新，全国 | 6.2.6.1、6.2.6.3，PDF 第24～25页。购入和输出使用全国统一电网平均因子。 |
| [GB/T 32151.16—2023](../../specs/carbon_accounting/GB_T_32151_16_2023_STAGE_A.md) | `power_in.factor`（购入）/`power_out.factor`（输出） | 公布最新，全国 | 6.2.14.1、6.2.14.3，PDF 第26～27页。购入和输出使用全国统一平均因子。 |
| [GB/T 32151.17—2023](../../specs/carbon_accounting/GB_T_32151_17_2023_STAGE_A.md) | `bought_power.factor`（购入）/`sold_power.factor`（输出） | 公布最新，全国 | 6.2.4.1、6.2.4.3，PDF 第19～20页。购入和输出使用全国电网平均因子。 |
| [GB/T 32151.18—2024](../../specs/carbon_accounting/GB_T_32151_18_2024_STAGE_A.md) | `bought_power.factor`（购入） | 公布最新，全国 | 6.2.3.1、6.2.3.3，PDF 第12页。仅购入电力。 |
| [GB/T 32151.19—2024](../../specs/carbon_accounting/GB_T_32151_19_2024_STAGE_A.md) | `main_bought_power.factor`（购入）/`auxiliary_bought_power.factor`（购入）/`ancillary_bought_power.factor`（购入） | 公布最新，全国 | 5.2.4.1、5.2.4.3，PDF 第13～14页。主要、辅助、附属生产系统分别计算购入电力。 |
| [GB/T 32151.20—2024](../../specs/carbon_accounting/GB_T_32151_20_2024_STAGE_A.md) | `bought_power.factor`（购入） | 按原文分口径 | 6.2.4.3，PDF 第12页。推荐六区区域优先。同边界仅华北、东北、华东、西北、南方，按本次核算年度。 附录 D.1，PDF 第24页。按标准分行核对已结算市场化非化石电量，剩余购入部分用全国残余因子。 6.2.4.3，PDF 第12页。旧华中与现有国家库区域均非同边界。按原文确认实际旧华中和无同边界因子，再采用最近全国平均。 |
| [GB/T 32151.21—2024](../../specs/carbon_accounting/GB_T_32151_21_2024_STAGE_A.md) | `purchased_power__metered.factor`（购入）/`exported_power__metered.factor`（输出） | 公布最新，全国 | 6.2.4.1、6.2.4.3，PDF 第16～17页。购入和输出采用最近公布的全国统一电网平均因子。 |
| [GB/T 32151.22—2024](../../specs/carbon_accounting/GB_T_32151_22_2024_STAGE_A.md) | `purchased_power__metered.factor`（购入）/`exported_power__metered.factor`（输出） | 公布最新，全国 | 5.2.7.1、5.2.7.3，PDF 第18～19页。购入和输出共用两部门最新发布全国平均因子。 |
| [GB/T 32151.23—2024](../../specs/carbon_accounting/GB_T_32151_23_2024_STAGE_A.md) | `purchased_power__metered.factor`（购入）/`exported_power__metered.factor`（输出） | 公布最新，全国 | 5.2.5.1、5.2.5.3，PDF 第16～17页。购入和输出共用两部门最新发布全国平均因子。 |
| [GB/T 32151.24—2024](../../specs/carbon_accounting/GB_T_32151_24_2024_STAGE_A.md) | `bought_power.factor`（购入）/`sold_power.factor`（输出） | 公布最新，全国 | 5.2.4.1、5.2.4.3，PDF 第15～16页。购入和输出使用两部门最新发布的全国平均。 |
| [GB/T 32151.25—2024](../../specs/carbon_accounting/GB_T_32151_25_2024_STAGE_A.md) | `purchased_power__metered.factor`（购入）/`exported_power__metered.factor`（输出） | 公布最新，全国 | 5.2.5.1、5.2.5.3，PDF 第16～17页。购入和输出共用两部门最新发布全国平均因子。 |
| [GB/T 32151.27—2024](../../specs/carbon_accounting/GB_T_32151_27_2024_STAGE_A.md) | `power_metered.factor`（购入）/`power_metered.factor`（输出） | 公布最新，全国 | 5.2.4.1、5.2.4.3，PDF 第16～18页。购入、输出分别列报并共用两部门最新发布全国平均因子。 |
| [GB/T 32151.28—2024](../../specs/carbon_accounting/GB_T_32151_28_2024_STAGE_A.md) | `bought_power.factor`（购入）/`sold_power.factor`（输出） | 公布最新，全国 | 5.2.5.1、5.2.5.3，PDF 第15～16页。购入和输出使用两部门最新发布全国平均因子。 |
| [GB/T 32151.29—2024](../../specs/carbon_accounting/GB_T_32151_29_2024_STAGE_A.md) | `power_in.factor`（购入）/`power_out.factor`（输出） | 公布最新，全国 | 5.2.4.1、5.2.4.3，PDF 第15～17页。购入和输出共用两部门最新发布全国平均因子。 |
| [GB/T 32151.30—2024](../../specs/carbon_accounting/GB_T_32151_30_2024_STAGE_A.md) | `power_in.factor`（购入）/`power_out.factor`（输出） | 公布最新，全国 | 5.2.3.1、5.2.3.3，PDF 第14～15页。购入和输出共用最近公布的全国统一电网平均因子。 |
| [GB/T 32151.31—2024](../../specs/carbon_accounting/GB_T_32151_31_2024_STAGE_A.md) | `power_in.factor`（购入）/`power_out.factor`（输出） | 按原文分口径 | 4.1、6.2.4.1～6.2.4.3，PDF 第11、16页。全国网电普通支路，绿电直接扣减另据其实际计量和报告方式。 |
| [GB/T 32151.32—2024](../../specs/carbon_accounting/GB_T_32151_32_2024_STAGE_A.md) | `power_in.factor`（购入）/`power_out.factor`（输出） | 按原文分口径 | 第4章、6.2.4.3，PDF 第10、23～24页。全国统一网电普通支路。涉及非化石的报告主体按通则另核。 |
| [GB/T 32151.33—2025](../../specs/carbon_accounting/GB_T_32151_33_2025_STAGE_A.md) | `power_in.factor`（购入）/`power_out.factor`（输出） | 公布最新，全国 | 6.2.6.1、6.2.6.3，PDF 第23～24页。购入和输出共用最近公布的全国统一电网平均因子。 |
| [GB/T 32151.35—2025](../../specs/carbon_accounting/GB_T_32151_35_2025_STAGE_A.md) | `power_in.factor`（购入）/`power_out.factor`（输出） | 按原文分口径 | 6.4.2.2、6.5.1、附录 E.1，PDF 第15、33页。原文直接采用扣除市场化非化石电量的全国口径。 |
| [GB/T 32151.36—2024](../../specs/carbon_accounting/GB_T_32151_36_2024_STAGE_A.md) | `power_in.factor`（购入）/`power_out.factor`（输出） | 按原文分口径 | 6.4.2.2、6.5.1、附录 E.1，PDF 第15～16、37页。原文直接采用扣除市场化非化石电量的全国口径。 |
| [GB/T 32151.37—2024](../../specs/carbon_accounting/GB_T_32151_37_2024_STAGE_A.md) | `power_in.factor`（购入）/`power_out.factor`（输出） | 按原文分口径 | 6.5.2.2、6.6.2.2、附录 F.1，PDF 第15、34页。原文直接采用扣除市场化非化石电量的全国口径。 |
| [GB/T 32151.38—2024](../../specs/carbon_accounting/GB_T_32151_38_2024_STAGE_A.md) | `power_in.factor`（购入）/`power_out.factor`（输出） | 按原文分口径 | 6.3.2.2、6.4.1、附录 E.1，PDF 第14、27页。原文直接采用扣除市场化非化石电量的全国口径。 |
| [GB/T 32151.39—2025](../../specs/carbon_accounting/GB_T_32151_39_2025_STAGE_A.md) | `power_in.factor`（购入） | 按原文分口径 | 6.3.2.2、附录 D.1，PDF 第13、22页。原文直接采用扣除市场化非化石电量的全国口径。 |
| [GB/T 32151.40—2025](../../specs/carbon_accounting/GB_T_32151_40_2025_STAGE_A.md) | `power_in.factor`（购入）/`power_out.factor`（输出） | 按原文分口径 | 6.3.2.2、6.4.1、附录 E.1，PDF 第14、31页。原文直接采用扣除市场化非化石电量的全国口径。 |
| [GB/T 32151.41—2024](../../specs/carbon_accounting/GB_T_32151_41_2024_STAGE_A.md) | `bought_power.factor`（购入）/`sold_power.factor`（输出） | 仅购入，输出待核 | 5.2.4.3.1，PDF 第15页。购入普通网电采用生态环境部最新公布的国网平均。输出使用独立因子，尚未给出同口径证据。 5.2.4.3.1～5.2.4.3.2，PDF 第15页，与生态环境部官方口径说明。按标准分行核对已结算市场化非化石电量，剩余购入部分用全国残余因子。 |
| [GB/T 32151.42—2024](../../specs/carbon_accounting/GB_T_32151_42_2024_STAGE_A.md) | `power_in.factor`（购入）/`power_out.factor`（输出） | 按原文分口径 | 6.2.4.3、表 C.3，PDF 第17～18、28页。未涉及外购非化石电量，采用最新全国平均。 附录 D.1，PDF 第31页。按标准分行核对已结算市场化非化石电量，剩余购入部分用全国残余因子。 |
| [GB/T 32151.43—2024](../../specs/carbon_accounting/GB_T_32151_43_2024_STAGE_A.md) | `power_in.factor`（购入）/`power_out.factor`（输出） | 按原文分口径 | 6.2.4.3、表 C.3，PDF 第18、29页。未涉及外购非化石电量，采用最新全国平均。 附录 D.1，PDF 第33页。按标准分行核对已结算市场化非化石电量，剩余购入部分用全国残余因子。 |
| [GB/T 32151.44—2024](../../specs/carbon_accounting/GB_T_32151_44_2024_STAGE_A.md) | `power_in.factor`（购入）/`power_out.factor`（输出） | 按原文分口径 | 6.2.4.3、表 C.3，PDF 第18、30页。未涉及外购非化石电量，采用最新全国平均。 附录 D.1，PDF 第34页。按标准分行核对已结算市场化非化石电量，剩余购入部分用全国残余因子。 |
| [GB/T 32151.45—2024](../../specs/carbon_accounting/GB_T_32151_45_2024_STAGE_A.md) | `power_in.factor`（购入）/`power_out.factor`（输出） | 公布最新，7 个区域 | 6.2.4.1、6.2.4.3，PDF 第17～18页。分别核算购入和输出电力，采用最近公布的相应区域电网数据。 |
| [GB/T 32151.46—2024](../../specs/carbon_accounting/GB_T_32151_46_2024_STAGE_A.md) | `power_in.factor`（购入） | 公布最新，7 个区域 | 6.2.4.1、6.2.4.3，PDF 第17～18页。购入电力采用最近公布的相应区域电网数据。 |
| [GB/T 32151.47—2024](../../specs/carbon_accounting/GB_T_32151_47_2024_STAGE_A.md) | `power_in.factor`（购入）/`power_out.factor`（输出） | 按原文分口径 | 6.2.4.3，PDF 第15页。普通网电可选全国、区域或省级，或者自备电厂实测依据。 附录 D.1，PDF 第27页。按标准分行核对已结算市场化非化石电量，剩余购入部分用全国残余因子。 |
| [GB/T 32151.48—2026](../../specs/carbon_accounting/GB_T_32151_48_2026_STAGE_A.md) | `power_in.factor`（购入）/`power_out.factor`（输出） | 按原文分口径 | 6.2.8.3，PDF 第21页。未涉及非化石电力，采用两部门最新全国平均。 规范性非化石电力附录，PDF 第40页。按标准分行核对已结算市场化非化石电量，剩余购入部分用全国残余因子。 |
| [GB/T 32151.49—2026](../../specs/carbon_accounting/GB_T_32151_49_2026_STAGE_A.md) | `power_in.factor`（购入）/`power_out.factor`（输出） | 按原文分口径 | 6.2.4.3，PDF 第17页。未涉及非化石电力，采用两部门最新全国平均。 附录 D.1，PDF 第25页。按标准分行核对已结算市场化非化石电量，剩余购入部分用全国残余因子。 |
| [GB/T 32151.50—2025](../../specs/carbon_accounting/GB_T_32151_50_2025_STAGE_A.md) | `power_in.factor`（购入）/`power_out.factor`（输出） | 按原文分口径 | 5.2.4.3，PDF 第13页。未涉及非化石电力，采用两部门最新全国平均。 附录 E.1，PDF 第27页。按标准分行核对已结算市场化非化石电量，剩余购入部分用全国残余因子。 |
| [GB/T 32151.51—2025](../../specs/carbon_accounting/GB_T_32151_51_2025_STAGE_A.md) | `power_in.factor`（购入） | 按原文分口径 | 6.2.3.3，PDF 第14页。网电普通支路采用最近公布的全国统一网电平均。 附录 D.1，PDF 第26页。按标准分行核对已结算市场化非化石电量，剩余购入部分用全国残余因子。 |
| [GB/T 32151.52—2025](../../specs/carbon_accounting/GB_T_32151_52_2025_STAGE_A.md) | `power_in.factor`（购入） | 公布最新，全国 | 6.2.4.1、6.2.4.3 与表 C.2，PDF 第15、20页。购入电力采用国家主管部门最新全国平均值，外购绿电另报告。 |
| [GB/T 32151.54—2025](../../specs/carbon_accounting/GB_T_32151_54_2025_STAGE_A.md) | `power_in.factor`（购入） | 公布最新，全国 | 6.2.4.1 式（5），PDF 第14页。购入网电采用国家主管部门最新全国平均值。公式规定的余热发电、绿电及有绿证购电按零。 |

核对和取值遵循 [GHG-POL-NCSC-001](../../STANDARD_ISSUES_REGISTER.md#ghg-pol-ncsc-001--全产品缺省排放因子采用国家因子库)。[生产因子与适用映射](../../packages/standards/national_default_factors.json) · [年度候选原表](NCSC_ANNUAL_MATCHING_DRAFT.json)
