# 国家库 2026 版工业生产过程和产品使用因子

2026-11-30 通过[国家因子库](https://data.ncsc.org.cn/factories/index)查看其他核算场景的行业企业排放因子。沿「按排放源类别 → 工业生产过程和产品使用」逐项打开所列 11 表的 41 个数值。原生转录文件 `.accept-tmp/ncsc-evidence/process-2026.csv` 的 SHA-256 为 `bf34d0b61083eef5725cdaaf9388cfb3675601c6bf47abe613473e331cbc659c`。[国家库第二版发布公告](https://www.mee.gov.cn/ywgz/ydqhbh/wsqtkz/202603/t20260301_1145117.shtml)

索引保留详情的对象、原值和原单位、变异系数、来源说明和已显示的提供方。国库版次公布于 2026-03-01。官网详情的独立数据年为空，平板玻璃行的 2022、2023 年仅保留在调研来源说明。生产索引的逐项实查日期为 2026-11-30。

GB/T 32151.34—2024 的 5.2.5.2 式（10）把整剂净耗量、纯碳酸盐质量分数、完全转化的分子质量比与实际或规定的转化率分别处理。国家库将同物种理论值登记在「碳酸盐使用过程」和「碳化工艺吸收过程」两张表。前者可核对已设定的纯组分质量比，后者的吸收方向与烟气脱硫排放相异。铁白云石的 0.40~0.48 表达原物种组成范围，登记为区间浏览条目。

GB/T 32151.8—2023 的 6.2.3 式（5）～（7）要求用熟料 CaO、MgO 实测组成和非碳酸盐来源的对应贡献量计算，并乘各自的化学计量系数。表内熟料因子是按熟料产量归一的排放率，适合资料核对，与式（5）～（7）的两个组成字段和两个化学计量系数口径不同。国家库的电解铝、平板玻璃、化工及含氟工艺因子同样按各标准的测量要求、工艺及分母审查后建立绑定。

GB/T 32151.10—2023 的 6.2.3.3.1～6.2.3.3.3（PDF 第 19 页）和 C.3（PDF 第 34～35 页）允许对实际释放 CO₂ 的碳酸盐用量采用纯组分因子。正式表行使用所选实际物种的「碳酸盐使用过程」值，现场物料纯度与投入量分别填报。其中铁白云石仍只供查阅，碳化吸收表用于吸收方向。化工旧工作簿继续按原有实测、计算或供应商来源规则核对。

GB/T 32151.10—2023 的 6.2.3.5.1～6.2.3.5.3（PDF 第 20～21 页）以式（11）计算己二酸生产排放，允许在无实时监测条件时使用硝酸氧化的生成因子。已接入国家库环己烷法的 300 kgN₂O/t 己二酸。正式表行确认硝酸氧化工艺及无法实时监测的理由；去除效率及尾气处理设备使用率分开。环己醇法的 282 是 IPCC 表 3.4 注释中的单厂调查值，当前用于查阅。硝酸生产的尾气设备运行口径仍受核算限制。[2006 年 IPCC 清单指南第 3 卷第 3 章表 3.4](https://www.ipcc-nggip.iges.or.jp/public/2006gl/pdf/3_Volume3/V3_3_Ch3_Chemical_Industry.pdf)

| 原表 | 对象 | 原始数值 | 原始单位 | 变异系数（%） | 标识后缀 |
|---|---|---:|---|---:|---|
| 碳酸盐使用过程 | 方解石、文石和石灰石(CaCO₃) | 0.440 | tCO₂/t carbonate | -- | caco3 |
| 碳酸盐使用过程 | 菱镁石(MgCO₃) | 0.522 | tCO₂/t carbonate | -- | mgco3 |
| 碳酸盐使用过程 | 碳酸钠或纯碱(Na₂CO₃) | 0.415 | tCO₂/t carbonate | -- | na2co3 |
| 碳酸盐使用过程 | 碳酸氢钠(NaHCO₃) | 0.524 | tCO₂/t carbonate | -- | nahco3 |
| 碳酸盐使用过程 | 菱铁矿或碳酸亚铁(FeCO₃) | 0.380 | tCO₂/t carbonate | -- | feco3 |
| 碳酸盐使用过程 | 菱锰矿(MnCO₃) | 0.383 | tCO₂/t carbonate | -- | mnco3 |
| 碳酸盐使用过程 | 碳酸钡(BaCO₃) | 0.223 | tCO₂/t carbonate | -- | baco3 |
| 碳酸盐使用过程 | 碳酸锂(Li₂CO₃) | 0.595 | tCO₂/t carbonate | -- | li2co3 |
| 碳酸盐使用过程 | 碳酸钾(K₂CO₃) | 0.318 | tCO₂/t carbonate | -- | k2co3 |
| 碳酸盐使用过程 | 碳酸锶(SrCO₃) | 0.298 | tCO₂/t carbonate | -- | srco3 |
| 碳酸盐使用过程 | 白云石(CaMg(CO₃)₂) | 0.477 | tCO₂/t carbonate | -- | dolomite |
| 碳酸盐使用过程 | 铁白云石(Ca(Fe,Mg,Mn)(CO₃)₂) | 0.40~0.48 | tCO₂/t carbonate | -- | ankerite |
| 碳化工艺吸收过程 | 碳酸钙(CaCO₃) | 0.44 | tCO₂/t carbonate | -- | caco3 |
| 碳化工艺吸收过程 | 碳酸镁(MgCO₃) | 0.522 | tCO₂/t carbonate | -- | mgco3 |
| 碳化工艺吸收过程 | 碳酸钠(Na₂CO₃) | 0.415 | tCO₂/t carbonate | -- | na2co3 |
| 碳化工艺吸收过程 | 碳酸氢钠(NaHCO₃) | 0.524 | tCO₂/t carbonate | -- | nahco3 |
| 碳化工艺吸收过程 | 碳酸亚铁(FeCO₃) | 0.38 | tCO₂/t carbonate | -- | feco3 |
| 碳化工艺吸收过程 | 碳酸锰(MnCO₃) | 0.383 | tCO₂/t carbonate | -- | mnco3 |
| 碳化工艺吸收过程 | 碳酸钡(BaCO₃) | 0.223 | tCO₂/t carbonate | -- | baco3 |
| 碳化工艺吸收过程 | 碳酸锂(Li₂CO₃) | 0.595 | tCO₂/t carbonate | -- | li2co3 |
| 碳化工艺吸收过程 | 碳酸钾(K₂CO₃) | 0.318 | tCO₂/t carbonate | -- | k2co3 |
| 碳化工艺吸收过程 | 碳酸锶(SrCO₃) | 0.298 | tCO₂/t carbonate | -- | srco3 |
| 碳化工艺吸收过程 | 碳酸镁钙(CaMg(CO₃)₂) | 0.477 | tCO₂/t carbonate | -- | dolomite |
| 熟料生产过程 | 硅酸盐水泥熟料 | 0.5274 | tCO₂/t | 3.0 | portland |
| 熟料生产过程 | 白色硅酸盐水泥熟料 | 0.5479 | tCO₂/t | 1.5 | white-portland |
| 熟料生产过程 | 硫(铁)铝酸盐水泥熟料 | 0.3532 | tCO₂/t | 24.9 | sulfoaluminate |
| 熟料生产过程 | 铝酸盐水泥熟料 | 0.1981 | tCO₂/t | 44.3 | aluminate |
| 电解铝生产过程-炭阳极消耗过程 | 炭阳极消耗过程排放因子 | 1.4162 | tCO₂/t-Al | 5.0 | anode-co2 |
| 电解铝生产过程-阳极效应-四氟化碳 | 电解铝四氟化碳排放因子 | 0.0200 | kgCF₄/t-Al | -- | anode-effect-cf4 |
| 电解铝生产过程-阳极效应-六氟化二碳 | 电解铝六氟化二碳排放因子 | 0.0011 | kgC₂F₆/t-Al | -- | anode-effect-c2f6 |
| 平板玻璃生产过程 | 平板玻璃生产过程排放因子 | 92.99 | tCO₂/10,000 weight cases | 8.3 | process |
| 化工生产过程排放-硝酸生产过程 | 高压法 | 9 | kgN₂O/t Nitric Acid | -- | high-pressure |
| 化工生产过程排放-硝酸生产过程 | 中压法 | 7 | kgN₂O/t Nitric Acid | -- | medium-pressure |
| 化工生产过程排放-硝酸生产过程 | 低压法 | 5 | kgN₂O/t Nitric Acid | -- | low-pressure |
| 化工生产过程排放-硝酸生产过程 | 双加压法 | 8.02 | kgN₂O/t Nitric Acid | 19.6 | dual-pressure |
| 化工生产过程排放-己二酸生产过程 | 环己烷法 | 300 | kgN₂O/t Adipic Acid | -- | cyclohexane |
| 化工生产过程排放-己二酸生产过程 | 环己醇法 | 282 | kgN₂O/t Adipic Acid | -- | cyclohexanol |
| 含氟产品生产-销毁三氟甲烷 | 被销毁的 HFC-23 转化成的 CO₂排放 | 0.6 | tCO₂/tHFC-23 | -- | hfc23-destruction-co2 |
| 含氟产品生产-逸散 | SF₆生产过程副产物及逸散排放 | 0.2 | % | -- | sf6-fugitive |
| 含氟产品生产-逸散 | HFCs生产过程副产物及逸散排放 | 0.5 | % | -- | hfcs-fugitive |
| 含氟产品生产-逸散 | PFCs生产过程副产物及逸散排放 | 0.5 | % | -- | pfcs-fugitive |
