# 11 项复现缺陷修复状态

本轮以 PR #66 合并后的主线 `ea024c2` 为基线。煤炭、化工、铜冶炼的输入边界和 Excel 行列读取已通过反例与合法输入复验。53 项目录含通则、炭素与 51 个年度行业版次，本地对应的 56 项回归通过。报告、审计与 Windows 成品的证据见本轮实施报告和 PR 验收回执。

## 上期 53 项标准整合状态

2026-11-29。业务候选为 `bd883cfd36e0bed68bfca8b07e7d0ce1e6320fab`。从 PR #65 的合并提交 `724d4cb` 整合本地 `main@ccc2dd5`，完成 1 项通则和 52 个行业版次的目录、核算与报告工作流复核。

- [53 项验收矩阵](docs/governance/GHG_53_INTEGRATION_VERIFICATION_MATRIX.md)记录 51 个年度独立预期和实测值、通则目录核对及炭素专用链。年度整链连同目录覆盖断言 52 项通过。
- [实施报告](IMPLEMENTATION_REPORT.md#原生-windows-复验)记录原生手工炭素 5.3060 tCO₂ 和建筑石膏 10.10 tCO₂ 的冻结结果、两类 Word 回执与最终候选的项目选择复验。
- [交接](HANDOFF.md)与[标准问题台账](STANDARD_ISSUES_REGISTER.md)保留历史项目、已冻结记录和未决工况的边界。

最终 PR 的合并状态、全量检查和独立成品审计分别见 [PR #66](https://github.com/adgo07/GHGTOOL/pull/66)及[检查回执](https://github.com/adgo07/GHGTOOL/pull/66/checks)。
