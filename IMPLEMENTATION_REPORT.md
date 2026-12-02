# 全仓审查与修复

## 范围与基线

从主线 `ef8d84fdcdc8d5dbca9c86c38fe8b9e68d96a91f` 建立独立工作树。审查覆盖启动与行业装配、桌面工作流、核算与取证、项目及不可变记录、Excel/Word、标准目录及发布工具。基线含 1,232 个跟踪文件。对应用和工具沿调用链检查，对历史证据和二进制资源做结构、引用及完整性检查。正式标准的逐条业务验收仍按[产品路线](REFERENCE_STANDARD_ROADMAP.md)进行。

## 平台 / Contract 预检查

中央锁定提交为 `ee5feb0cc34dbd99790500fadd0c4c932e202a20`。沿用 Architecture V2.1 和已采用的 Numeric v1，遵守项目 Decimal40、ROUND_HALF_UP、声明 Profile 一致性与调用环境独立性。Qt 交互留在展示层，正式 Record 追加写入，导出读取冻结证据。本任务不涉及中央公共 Contract 的变更。核算规则串扰、证据错绑及非有限数输入属于 LOCAL DEFECT。未改公式、有效输入的金额计算或既有标准解释。没有新采用的标准问题决定。

## 已修复

| 位置 | 修复与复验证据 |
| --- | --- |
| 炭素计算与正式记录 | 一次核算独享其采用的规则集合。重叠使用同一 Calculator 时各自保留国家因子库规则。燃料、购热、购电的证据按适用排放源附入参数快照，燃料专项证据优先。组合样例合计仍为 15.446 tCO₂。极端输入溢出时阻断且不生成记录，购电活动量拒绝非有限 Decimal 和二进制浮点。 |
| 项目、存储、桌面 | 保存默认导出目录只更新该设置键。区分 Record 已创建但项目待恢复标记保存失败。项目选择器可刷新并恢复，年度表格关窗前先提交当前仍在编辑的单元格。打开失效记录清除旧详情，删除失败保留状态并提示。 |
| 查询效率 | 企业名称候选使用记录摘要。筛选条件变化但命中行集相同时，跳过整张记录表重建。本机 1,000 条合成记录的同命中筛选单次测量由 1.241 秒降到 0.020 秒。该数字依赖机器和测试数据。 |
| Excel 与 Word | 年度、分项及附录 B 模板遵从默认导出目录；分项模板拒绝把 Excel 日期当数量。模板和报告先在同目录写临时文件，获准后替换现有目标。若选择时目标不存在，但写入前已被占用，则不覆盖、不误记 Word 导出成功。旧记录复核工具通过 SQLite 在线备份读取含 WAL 的一致快照，用实际报告服务生成正文，核对失败会显式报错。 |
| 目录与资源 | 规范目录及其 schema 拒绝重复 JSON 键。非法 URL 和损坏的 UTF-8 编码走校验错误处理。新增首页两个缺失的配色图标并同步打包清单，补齐 wheel 中的下拉箭头资源。 |
| 清理与交付 | 删除不可达的历史占位页、重复的页面工厂引用及两个未使用的私有函数；修好 11 个历史文档链接。六个脚本可从仓库外启动；构建时补验脱硫规则投影。发布清单检查数据版次、重复条目、错误结构及实际文件集，复用同一次目录遍历。`--clean` 构建从独立暂存目录完成验证后才切换到新包。 |

## 仍需处理

1. **购电明细与项目的主体或期间不一致，仍会生成正式记录。** 在 2025 年的炭素项目里，用 15 MWh × 0.41 tCO₂/MWh 分别构造同主体同期、其他主体同期、同主体 2026 年三种明细。三者均成功写入记录，燃料 8.624 加购电 6.15，合计 14.774 tCO₂。所用的主体和期间一致性校验只覆盖绿电披露字段。[购电汇总](packages/standards/carbon_material.py) 建议新核算遇错配即阻断，旧草稿打开后提示定位并纠正或重导，已冻结记录保留原值。此决定会改变历史异常输入的正式结果，尚未实施。
2. **单条损坏的项目恢复标记可以阻止启动。** 在隔离的 `projects.sqlite` 中写入一个无效的 `pending_record_links.workspace_json`，重开项目仓得到 `ProjectWorkspaceRepositoryError`，原标记仍在。桌面启动入口会退出。建议保留坏标记及对应 Record，隔离该关联、开放其他项目，并在界面提供可定位的恢复提示。需确定损坏项目能否继续写入及由谁确认恢复。[项目恢复](packages/persistence/projects_repository.py) · [启动入口](apps/carbon_accounting_desktop/app.py)
3. **千条记录首次打开仍约 1.27 秒。** 筛选的重复重建已修。初次打开仍使用 QTableWidget 创建完整行集；更大数据量是否需要分页或虚拟列表，取决于目标使用规模和可接受等待时间。[记录列表](packages/ui/pages.py)
4. **目录热替换需要额外验证。** 参考数据身份通过多次查询生成，若未来允许软件运行中替换目录，可能混合两版数据。当前离线部署按固定目录运行。开放在线替换前，应使用同一只读事务取得一致样本。[身份生成](packages/application/catalog_queries.py)
5. **已登记的标准解释与发行验收**继续见[标准问题台账](STANDARD_ISSUES_REGISTER.md)及[正式发布路线](REFERENCE_STANDARD_ROADMAP.md)。例如铝冶炼封存及工序求和、钢铁外购电极归属、农田淋溶径流因子均应按原登记决定处理。

## 验证记录

本地 Windows x64，CPython 3.12.14、PySide6 6.11.2。构建工具与清单修复提交为 `50bf2c9`，产品与回归测试提交为 `e843f54`。

- `python -m unittest tests.test_g08_delivery` 24 项通过。三个规则投影用仓库外工作目录、隔离解释器直接执行通过，另三个独立 CLI 的 `--help` 启动通过。隔离 WAL 数据库的 Word 正文复核成功，替换预期正文后按预期拒绝。
- `python -m unittest tests.test_ncsc_carbon_defaults tests.test_qzc_n01_c_numeric_unit_pilot tests.test_g05_multi_electricity tests.test_g06_carbon_material tests.test_rs02_record_evidence tests.test_b_heat_runtime tests.test_b1_fuel_lifecycle tests.test_project_workspaces tests.test_sqlite_settings_repository` 111 项通过；目录校验模块另跑 23 项通过，规范数据 CLI 核对 53 条标准、56 个来源、102 个参数、138 个因子。对 51 个年度合成案例切换至 precision=2/ROUND_DOWN 的外部调用环境，金额和证据保持一致。
- `python -m unittest tests.test_report_export_review tests.test_export_directory_ui tests.test_export_location tests.test_exb01_template_acceptance tests.test_rs03_excel_entrypoints tests.test_uat03_report` 52 项通过，含目标文件在生成期间被其他进程占用的回归。
- 实施中启动的首次全量回归包含 1,593 个测试，报告 54 项失败和 3 项错误（含按版次重复的子用例）。过程中共享界面文件仍在更新，产生临时导入错误；另有一次缩放探针超时。冻结源码后的三个受影响的界面模块合计 14 项通过，原 60 秒限时的独立缩放用例通过。上述专项之间存在重叠。
- 文件清单复核覆盖修复后的 1,235 个跟踪文件。其中 412 份 Python 通过 AST 解析、181 份 JSON 通过解析、355 个 PNG 校验块 CRC、34 个 SVG 通过 XML 解析、13 份 Excel 和 5 份 Word 通过 ZIP 完整性检查。148 份 Markdown 中识别为仓内文件的普通链接均可定位。
- 本轮未进行真人读屏、原生 Office/WPS 手工复验、网络共享或可移动盘的并发发布验收，也未进行非 Windows 系统验收。
从仓库子目录用相对输出路径运行 `python ../scripts/build_standalone.py --clean --output-root ../dist/audited`。首次集成发现 Windows 的私有暂存目录权限会跟随成品，已在 `95e4573` 调整为继承正式输出目录权限。重复构建保留旧包至验证结束，普通受限账户成功读取新清单与 EXE。`python ../scripts/smoke_standalone.py ../dist/audited/QingzhouCarbonAccounting` 通过，两次隔离启动分别为 1.2 和 1.4 秒；Excel → 项目 → IF97 → Record → Word 合计为 0.36463733747012286000 tCO₂；51 个年度总量、19 个应阻断工况和 6 项参数资源通过验证。
最终 Windows 全量回归覆盖 175 个 test_*.py 模块。按文件名排序分三组执行 `python -m unittest -v <模块列表>`，各为 563、571、457 项；独立串行执行 `python -m unittest -v tests.test_uir04_finalization` 的 9 项。合计 1,600 项全部通过，0 失败、0 错误、0 跳过。证据来自本机，未运行本次分支的 GitHub Actions。
