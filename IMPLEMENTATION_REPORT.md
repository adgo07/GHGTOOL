# 企业总量边界与年度单列披露实施报告

## 平台与 Contract 预检查

业务基线为 `13afcf3436695ffe24abb5864670c0bed2626f8f`，中央冻结基线为 `ee5feb0cc34dbd99790500fadd0c4c932e202a20`。核对 Architecture V2.1、Numeric Contract v1 和本项目已采用的 Numeric Profile。正式核算使用项目 Decimal40 全精度比较，桌面与 Excel 共用领域计算器；历史报告使用当次冻结记录。保留独立石膏宿主的装配边界。已核对当前标准开发与桌面 UI 指南。本轮处理本地核算和报告缺口，无需修改中央 Contract。

## 业务判据

- 木材加工 100 MWh 购电使用 0.6 tCO₂/MWh，其中 20 MWh 为已计入的外购绿电，企业电力排放应为 48 tCO₂。另有自发自用绿电 7 MWh 时按用户确认单列披露，企业合计仍为 48。超出同一笔购入量、重复抵扣或抵扣已净除的绿电时拦截正式记录。
- 对钢铁、玻璃、水泥及铅锌等存在企业与下级工序边界的版次，检验缺企业账的反例和合法的零余额。逐条口径及软件决定见[标准问题台账](STANDARD_ISSUES_REGISTER.md)。
- 建筑石膏购电 20 MWh、因子 0.5，单列供应链上游排放 25 tCO₂。预期企业合计 10 tCO₂，记录及 Word 同时保留单列的 25 和核算方法。其他年度版次逐一核对报告项及单位，见[条款映射](docs/governance/GHG_ANNUAL_DISCLOSURE_MAPPING.md)。
- 旧项目、旧版年度 Excel、炭素附录 B 模板、历史记录回放和独立宿主分别验证。支持边界及需进一步解释的条款见[用户支持清单](docs/USER_STANDARD_SUPPORT.md)。本轮保留因子库原样。

## 本地测试

- `python -m unittest tests.test_annual_disclosures tests.test_regional_enterprise_delivery tests.test_independent_hosts tests.test_remaining_enterprise_desktop` 首轮 61 项通过。
- `python -m unittest discover -s tests -p test_remaining_issue_boundaries.py -v` 首轮 14 项通过，包含越界、零、重复和自发自用绿电。
