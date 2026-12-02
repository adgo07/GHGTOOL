# 全仓审查与修复

## 范围与基线

从主线 `ef8d84fdcdc8d5dbca9c86c38fe8b9e68d96a91f` 建立独立工作树。审查覆盖启动与行业装配、桌面工作流、核算与取证、项目及不可变记录、Excel/Word、标准目录及发布工具。基线含 1,232 个跟踪文件。对应用和工具沿调用链检查，对历史证据和二进制资源做结构、引用及完整性检查。正式标准的逐条业务验收仍按[产品路线](REFERENCE_STANDARD_ROADMAP.md)进行。

## 平台 / Contract 预检查

中央锁定提交为 `ee5feb0cc34dbd99790500fadd0c4c932e202a20`。沿用 Architecture V2.1 和已采用的 Numeric v1，遵守项目 Decimal40、ROUND_HALF_UP、声明 Profile 一致性与调用环境独立性。Qt 交互留在展示层，正式 Record 追加写入，导出读取冻结证据。本任务不涉及中央公共 Contract 的变更。核算规则串扰、证据错绑及非有限数输入属于 LOCAL DEFECT。原审查修复未改公式或有效输入的金额计算。后续经用户批准，对主体或期间错配的购电输入采取阻断决定，见下表。

## 已修复

| 位置 | 修复与复验证据 |
| --- | --- |
| 炭素计算与正式记录 | 一次核算独享其采用的规则集合。重叠使用同一 Calculator 时各自保留国家因子库规则。燃料、购热、购电的证据按适用排放源附入参数快照，燃料专项证据优先。组合样例合计仍为 15.446 tCO₂。极端输入溢出时阻断且不生成记录，购电活动量拒绝非有限 Decimal 和二进制浮点。 |
| 项目、存储、桌面 | 保存默认导出目录只更新该设置键。区分 Record 已创建但项目待恢复标记保存失败。项目选择器可刷新并恢复，年度表格关窗前先提交当前仍在编辑的单元格。打开失效记录清除旧详情，删除失败保留状态并提示。 |
| 查询效率 | 企业名称候选使用记录摘要。筛选条件变化但命中行集相同时，跳过整张记录表重建。本机 1,000 条合成记录的同命中筛选单次测量由 1.241 秒降到 0.020 秒。该数字依赖机器和测试数据。 |
| Excel 与 Word | 年度、分项及附录 B 模板遵从默认导出目录；分项模板拒绝把 Excel 日期当数量。模板和报告先在同目录写临时文件，获准后替换现有目标。若选择时目标不存在，但写入前已被占用，则不覆盖、不误记 Word 导出成功。旧记录复核工具通过 SQLite 在线备份读取含 WAL 的一致快照，用实际报告服务生成正文，核对失败会显式报错。 |
| 目录与资源 | 规范目录及其 schema 拒绝重复 JSON 键。非法 URL 和损坏的 UTF-8 编码走校验错误处理。新增首页两个缺失的配色图标并同步打包清单，补齐 wheel 中的下拉箭头资源。 |
| 清理与交付 | 删除不可达的历史占位页、重复的页面工厂引用及两个未使用的私有函数；修好 11 个历史文档链接。六个脚本可从仓库外启动；构建时补验脱硫规则投影。发布清单检查数据版次、重复条目、错误结构及实际文件集，复用同一次目录遍历。`--clean` 构建从独立暂存目录完成验证后才切换到新包。 |

## 已批准问题的处理结果

| 原审查发现 | 本次处理与复验 |
| --- | --- |
| 其他主体或期间的 15 MWh 购电曾多计 6.15 tCO₂。 | 炭素计算器在因子解析前校验每条购电的企业标识和完整期间。错误指向具体明细，可更正或重导；失败不写记录。原样例正确匹配时仍为 14.774 tCO₂。新计算器版本为 `CAR-SM01-2026-12-02-NCSC.2`；原项目能打开，已生成记录及报告继续使用原冻结证据。决定登记为[GHG-STD-32151-34-022](STANDARD_ISSUES_REGISTER.md#ghg-std-32151-34-022--购电明细与本次核算主体期间的一致性)。 |
| 单条损坏的项目关联标记曾阻止整个程序启动。 | 保留异常原始载荷和正式记录，受影响项目只读，其他项目照常使用。炭素、年度行业和 Excel 入口均在生成记录前检查可写性。界面显示恢复提示，并能定位相关记录。数据库整体读写故障继续上报。 |
| 1,000 条记录首次进入需构建全部表格控件。 | 记录列表每页渲染 50 条，按全集筛选。Ctrl+Home/End 可直达首尾页记录，按记录编号打开时自动跳到所在页。已用 126 条实际 SQLite 记录验证跨页定位、Enter 打开详情与搜索尾项。 |
| 生成参考数据身份时，多次读取可能跨目录版次。 | SQLite 在一次只读事务内取得数据行及目录元数据，写入方并发更新时本次身份仍对应同一个版本。用 WAL 模式在首表读取后同步更新来源行和版次，验证第一次得到完整旧身份，下次得到完整新身份。 |

### 受影响项目的恢复

保留现场项目库和正式记录库（包括尚在使用的 SQLite 旁文件）。关闭客户端后，由负责数据恢复的人在隔离副本中按界面提供的项目、核算单元和记录标识核实备份，复验原关联能恢复、其他项目及已有数据没有回退，再恢复到正式环境并重启。没有可信匹配备份时，保留标记和只读状态。已有正式记录继续可查。

其他行业的标准原文歧义和各自独立验收继续按[标准问题台账](STANDARD_ISSUES_REGISTER.md)与[产品路线](REFERENCE_STANDARD_ROADMAP.md)处理。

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

## 后续修复的本地验证

- Windows 宿主 Python 3.12.14 的购电、附录 B、炭素计算等 7 个模块 93 项通过，含异常预览/正式核算阻断、重导和历史报告复核。
- `python -m unittest tests.test_project_workspaces tests.test_offline_standard_dispatch` 共 23 项通过。三种界面的只读与恢复专项 6 项通过，排放源目录与只读导航专项 17 项通过。运行组有重复。早期宽测的测试夹具在 Windows 未关闭连接，修复后该用例两次通过。
- `python -m unittest tests.test_p3_c_records_ui tests.test_g04_catalog` 初次运行 33 项，32 通过，原单页 126 行断言失败。将该断言改为检查分页及 Ctrl+End 的全局末条记录后，相关两项回归均通过，目录并发更新用例通过。
PR #77 首轮 GitHub 合并回归运行 1,609 项，1 项失败。标准分派用例的项目服务替身没有实现新增的恢复状态查询，已将其限定为真实服务接口并显式返回空异常列表。本地复跑 `python -m unittest tests.test_standard_dispatch` 10 项通过，覆盖取消选择及跨版次打开项目。
