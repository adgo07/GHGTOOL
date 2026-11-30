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

## 逐版验收与 Windows 成品

本地 `python -m unittest tests.test_regional_enterprise_delivery tests.test_regional_catalog_integrity docs.rs04.acceptance_g08 tests.test_independent_hosts` 共 57 项全部通过，覆盖通则、炭素与 51 个年度版次。炭素 G08 对照桌面和 Excel 的十项排放源、项目重开、预览、正式记录与历史 Word。年度披露与独立宿主最终专项 7 项通过。木材及相关边界 14 项通过，炭素 GUI/Excel/Word 整链 1 项、附录 B 导入 39 项、项目编解码 11 项、记录证据 9 项通过。水泥、冲压和工业硫酸等定向 23 项通过，覆盖 v1 工作簿、零因子条件与报告。

本机以业务提交 `338392526702d047ca401f7e85035d0d0e0bbdee` 执行 `python scripts/build_standalone.py --output-root dist/review-3383925`，构建成功。Windows 原生交互、GitHub Actions 全量以及最终合并提交由 [PR #70 验收回执](https://github.com/adgo07/GHGTOOL/pull/70) 记录。
