# 国家因子库行业与按源视图差异

2026-11-30 在[国家因子库](https://data.ncsc.org.cn/factories/index)逐条打开行业视图详情，并与按排放源类别的原始回执对照。[19 行原始回执](ncsc-source/industry-alias-conflicts-2026.csv)的 SHA-256 为 `e2e9dc077b8ac947edc4be5ffb92f60b4e2c2b64dc6e7b9a138de059ddb4fe57`。两侧保持各自数值、气体单位、变异系数显示及出处。

陆运天然气和液化天然气 CO₂ 的行业分子单位为 kg，按源为 t。氟化工十四项固定源石油燃烧 N₂O 的表头分子标作 CH₄。铝冶炼的液化石油气和炼厂干气 N₂O 行业数值为 0.6、按源为 0.1。以上 18 项的具体标准和条目已阻止选用。化工双加压硝酸的 8.02 数值、单位一致，行业视图未显示变异系数，按源显示 19.6%。两个显示被分别保存，既有硝酸年度工况适用限制继续生效。既有正式绑定逐项比对，无一使用受影响的组合。

| 行业 | 对象 | 行业原值与单位 | 行业 CV（%） | 按源原值与单位 | 按源 CV（%） | 行业核验标识 | 按源核验标识 |
|---|---|---|---:|---|---:|---|---|
| 氟化工企业 | 原油 | 0.6 kgCH₄/TJ | -- | 0.6 kgN₂O/TJ | -- | `ncsc-2026-industry-detail-5bcccb6e29ab2b67` | `ncsc-2026-combustion-d2382a0961114819` |
| 氟化工企业 | 汽油 | 0.6 kgCH₄/TJ | -- | 0.6 kgN₂O/TJ | -- | `ncsc-2026-industry-detail-e0a152b8c1346f64` | `ncsc-2026-combustion-eacfde14f1673664` |
| 氟化工企业 | 煤油 | 0.6 kgCH₄/TJ | -- | 0.6 kgN₂O/TJ | -- | `ncsc-2026-industry-detail-ee699e7be39f154f` | `ncsc-2026-combustion-cf68a5664b95a75d` |
| 氟化工企业 | 柴油 | 0.6 kgCH₄/TJ | -- | 0.6 kgN₂O/TJ | -- | `ncsc-2026-industry-detail-1f6ee480422817cb` | `ncsc-2026-combustion-833246506b22d5b9` |
| 氟化工企业 | 燃料油 | 0.6 kgCH₄/TJ | -- | 0.6 kgN₂O/TJ | -- | `ncsc-2026-industry-detail-d1caccf2ffa4b98d` | `ncsc-2026-combustion-d8745fa55873380c` |
| 氟化工企业 | 石脑油 | 0.6 kgCH₄/TJ | -- | 0.6 kgN₂O/TJ | -- | `ncsc-2026-industry-detail-f015371e92bd2a35` | `ncsc-2026-combustion-b4fad9c5dd8b9072` |
| 氟化工企业 | 润滑油 | 0.6 kgCH₄/TJ | -- | 0.6 kgN₂O/TJ | -- | `ncsc-2026-industry-detail-1ee18f85c99d3222` | `ncsc-2026-combustion-62bcb826fb092cc8` |
| 氟化工企业 | 石蜡 | 0.6 kgCH₄/TJ | -- | 0.6 kgN₂O/TJ | -- | `ncsc-2026-industry-detail-0447cbc5fbb03283` | `ncsc-2026-combustion-49f01b35c96c1d36` |
| 氟化工企业 | 溶剂油 | 0.6 kgCH₄/TJ | -- | 0.6 kgN₂O/TJ | -- | `ncsc-2026-industry-detail-46bbebc04df22064` | `ncsc-2026-combustion-d6992bc10224ff84` |
| 氟化工企业 | 石油沥青 | 0.6 kgCH₄/TJ | -- | 0.6 kgN₂O/TJ | -- | `ncsc-2026-industry-detail-13b8d66c1f229cf3` | `ncsc-2026-combustion-24b24b51d510670f` |
| 氟化工企业 | 石油焦 | 0.6 kgCH₄/TJ | -- | 0.6 kgN₂O/TJ | -- | `ncsc-2026-industry-detail-e850d511912aaac6` | `ncsc-2026-combustion-69a88f2178999c49` |
| 氟化工企业 | 液化石油气 | 0.1 kgCH₄/TJ | -- | 0.1 kgN₂O/TJ | -- | `ncsc-2026-industry-detail-51e1e498eda63f4a` | `ncsc-2026-combustion-47e6da632b5e475d` |
| 氟化工企业 | 炼厂干气 | 0.1 kgCH₄/TJ | -- | 0.1 kgN₂O/TJ | -- | `ncsc-2026-industry-detail-d50d158ab64f31b8` | `ncsc-2026-combustion-e3b00d9eb2cee9ad` |
| 氟化工企业 | 其他石油制品 | 0.6 kgCH₄/TJ | -- | 0.6 kgN₂O/TJ | -- | `ncsc-2026-industry-detail-fbe5d3432ab0a211` | `ncsc-2026-combustion-fe7b7364bf5b955a` |
| 铝冶炼企业 | 液化石油气 | 0.6 kgN₂O/TJ | -- | 0.1 kgN₂O/TJ | -- | `ncsc-2026-industry-detail-aa11e97638d7c5cb` | `ncsc-2026-combustion-47e6da632b5e475d` |
| 铝冶炼企业 | 炼厂干气 | 0.6 kgN₂O/TJ | -- | 0.1 kgN₂O/TJ | -- | `ncsc-2026-industry-detail-85c0393062d2313f` | `ncsc-2026-combustion-e3b00d9eb2cee9ad` |
| 化工生产企业 | 双加压法 | 8.02 kgN₂O/t Nitric Acid | -- | 8.02 kgN₂O/t Nitric Acid | 19.6 | `ncsc-2026-industry-detail-76ec13db206afaad` | `ncsc-2026-process-nitric-acid-dual-pressure` |
| 陆上交通运输企业 | 天然气 | 57.2 kgCO₂/TJ | 2.8 | 57.2 tCO₂/TJ | 2.8 | `ncsc-2026-industry-detail-9ae03e6b4c0425e9` | `ncsc-2026-combustion-c7dfc7a86ab7490d` |
| 陆上交通运输企业 | 液化天然气 | 56.8 kgCO₂/TJ | 5.7 | 56.8 tCO₂/TJ | 5.7 | `ncsc-2026-industry-detail-e02a61480313fd24` | `ncsc-2026-combustion-c18cd9118c4515e0` |
