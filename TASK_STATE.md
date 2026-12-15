# 桌面核算与报告可用性复核

已完成本轮修改，等待独立验收。版次范围、缺表提示、预览保护、年度项目状态、入口与 Word 版式已更新。本地 7 批定向测试去重 224 项通过，0 失败。PR #91 首轮 GitHub 全量回归暴露历史 Word 正文兼容问题，已修正并通过 41 项本地复测，等待新提交的 GitHub 验收。未做原生打印验收。未改变正式支持状态，报告仍为编制稿。见[实施报告](IMPLEMENTATION_REPORT.md)。

# 管理人员工作流复核

以 GitHub 默认分支 main 的 #88 为基线。已修复年度项目重新打开、跨企业覆盖提示、年度与因子纠错、稀疏表读取和 Word 跨页识别。已用 Word 校样复核主体差异提示，并恢复旧版炭素报告正文兼容性。专项测试、移动端边界与待核验事项见[实施报告](IMPLEMENTATION_REPORT.md)。首轮 GitHub 完整回归 1633 项中 1 项报错，取消覆盖测试改为直接验证本次弹窗，21 项本地离屏回归通过。当前 PR 的完整回归与成品检查以对应提交的 GitHub Actions 为准。

## 历史工作包 · 全量代码审查实施

工作分支 `fix/full-code-audit`，基线为本次确认的 `origin/main`。已完成实施和本地专项复验，等待独立验收。分层、领域、桌面、Excel、Word、目录与打包改动及本地实测见[上一版报告](https://github.com/adgo07/GHGTOOL/blob/a3943692bc7eca26334f7cac68ac842010e4d9f9/IMPLEMENTATION_REPORT.md)。

全配置 Windows 目录成品和本地冒烟已通过。22 项独立本地回归通过。最终提交的 GitHub Actions 以相应 PR 检查为准。独立配置成品、Windows 安装器及逐标准正式验收待验证。


## 全目录行业可用性复核

年度 Excel 导入改为按非空行读取。51 个年度版次新增逐活动表的桌面及模板回读验证，发电和冷库的用户说明已更新。范围与定量结果见[上一版报告](https://github.com/adgo07/GHGTOOL/blob/a3943692bc7eca26334f7cac68ac842010e4d9f9/IMPLEMENTATION_REPORT.md)。

# 行业会话适配

已复核新记录的发电燃料、冷库冷媒校验和 52 个行业合成样例的实际 Word 导出。150/340 个附表编号已在样例中检出；按编制稿继续逐表验收。详见 [PR #84](https://github.com/adgo07/GHGTOOL/pull/84)。

# 会话改动复核

已适配炭素燃料刷新与 Word 表头分页，35 项本地专项通过。逐分支处理及尚待验收的行业工作包见[上一版报告](https://github.com/adgo07/GHGTOOL/blob/a3943692bc7eca26334f7cac68ac842010e4d9f9/IMPLEMENTATION_REPORT.md)。

# Windows 成品诊断回归

异常探针的退出与原因传递已通过本地专项验收。见[上一版报告](https://github.com/adgo07/GHGTOOL/blob/a3943692bc7eca26334f7cac68ac842010e4d9f9/IMPLEMENTATION_REPORT.md)。

# 单企业试用问题复核

以主线 PR #81 合并版本复核 44 项试用发现。逐项处理、测试条件及待企业补充的事项见[阶段报告](https://github.com/adgo07/GHGTOOL/blob/6587d626/IMPLEMENTATION_REPORT.md)。企业台账、批量业务及跨企业汇总经用户决定另立项。

# 审查清理与回归验收

已清理规则解析、记录序列化、Excel、桌面显示和验收工具中的局部冗余，修正重复测试发现及历史记录、因子来源和 Word 断言。实施范围与本地专项结果见[本次报告](IMPLEMENTATION_REPORT.md)。上一轮桌面验收见[原提交报告](https://github.com/adgo07/GHGTOOL/blob/70dd5c6/IMPLEMENTATION_REPORT.md)。

# 桌面核算与复核界面

已完成首页入口、年度行业表单、冻结记录表、操作留痕及 Word 导出窗口的本地验收。测试命令和适用边界见[该阶段报告](https://github.com/adgo07/GHGTOOL/blob/70dd5c6/IMPLEMENTATION_REPORT.md)。

# 全行业产品范围

全目录 52 个行业版次均纳入交付范围，1 项通则作为配套规则。逐版次试用记录、报告改进与尚待逐项验收的要求见[上一版报告](https://github.com/adgo07/GHGTOOL/blob/a3943692bc7eca26334f7cac68ac842010e4d9f9/IMPLEMENTATION_REPORT.md)。

# 全仓审查与修复

基于主线 PR #76 审查了核算、数据、桌面工作流和交付。已修问题、获批的购电校验、项目只读恢复、记录分页和目录一致性验证见[本次实施报告](IMPLEMENTATION_REPORT.md)。

# 全行业测试入口和桌面交互

全目录版提供炭素专用核算和另外 51 个行业版次的测试核算。行业选择、标准详情和年度输入页显示测试身份，通则仍作为配套规则。首页、录入、Excel、历史记录及报告界面已按实际操作精简。范围和本地验证见 [PR #76 实施报告](https://github.com/adgo07/GHGTOOL/blob/ef8d84fdcdc8d5dbca9c86c38fe8b9e68d96a91f/IMPLEMENTATION_REPORT.md)。

# 退役代码与归档复现器复核

本轮继续在全仓清理分支上移除隐藏 UI、旧自动蒸汽查表分支及定版脚本，保留历史输入、项目快照与报告。范围和验证见[上一版报告](https://github.com/adgo07/GHGTOOL/blob/a3943692bc7eca26334f7cac68ac842010e4d9f9/IMPLEMENTATION_REPORT.md)。

# 全仓历史残留清理

基于 PR #74 合并后的主线，已删除无调用的历史实现、一次性脚本和冗余占位。代码提交为 375454b，上一轮报告保存在 83632c5。

# 审查后清理与炭素草稿恢复

上述修复已合并至主线。变更与验收记录见 [PR #74](https://github.com/adgo07/GHGTOOL/pull/74)。

# 参数与因子库页面重构

用户通过「国家排放因子」查官方原值和公开出处，通过「标准参数与取值要求」核对具体版次和工况。旧来源筛选与历史原表浏览退出页面。核算行查询为只读，记录按已冻结证据查看。实施范围、验证命令和结果见[上一版报告](https://github.com/adgo07/GHGTOOL/blob/a3943692bc7eca26334f7cac68ac842010e4d9f9/IMPLEMENTATION_REPORT.md)。

# 国家因子库修订与历史追溯

后续数据更新须与上一批准资产比对，逐版次确认适用条件、撤回生效日和历史重放。操作步骤见[因子库发布规程](docs/governance/NCSC_FACTOR_RELEASE_PROTOCOL.md)。本轮针对电网线损、市场化非化石购电、含氟气体折算和铜冶炼输出电力的验收结果见[本轮实施报告](IMPLEMENTATION_REPORT.md)。

# 国家因子库逐条核验与离线替换

两版原表、共 500 张行业视图及市场场景的[核验依据](docs/governance/ncsc-source/COVERAGE.md)已入仓。生产库现有 991 条资料、2,018 个匹配绑定。哪些能出记录、哪些需要实测、哪些为缺项或口径不符，可查[53 版逐项清单](docs/governance/NCSC_FINAL_MATCHING_CATALOG.md)。原生程序已验日用陶瓷购电与工业硅碳酸钙的记录、重启或导出路径。最终成品的全量 Windows 检查见 [PR #71](https://github.com/adgo07/GHGTOOL/pull/71)。

正式采用条件见 GHG-POL-NCSC-001。旧草稿与 Excel 在重新核算时检查当前来源，历史正式记录沿用冻结快照。

# 木材加工企业总量与各版次单列披露

基线为主线 13afcf3。先核验影响企业总量的输入边界，再核验各版次的单列披露、旧项目与历史记录。木材加工的自发自用绿电单独披露，可以生成正式记录；外购绿电按原购电行核对扣减。逐项范围见 [53 项支持清单](docs/USER_STANDARD_SUPPORT.md)，验证命令和证据见 [上一版报告](https://github.com/adgo07/GHGTOOL/blob/a3943692bc7eca26334f7cac68ac842010e4d9f9/IMPLEMENTATION_REPORT.md)。

## 上期 53 项用户支持清单与两个独立 Windows 程序

当前工作包在 PR #69 合并后的主线整合 PR #67。用户可按标准版次在[核算支持清单](docs/USER_STANDARD_SUPPORT.md)查询可生成记录的工况、应补资料、暂缓事项及单列披露。炭素和建筑石膏分别构建独立程序，全量配置继续提供 52 个行业版次。发布包、离线回归及 Windows 原生证据见 [PR #67](https://github.com/adgo07/GHGTOOL/pull/67)。

## 上期 Windows 导出位置与并发退出日志

基线为 PR #68 合并后的 `b3c6ec5`。旧成品默认导出的警告已经复现：系统和 Qt 返回同一文档目录，验收进程在该位置创建普通文件也收到拒绝访问。已验证可写位置、另存与取消。两个正常关闭的进程则可以丢失运行日志；该缺陷由本轮修复。当前工作包的复现条件及验收入口见[上一版报告](https://github.com/adgo07/GHGTOOL/blob/a3943692bc7eca26334f7cac68ac842010e4d9f9/IMPLEMENTATION_REPORT.md)。

## 上期 11 项复现缺陷修复状态

本轮以 PR #66 合并后的主线 `ea024c2` 为基线。煤炭、化工、铜冶炼的输入边界和 Excel 行列读取已通过反例与合法输入复验。53 项目录含通则、炭素与 51 个年度行业版次，本地对应的 56 项回归通过。报告、审计与 Windows 成品的证据见本轮实施报告和 PR 验收回执。

## 上期 53 项标准整合状态

2026-11-29。业务候选为 `bd883cfd36e0bed68bfca8b07e7d0ce1e6320fab`。从 PR #65 的合并提交 `724d4cb` 整合本地 `main@ccc2dd5`，完成 1 项通则和 52 个行业版次的目录、核算与报告工作流复核。

- [53 项验收矩阵](docs/governance/GHG_53_INTEGRATION_VERIFICATION_MATRIX.md)记录 51 个年度独立预期和实测值、通则目录核对及炭素专用链。年度整链连同目录覆盖断言 52 项通过。
- [实施报告](IMPLEMENTATION_REPORT.md#原生-windows-复验)记录原生手工炭素 5.3060 tCO₂ 和建筑石膏 10.10 tCO₂ 的冻结结果、两类 Word 回执与最终候选的项目选择复验。
- [交接](HANDOFF.md)与[标准问题台账](STANDARD_ISSUES_REGISTER.md)保留历史项目、已冻结记录和未决工况的边界。

最终 PR 的合并状态、全量检查和独立成品审计分别见 [PR #66](https://github.com/adgo07/GHGTOOL/pull/66)及[检查回执](https://github.com/adgo07/GHGTOOL/pull/66/checks)。
