# 53 项标准整合交接

2026-11-29 的业务候选为 `bd883cfd36e0bed68bfca8b07e7d0ce1e6320fab`。以 PR #65 的离线能力与并发恢复边界为基础，接收本地 `ccc2dd5` 的 53 项目录和年度核算链。

- [53 项验收矩阵](docs/governance/GHG_53_INTEGRATION_VERIFICATION_MATRIX.md)列出 51 个年度行业的独立预期与实测值。GB/T 32150—2025 作为通则规则层，炭素材料继续使用专用十源核算入口。
- [实施报告](IMPLEMENTATION_REPORT.md#原生-windows-复验)记录原生炭素与建筑石膏的输入、跨启动恢复、正式记录和 Word。单行业可直接录入或导入 Excel，经项目保存后正式核算，再从冻结记录导出。
- [标准问题台账](STANDARD_ISSUES_REGISTER.md)记录原文证据和软件决定。涂料甲烷回收按明确归属量抵扣，填埋使用有依据的年度甲烷产生量。其他待确认工况按台账边界判断。

首页“全部项目”按已保存标准及版次进入对应编辑器。旧项目以现有输入封套补写行业身份，历史记录按原快照及原分页约定读取。标准约束、行业适用性和正式发布状态分别在目录、台账与 [PR #66](https://github.com/adgo07/GHGTOOL/pull/66) 记录。最终 CI 和成品审计见 [PR 检查](https://github.com/adgo07/GHGTOOL/pull/66/checks)。
