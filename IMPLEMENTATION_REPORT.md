# 用户支持清单与独立 Windows 装配验收

本轮从主线 `d548bd47f307baacdba8c9b9a9843e7371352913` 整合 PR #67 的 `3a986ab`。双父提交 `98c7a92` 保留主线既有核算边界、冻结报告与日志轮转，以及独立版次装配。详见[标准支持清单](docs/USER_STANDARD_SUPPORT.md)和[架构说明](docs/architecture/STANDARD_CAPABILITY_ARCHITECTURE.md)。

### 平台与 Contract 预检查

中央锁定 `ee5feb0cc34dbd99790500fadd0c4c932e202a20`。依据 Architecture V2.1、Numeric Contract v1 及项目专属 Numeric Profile，三个宿主共享同版次的正式计算器、全精度比较、快照与冻结记录；装配限定注册项与打包模块，保留平台无关的 Domain。桌面显示与本地草稿继续由宿主处理。已核对中央当前标准开发及桌面 UI 指南。清单沿用现行标准问题台账的决定，未增加标准解释、升级中央 Contract 或变更标准的正式支持状态。

### 验收判据

- 目录的 1 项通则和 52 个行业版次逐行对账，用户可在同一行查到核算条件、待补资料和软件边界。年度核算、单列报告、分项试算、历史记录等角色分开说明。
- 同一提交构建全量版、炭素独立版与建筑石膏独立版。两个独立版均校验成品归档中的计算模块，并在禁用网络接口的核心进程中验证版次隔离、草稿、预览、正式记录和报告模型。
- Windows 原生操作使用各自的成品与隔离数据库，从项目与输入进入正式核算、查看记录及导出 Word。验收以实际文件中的标准版次、总量、单位和记录对应关系为准。
- 全量逐标准回归运行 `tests.test_regional_enterprise_delivery`、`tests.test_regional_catalog_integrity` 与 `docs.rs04.acceptance_g08`；两个固定成品另按自身配置执行 `scripts/smoke_standalone.py`。精确提交、原生实测、GitHub 与本地结果分别记录在 [PR #67](https://github.com/adgo07/GHGTOOL/pull/67) 中。

## 上期 Windows 导出位置与并发退出日志复核

### 平台与 Contract 预检查

基线 `b3c6ec524100c0d64b9c1cb0f4a35a74ed89e7b1`，锁定中央 `ee5feb0cc34dbd99790500fadd0c4c932e202a20`。已核对 Architecture V2.1 分层及当前桌面 UI 指南。运行日志由桌面宿主写入，报告路径沿用 Presentation 服务和独立设置库。此次处理本地缺陷，不涉及中央公共 Contract 调整、标准问题编号或标准解释变化。

### Word 默认导出位置

基线成品在无 `export.directory` 的历史设置副本上再次弹出提示。成品 stderr 将异常定位到系统文档目录下创建写入探针时的 PermissionError。Windows Known Folder 与 Qt DocumentsLocation 返回同一目录。相同执行环境的普通文件创建、Win32 CreateFileW 和真实导出临时文件写入也被拒绝；外层 PowerShell 对同一路径可写。该现象取决于运行进程的写权限。用户可在设置页持久指定可写的统一导出文件夹，也可在保存对话框中另存。

本地导出路径、设置 UI 与设置持久化三模块 `python -m unittest tests.test_export_location tests.test_export_directory_ui tests.test_sqlite_settings_repository` 共 14 项通过。额外用冻结发电记录验证默认可写、受限后另存、取消和指定目录跨启动恢复。取消时无新增审计；实际文档、审计摘要及冻结记录核对通过。

### 双实例运行日志

使用空日志或接近 1 MiB 的合法历史日志，同时启动两个进程、正常关闭并检查当前文件和轮转备份。旧实现的普通并发写入在 30 对进程中有 9 对缺少退出事件；临近轮转时，两个窗口均接受关闭且进程均返回 0，仍出现归档重命名共享冲突及漏行。通过终止进程结束的启动烟测不作为正常退出证据。

修复在独立锁文件上取得操作系统的进程间锁，持锁检查轮转、追加并关闭日志句柄。原有 JSON 行格式、启动写权限检查、1 MiB 阈值与三份备份保持兼容。回归用例对比两个独立进程产生的完整事件集合，同时检查历史归档内容、备份上限及日志不可写时的安全启动行为。

53 项回归命令为 `python -m unittest tests.test_regional_enterprise_delivery tests.test_regional_catalog_integrity docs.rs04.acceptance_g08`。最终提交的本地回归、Windows 成品原生操作与 GitHub Actions 全量检查结果记录在本工作包 PR 验收回执中。

本地 Windows/Python 3.12 重放结果：空日志 30 对、临近轮转 15 对的独立写入进程全部保留两份启动及退出事件。另有 22 对真实 Qt 进程分别接受窗口关闭，每对均有 2 次启动、2 次退出；当前及归档日志均可逐行解析。`python -m unittest tests.test_logging tests.test_startup_logging tests.test_g08_delivery` 共 31 项通过。

## 上期 11 项复现缺陷修复实施报告

业务基线 `ea024c2121f1124f96992640014f6a5d09ed3b28`。平台预检查核对了锁定的 Qingzhou-contracts@`ee5feb0cc34dbd99790500fadd0c4c932e202a20` Architecture V2.1 和 Numeric v1，以及中央当前桌面 UI 与标准开发指南。保留声明的 Decimal Profile、完整数值比较、正式 Record 不可变和各层依赖方向。本轮修复本地缺陷，无需修改中央 Contract。煤炭、化工、铜冶炼输入边界分别登记于 GHG-STD-32151-11-002、GHG-STD-32151-10-002、GHG-STD-32151-42-001，维持原公式与适用范围。

| 项 | 复验条件 | 通过判据 |
|---|---|---|
| 1 煤矿监测 | 同矿多行缺少可区分的监测点；两个独立风井 | 前者阻断；后者为 193452.336 |
| 2 化工归集 | 企业汇总混入车间；车间和公共设施分别计量 | 前者阻断；后者为 50 |
| 3 Excel 范围 | 工作表声明的范围漏掉第二条购电 | 两行均入算，结果为 9 |
| 4 铜冶炼 | 仅有非零工序；另填独立企业账 | 前者阻断；后者企业总量 20，工序单列 14 |
| 5 规则快照 | 工序或强度计算成功；相关计算未启用 | 仅冻结实际使用的规则 |
| 6 报告补充项 | 年度行业和炭素填写、修改、清空补充信息 | Word 与导出时填写一致，冻结记录保持原值 |
| 7 删除与导出并发 | 在对话框或渲染期间删除；导出先完成 | 删除先完成时不覆盖文件、不写成功审计；导出先完成时留存审计 |
| 8 发电售电 | 售电缺省、显式零、售电 50 MWh | 报告分别披露，购入电力核算量保持原口径 |
| 9 非法 XML 字符 | 新录入含 U+000B；既有冻结记录含该字符 | 新输入可定位问题，历史 Word 标出原字符且快照不变 |
| 10 并发迁移 | 多进程首次建库、升级、失败重试 | 无重复迁移，失败完整回滚，原项目保留 |
| 11 成品清单 | 比对四库迁移、打包目录与发布清单 | 成品核验能识别错版，项目库为 006 |

本地锁定 Python 3.12 环境设置 `QT_QPA_PLATFORM=offscreen`。执行 `python -m unittest tests.test_review_calculation_boundaries`，4 项通过；执行 `python -m unittest tests.test_regional_enterprise_delivery tests.test_regional_catalog_integrity docs.rs04.acceptance_g08`，56 项通过。另用 8 份独立 Excel 工作簿复验前四项与发电售电。上期的 Windows 截图、记录与构建回执只对应上期候选。本轮精确提交、Windows 原生操作、全量 CI 与成品审计以本轮 PR 回执为准。

新增报告测试连同企业核算、售电、冻结业务表、导出位置等 7 个模块在本地 Python 3.13.3 运行 40 项通过。迁移及项目持久化四模块 34 项通过。G08 成品审计测试 22 项通过。两个独立应用进程共用隔离数据目录，首次建库及将历史项目库从 003 升至 006 均正常退出，原项目保留。最终 Windows 检查回执见 [PR #68](https://github.com/adgo07/GHGTOOL/pull/68/checks)。

首轮 GitHub 全量执行了 1452 项，其中 1 项既有化工 Word 回归失败。追查发现企业外购绿电已经包含在车间购电中，独立披露行误触发活动归属校验。现按参与合计或抵扣的活动判断归属，继续阻断企业购电与车间购电混填。原测试保留企业合计 7、两个车间分别 3 和 4、绿电单列 12 MWh 的预期。最终复验及精确提交见本轮 PR。

## 上期 53 项全目录整合实施报告

2026-11-29。业务候选源码为 `bd883cfd36e0bed68bfca8b07e7d0ce1e6320fab`，整合基线为 PR #65 合并提交 `724d4cb`，输入为本地 main 提交 `ccc2dd5`。本轮交付覆盖 53 项目录、52 个行业版次及相应核算工作流。逐项结果见 [53 项验收矩阵](docs/governance/GHG_53_INTEGRATION_VERIFICATION_MATRIX.md)。合并状态及提交对应的 GitHub Actions 结果见 [PR #66 检查](https://github.com/adgo07/GHGTOOL/pull/66/checks)。

## 平台与 Contract 预检查

中央锁定 SHA 为 ee5feb0cc34dbd99790500fadd0c4c932e202a20。已核对冻结 Architecture V2.1、Numeric Contract v1 和 ACTIVE 桌面 UI、标准开发指南。依赖保持分层。正式计算必须使用声明的十进制 Profile、隔离调用方上下文并按完整值比较。保存项目与追加记录分离，标准及版本身份贯通项目、计算和报告。禁止显示修约、默认误差容差或把反应系数当作普通单位换算。项目专属 Decimal40 / ROUND_HALF_UP 属于 ALLOWED PROJECT DIFFERENCE。本次未发现需要变更中央 Contract 的缺口。

相关标准问题为 GHG-STD-32151-32-001 与 GHG-STD-32151-49-001，按用户明确的业务边界执行，详见台账。

## 整合实现与复验

- 合并采用双父提交，保留 PR #65 已合并的标准版次隔离、离线能力检查、正式数值上下文、项目并发修订和待恢复记录关联。行业年度共同编辑器以标准与版次缓存，行业 Excel 与新建核算进入同一编辑器，各行业草稿独立。炭素继续使用专用入口。
- 旧行业项目按现有 Canonical 输入封套的显式标准身份补写项目元数据；原始输入与记录保持原字节。旧关联标记从同一封套恢复版次，并继续受当前版次和并发恢复约束。独立本地复验以 ccc2dd5 仓库生成 51 个行业的未完成输入后升级其副本，51 个项目的标准、版次与输入均恢复。
- 独立核查 53 份本地参考标准原文的 SHA-256，均能在现有映射中定位。
- 行业冻结追溯增加 Numeric Contract v1 和当前项目 Profile 标识，算法版本及有效规则链沿用原计算证据。按已采用 Numeric v1 第 12 节归类为 LOCAL DEFECT 后修复。不存在历史记录回算或迁移。
- Windows CI 一轮完整执行 1,429 项，测试用时 30 分 48 秒，失败均为旧迁移列表或 Windows 路径别名的测试断言。修复后本地定向已过。另一轮测试用时 37 分 44 秒，报告以后触及 40 分钟总预算；下一轮在最后一个 UIR04 模块的缩放检查触及预算。合并引用全量任务预算增至 50 分钟，保留原任务与门禁。
- 原生 Word 导出发现默认位置拒绝写入时，系统显示可写而 Python 重试创建临时文件，冻结了保存流程。限制为文件名冲突才有限重试，权限错误立即显示原有说明或进入安全失败，报告原子写入和不可变记录保持业务边界。
- 原生混合项目库发现首页打开核算或项目列表时，历史企业名称查询假定所有标准输入都提供炭素接口。行业输入现在从其已冻结的年度表头提供企业名称，历史查询继续兼容未提供名称的输入和表单状态。项目标准及版次、正式核算和报告保持原有业务口径。
- 首页“全部项目”在项目库包含其他版次时列出跨标准候选。选择后使用已保存项目的标准和版次进入对应核算界面。项目集中于当前版次时保留原有管理入口，取消选择时保留草稿。

## 本轮核算覆盖与复验

| 环节 | 证据 |
| --- | --- |
| Canonical 校验 | 本地执行 `python scripts/validate_canonical.py`，验证 53 项标准、56 项来源、102 项参数和 138 项因子。 |
| 年度整链 | 本地执行 `tests.test_regional_enterprise_delivery` 的 51 个年度行业案例及目录覆盖断言，52 项通过。矩阵中 51 项精确总量均与各自独立预期一致。未确认年度边界和外来活动表共 102 个反例均被拒绝。 |
| 已保存项目 | 用 `ccc2dd5` 实际写入的 51 份独立项目升级至 006，标准、版次和未完成输入均恢复。v001/v002 的炭素身份及 v003 的行业关联标记定向复验通过。 |
| 数值、边界、交付 | 行业数值标识及精度复验 16 项通过。涂料、填埋和其他年度边界及工作簿 58 项通过。UIR04 的五个 GUI 场景以及 125%、150% 缩放均通过。 |
| 权限反馈及首页 | 目录拒绝写入、原文件保护、架构分层和 Word 流程的定向复验 24 项通过。真实混合项目库选择两种版次、取消保留草稿及相关回归 32 项通过。真实编辑保护与项目恢复定向 2 项通过。 |
| 独立 Windows 成品 | 从业务候选的独立精确工作树执行 `python scripts/build_standalone.py` 和 `python -m scripts.smoke_standalone <候选目录> --starts 2`。构建、成品审计、ZIP 往返、PNG/SVG、中文、51 个年度精确总量、3 份参数资产及炭素 IF97 整链全部通过。两个空配置启动建立窗口和数据库分别用时 2.2 秒、2.5 秒。成品清单记录 251 个文件，EXE 的 SHA-256 为 `f8ddd260393242e646f56bf27688b23c4408dca1ce26aa96cf4f18e1128b8518`。 |

本地与 GitHub Actions 的结果单独登记。较早的本地全量轮次因临时工作树源文件被清理而中断。CI 的完整模块与候选成品回执以 [PR #66 检查](https://github.com/adgo07/GHGTOOL/pull/66/checks) 所列提交为准。

## 原生 Windows 复验

在独立成品 `35bbeaee7adf3f7573e851d4c98c644096a9c23d` 上使用合成活动数据。操作者从首页保存和恢复原手工项目，按版次切换核算入口，查阅冻结记录并导出两份 Word。

| 项目 | 原生操作与冻结结果 | Word 回执 |
| --- | --- | --- |
| 炭素材料，GB/T 32151.34—2024 | 手工项目“原生验收炭素未完成草稿”正常退出并重开，从首页继续编辑恢复企业名。2025 全年购电 10 MWh × 全国目录因子 0.5306 tCO₂/MWh，冻结值 5.3060 tCO₂。记录页及报告显示 5.31 tCO₂。 | `carbon-manual-native-35bbeae.docx`，42,175 字节。SHA-256 `44e886119d5f635c2a6a552b46a2eedf29ce89bafbc65aa49fa5540c9fdcd82d`。 |
| 建筑石膏，GB/T 32151.39—2025 | 从首页“全部项目”重新打开“原生验收合成石膏企业”。2026 全年采用既核燃料排放 5.00 tCO₂、购电 12 MWh × 0.4 tCO₂/MWh、购热 3 GJ × 0.1 tCO₂/GJ，合计 10.10 tCO₂。再算追加记录，与先前记录并存。 | `gypsum-native-35bbeae.docx`，38,768 字节。SHA-256 `2678e54fe1cf246e4559768951a293b08ee826140a7c10a235e0a4055778cc0f`。 |

两条记录均为 `COMPLETED_WITH_WARNINGS`。独立复核确认两个 Office 文档 ZIP 完整，正文的企业名、标准号和显示总量与冻结记录一致。较早的 `f7a28cc` 原生验证还覆盖默认 Word 目录拒写后提示并另存，以及炭素 Excel 导入后冻结 0.308 tCO₂ 并导出。

选择非默认已保存炭素项目曾将下拉导航记作业务编辑。业务候选调整了该控件的编辑跟踪，继续对实际未保存编辑进行保存询问。源码复验分别走首页“继续编辑”和“全部项目”。在最终 `bd883cf` 独立成品的可见 Windows 桌面冷启动后，从“全部项目”首次改选非默认炭素项目，直接恢复原输入与 5.31 tCO₂ 结果。实际修改企业名称后，重开项目正确提示保存，取消后临时输入仍保留。随后用同一成品从首页分别回读炭素 5.31 tCO₂ 和石膏 10.10 tCO₂ 的冻结记录，两项均与上述 Word 一致。

## 历史输入与适用边界

- v001/v002 的历史项目按炭素版次保存，v003 的年度输入依据原 Canonical 封套补写所属行业版次。历史记录保留形成当时的输入、结果、采用参数和报告快照，旧 Word 按记录中的分页标记恢复。
- 涂料 `32-001` 仅抵扣明确归属的甲烷回收量，共表归属待确认的项目阻断正式核算。填埋 `49-001` 以有依据的年度甲烷产生量执行式 5，历史 DOCx 的式 6 自动推导仍待依据。铝冶炼、钢铁、焦化及通则的未决工况按[标准问题台账](STANDARD_ISSUES_REGISTER.md)处理。
- 本轮验收使用合成数据。企业适用的版次及核算期间由实际活动核对，标准实施日期及正式支持状态按目录与发布流程管理。

## 本地 53 项基线历史证据

# 目录内 53 项温室气体排放核算标准复核

截至 2026-11-25，目录有 1 项通则、52 项行业标准。炭素保留独立十源核算。其他 51 个行业各有按版次注册的年度核算入口、Excel 输入和冻结记录报告。并行工作包覆盖其中原有的 19 项，本工作包补入其余 34 项。当年适用性仍按标准正式实施日检查；目录内已实现的行业保留“已实现，待验收”状态。

## 原文、功能及风险

- [34 项年度设计和映射入口](specs/carbon_accounting/REMAINING_INDUSTRIES_INTEGRATION.md)覆盖按工况折热、购售方向、重复录入、分单元及单独报告。34 个版本有 562 个分项试算入口。全目录 51 个年度行业共有 832 个分项试算入口，炭素走专用链。
- [34 个年度手算样例](conformance/regional/remaining_enterprise_forms.json)包含原始输入和预先给定的结果。可核对氟化工副产 HFC-23 与销毁生成 CO₂、建筑石膏输出电热单报、热处理万元产值强度，以及铜铅锌工序和企业边界的区别。
- 30 项行业的 56 个购入或输出热力入口可在输入质量和适用工况后直接计算。现有 GJ、来源选填、项目采用因子、热水及已知焓方式均保留。饱和和过热蒸汽共用炭素 IF97，核算记录冻结焓、采用热量、方法和版本。
- 全国碳排放因子库接入按后续统一方案办理。本次没有把 34 项附录排放因子写成行业缺省值。目录沿用已有 102 项参数、138 项因子；34 项增加的是标准标识、原文来源和核算方法。
- 标准问题已按原文事实、技术判断和本轮软件处理分列。[台账](STANDARD_ISSUES_REGISTER.md)新增家具 20-001、涂料 32-001、绝热材料 36-001、建筑石膏 39-001、填埋 49-001、工业硫酸 54-001。涂料多类废水共用回收量需确认归属；填埋历史年度 DOCx 需厘清，已确定的年度甲烷产生量可直接入算。其他四项本次按已列明的公式、披露范围及热值量纲处理。
- 标准目录逐项验收与正式 Windows 发行仍按同一条原有路线执行。真实企业数据的适用情景、台账中的待定解释及未覆盖的实际工况应在独立验收时确认。

## 平台 / Contract 预检查

工作包基于 382f1ac 的九项复核成果；合并十九项并行工作，最终功能和打包源码见下方验证记录。中央锁定 Qingzhou-contracts@ee5feb0cc34dbd99790500fadd0c4c932e202a20，适用 Architecture V2.1 和 Numeric v1。采用本项目 Decimal40、ROUND_HALF_UP 和正式全精度比较，展示修约不回写结果。原始行、参数来源和算法版本进入不可编辑的核算记录。项目状态与核算记录分库。现有项目数值差异归为 ALLOWED PROJECT DIFFERENCE，本工作包无需修改中央 Contract。新增解释对应上列六条，保留待定事项。

## 全目录 Windows 实施验证

成品源码为 d8468e67fbba7dd0021fb761f4fecd5ab1a7281f。并行十九项报告和探针临时目录修正已通过 98efc87 合并；该次合并仅影响交接文档和开发用的冒烟脚本。以下为本地 Windows、Python 3.12 的验证，未运行 GitHub Actions。

| 检查 | 本地结果 |
|---|---|
| Canonical JSON 与 SQLite | `python scripts/validate_canonical.py` 通过，53 项标准、56 个来源、102 项参数、138 项因子 |
| 独立算例、目录与发布测试 | 首轮 94/94 通过。全目录源身份和发布探针合并后另跑 6/6 通过 |
| Excel、项目恢复、正式记录、Word | `tests.test_remaining_industry_workflow` 遍历新增 34 种模板；每次预览无记录，删除原工作簿后从独立项目库恢复，再生成记录和 Word。与桌面专项及源标识验收合跑 9/9 通过 |
| 按工况折热 | `tests.test_remaining_enterprise_thermal` 5/5；真实 Qt 下拉控件选取热水并保存，独立专项 1/1，预期 1.25604 tCO₂；旧模板回导、新模板选项、错误量纲及正式快照均有专项覆盖 |
| 示例与源码 | `python -m scripts.build_industry_examples` 回读并核算 51 份新版工作簿，用例均与预期一致；`python -m compileall -q packages apps scripts tests` 通过 |

Windows ZIP 包含 249 个文件、66,943,479 字节。SHA-256 为 `a7eae7a1b11f6d059f227aa5b117de20effea6be69fcfafa345501c427ea95a9`。解包逐项 CRC 校验通过，唯一数据库为 databases/catalog.sqlite，未包含标准全文 PDF。以两次启动运行 `python -m scripts.smoke_standalone dist/all-standards-final/QingzhouCarbonAccounting --starts 2`，PNG/SVG、中文、炭素 Excel→IF97→Record→Word、51 项行业年度结果及三份随包参考资产全部通过。两个独立空用户目录分别在 89.6 秒和 49.0 秒建立项目库、记录库并记录窗口已显示。此前两次图片探针在 30 秒时超时，同机复测在原时限下通过。

另用同一 EXE 将第 18 部分的年度算例换为 1 t 过热蒸汽，输入绝对压力 0.0035 MPa、温度 26.85 ℃、采用因子 0.11 tCO₂/GJ，得到 0.2712788595924022 tCO₂。相对 IAPWS 表 15 手算之差 9.24022×10⁻¹¹ tCO₂，小于表列末位传播容差。其余 50 项同时通过，容差仅用于物性参考点复核。

### 全仓回归

本机按模块运行 `python -m unittest -v tests.<模块>`，各自使用独立临时目录和离屏 Qt 环境。回归期间从 149d773 陆续集成到 07f92fc；按每个模块最后一次完整有效回执统计为 **160 个模块，1,413 项通过，0 项跳过**。最终源码用 unittest 加载器独立清点同为 1,413 项。51 个正式行业的整模块在成品源码 d8468e6 上跑完（52/52），覆盖桌面直填、Excel、项目重开、两次正式核算和冻结 Word。

初次运行发现目录搜索断言沿用旧目录数量，更新后 16/16 通过。高 DPI 验收和炭素布局动态采样在并发时超时；按原 60 秒及 100 毫秒门槛独立复测，分别 9/9、1/1 通过。逐模块证据存于工作树 `build/full-regression-149d77342-203700/final-module-receipts.json`。Windows 复核包与 51 份示例清单分别位于本工作树 `dist/all-standards` 和 `dist/all-standards-final-examples`。

最终合入并行工作包 142822c 后，单独执行 `python -m unittest -v tests.test_uir04_finalization tests.test_qzc_n01_c_numeric_unit_pilot`，29/29 项通过，耗时 224.480 秒。该次合并的业务代码与复核包源码相比只有空行差异。

## 十九项标准核算复核

以下保留并行工作包的独立证据，标准、来源及样例数量对应当时的十九项范围，产物路径在该并行工作树内。

本次在原九项上增加电网、化工、煤炭、石油化工、油气生产、铸造、畜禽养殖、种植、食品等制造和陆上交通运输。选择兼顾宁夏能源化工主业、制造业、农业和道路运输。产业依据见[自治区统计局全年经济运行数据](https://tj.nx.gov.cn/tjxx/202601/t20260123_5148302.html)与[自治区交通运输厅资料](https://jtt.nx.gov.cn/xwzx/tzgg/202601/t20260127_5151407.html)。目录合计一项配套通则、十八项行业标准。当前交付供逐项复核。

### 平台与标准预检查

起点为本仓 main 的 1b37e391ec41720e743510e68347fa2d21d160f1，接续九项复核成果 382f1ac1fb5ad590b71a43502e66582405a42d17。中央 Frozen 基线仍为 ee5feb0cc34dbd99790500fadd0c4c932e202a20，适用 Architecture V2.1、Numeric v1。业务计算遵守本仓 Decimal40/HALF_UP、显示与计算分离、成功追加记录、历史值冻结。IF97 使用独立版本化物性方法。项目数值配置属 ALLOWED PROJECT DIFFERENCE。本次无中央 Contract 变更。中央标准开发与 UI 指南按已合并的 829853a943c421e0b9864d84f3d94970d2ddf688 核对。

行业计算使用版本化 Python 定义。Excel 与桌面生成相同的行业输入，两者通过 Application 调同一 Calculator。保存草稿写 projects.sqlite；正式计算成功后向 records.sqlite 追加不可编辑记录。Word 读取当次记录的活动、采用值、分项、单位、单列披露及必要的次级结果。空行、零活动和缺少必要的计量参数分别处理；资料来源留空可提醒。新行业采用项目录入的排放因子；本轮未增加标准附录中的碳排放因子。不同气体用各标准适用的 GWP 表征。标准原件保留在用户目录，程序包不含全文。

### 历次会话和 PR 复盘

复核了 15 份既往会话与 64 个 PR 的标题、说明和合并历史。对直接影响核算值或历史重放的更改，进一步对照当前代码和回归用例。

| 既往经验 | 本轮落实与复核入口 |
|---|---|
| PR 23、24、35、40：预览、保存草稿、正式成功必须可区分 | 17 个年度样例均检查预览无记录、保存到独立项目库、删除原 Excel 后重开、连续两次核算产生两条记录。见 tests/test_regional_enterprise_delivery.py。 |
| PR 29、52：水与蒸汽的状态、表压与绝压、物性采用值及历史单位 | 焦化饱和、过热蒸汽复用炭素 IF97；计量导热油可直接填 GJ。旧记录热量单位重放保留原测试 tests/test_b_heat_report_units.py。 |
| PR 46、48：同值参数也有不同身份，跨标准不可借用同名方法 | 正式记录冻结采用值、选择方式、标准及算法版本。电网 SF₆、畜禽 CH₄ 与化工 N₂O 分别按本标准的强制或缺省路径验证。 |
| PR 49、50、51：原料/产物方向、干湿基、百分数与比例、流量与时段 | 独立样例区分物料碳平衡、分解排放、烟气与矿井体积，工序/企业、外供/自产自用单列核对；保留矿井仅有月均小时流量时的年换算疑点。 |
| PR 53、59：空值、零值、历史关联不能互换 | 单列项目不回加企业总量。未确认活动边界或缺必要数据时不生成记录。原项目恢复、旧 Excel 和炭素历史 Word 保留原回归。 |
| PR 63、64：界面状态应对应用户实际任务 | 标准目录区分通则、可核算、独立分项和验收状态；企业项目只显示所选活动明细，示例使用完整中文表名和单位。 |

可直接打开历史更改核对：[燃料电力来源 PR 46](https://github.com/adgo07/GHGTOOL/pull/46)、[材料基准 PR 49](https://github.com/adgo07/GHGTOOL/pull/49)、[脱硫批次 PR 50](https://github.com/adgo07/GHGTOOL/pull/50)、[烟气时段 PR 51](https://github.com/adgo07/GHGTOOL/pull/51)、[热源与物性 PR 52](https://github.com/adgo07/GHGTOOL/pull/52)、[外部 CO₂ PR 53](https://github.com/adgo07/GHGTOOL/pull/53)、[旧项目兼容 PR 59](https://github.com/adgo07/GHGTOOL/pull/59)。

### 逐标准年度用例

[工业企业通则 GB/T 32150—2025](specs/common/GB_T_32150_2025_ACCOUNTING_MAPPING.md)在适用的工业企业核算中配套使用，无独立企业总量。种植、养殖、运输等行业按各自的标准及适用引用确定边界、气体和披露内容。[炭素 GB/T 32151.34—2024](specs/carbon_accounting/GB_T_32151_34_2024_MAPPING.md)保留十源核算和附录 B；旧混合样例预期 83.1401601125 tCO₂，其中直接量 30.9873601125、间接量 52.1528。见 tests/test_rs04_golden.py 及 docs/rs04。其余十七项共登记 270 个可独立试算的分项；每项行业都有原始输入和预先给定的全年预期，各分项的条款、输入单位和适用限制见相应原文映射。以下数字为合成数据。

| 行业 | 标准及原文映射 | 分项入口数 | 年度预期 |
|---|---|---:|---:|
| 发电企业 | [GB/T 32151.1—2015](specs/carbon_accounting/GB_T_32151_1_2015_STAGE_A.md) | 9 | 155.092 tCO₂ |
| 电网企业 | [GB/T 32151.2—2015](specs/carbon_accounting/GB_T_32151_2_2015_STAGE_A.md) | 2 | 105.6 tCO₂e |
| 铝冶炼企业 | [GB/T 32151.4—2026](specs/carbon_accounting/GB_T_32151_4_2026_STAGE_A.md) | 15 | 419.688 tCO₂e |
| 钢铁生产企业 | [GB/T 32151.5—2026](specs/carbon_accounting/GB_T_32151_5_2026_STAGE_A.md) | 22 | 214.9 tCO₂e |
| 平板玻璃生产企业 | [GB/T 32151.7—2023](specs/carbon_accounting/GB_T_32151_7_2023_STAGE_A.md) | 10 | 37 tCO₂ |
| 水泥生产企业 | [GB/T 32151.8—2023](specs/carbon_accounting/GB_T_32151_8_2023_STAGE_A.md) | 12 | 472.8 tCO₂ |
| 化工生产企业 | [GB/T 32151.10—2023](specs/carbon_accounting/GB_T_32151_10_2023_STAGE_A.md) | 13 | 1004.5 tCO₂e |
| 煤炭生产企业 | [GB/T 32151.11—2026](specs/carbon_accounting/GB_T_32151_11_2026_STAGE_A.md) | 18 | 391.234 tCO₂e |
| 独立焦化企业 | [GB/T 32151.13—2023](specs/carbon_accounting/GB_T_32151_13_2023_STAGE_A.md) | 21 | 69.3224 tCO₂ |
| 石油化工企业 | [GB/T 32151.15—2023](specs/carbon_accounting/GB_T_32151_15_2023_STAGE_A.md) | 20 | 120.554 tCO₂ |
| 石油天然气生产企业 | [GB/T 32151.16—2023](specs/carbon_accounting/GB_T_32151_16_2023_STAGE_A.md) | 26 | 134.408 tCO₂e |
| 铸造企业 | [GB/T 32151.21—2024](specs/carbon_accounting/GB_T_32151_21_2024_STAGE_A.md) | 14 | 9.06 tCO₂ |
| 畜禽养殖企业 | [GB/T 32151.22—2024](specs/carbon_accounting/GB_T_32151_22_2024_STAGE_A.md) | 19 | 28.64745 tCO₂e |
| 种植业机构 | [GB/T 32151.23—2024](specs/carbon_accounting/GB_T_32151_23_2024_STAGE_A.md) | 16 | 383.46 tCO₂e |
| 食品、烟草及酒、饮料和精制茶企业 | [GB/T 32151.25—2024](specs/carbon_accounting/GB_T_32151_25_2024_STAGE_A.md) | 17 | 3.036 tCO₂e |
| 陆上交通运输企业 | [GB/T 32151.27—2024](specs/carbon_accounting/GB_T_32151_27_2024_STAGE_A.md) | 21 | 39.825 tCO₂e |
| 工业硅生产企业 | [GB/T 32151.41—2024](specs/carbon_accounting/GB_T_32151_41_2024_STAGE_A.md) | 15 | 32.05 tCO₂ |

三个可机读年度用例集合在 [conformance/regional](conformance/regional)。例如，电网检修和退役合计漏出 4 kg SF₆，4÷1000×23900 = 95.6 tCO₂e。线损 40 MWh，测试因子 0.25 tCO₂e/MWh，企业合计 105.6。玻璃同一组样例企业口径 37、生产口径 61.8；水泥分别为 472.8 和 496.8。两套口径分别冻结。

### 保留问题与已确认处理

| 受影响情形 | 当前处理 |
|---|---|
| 铝冶炼 4-001、4-002 | CCUS 对企业总量的扣减、附录 E 工序边界对输出电热的扣减及电解铝工序总量单位均保留。涉及争议的汇总待解释，其他可确定分项可以复核。 |
| 钢铁 5-001 | 外购电极同时落入两类过程排放时保留归属问题，避免重复计入。 |
| 化工 10-001 | 硝酸 N₂O 治理设施使用率与去除率的括号影响结果。涉及此法的企业年度总量保留。 |
| 煤炭 11-001 | 仅有各月平均小时流量、缺少对应时长，暂不推算年体积。已有适用的年体积可走相应方法。 |
| 畜禽 22-001 | 沼气火炬未氧化 CH₄ 与生成 CO₂ 的符号影响扣减，涉及该火炬时暂缓企业合计。 |
| 焦化 13-001～003 | 蒸汽采用炭素 IF97，导热油已有计量热量直接按 GJ。只有油量和温度时需要有依据的热量；附录蒸汽表编号疑点保留。 |

详细原文、技术判断和软件决定见 [标准问题台账](STANDARD_ISSUES_REGISTER.md)。对各行业尚需人工区分的同一活动跨表登记、外包归属以及集团内部交易，逐项说明在上表链接的映射中。

### 已复现的问题及修正

- 十七项年度样例首次合并回放时六个行业因共用蒸汽函数不可导入而失败，修正导入并重跑整链。发布自检原来只检查九项目录数量，现核对打包 SQLite 中每个标准身份与 Canonical JSON 一致。
- 铸造、石油化工的总量和化工、油气生产的总量具有不同单位，已回查四份原文。排放源、实际气体、方法条款及活动标识保存在记录中。显式编号的活动重排仍可追溯。
- 化工分单元、煤炭附录 D 单报量和矿后甲烷原先只保存在计算明细中，现能从冻结记录输出简表。输入英文来源可按原样显示。界面和报告只对结果作显示修约。
- 一次中间提交内行业注册文件尾部不完整，已在 db77a17 修复，并直接校验 Git 树内 Python 编译和 JSON 解析。集成时使用该修订或后续版本。
- 在已有其他行业草稿的情况下，从首页重开旧炭素项目会进入错误编辑器，已按旧项目的表单类型恢复其原编辑器。
- 旧版企业页在六百余像素宽的工作区会裁切长字段。Windows 原生 Qt（微软雅黑，窗口 960×640）验得核算区域宽 708，畜禽页最小宽 486、实际宽 708，整页无横向溢出。多列活动表内部可横向滚动。是否、业务类别和边界条件支持中文选项。

### 办公软件复核

在本机 Microsoft Excel 16.0 和 WPS 表格 12.1.0.29670 中分别打开、另存焦化、化工和油气三个合成工作簿。六次回导正式结果分别保持 69.3224、1004.5、134.408。Microsoft Word 与 WPS 文字分别打开、分页并渲染同一份化工冻结记录报告，均为两页两表。正式记录以未修约值保存，报告按显示精度输出。完整取证存于工作树 build/office-regional。

本地规范检查命令为 `python scripts/validate_canonical.py`（19 标准、22 来源、102 参数、138 因子），`python -m pip check`（无依赖冲突）。十七份工作簿由 `python -m scripts.build_industry_examples --output 目标目录` 生成，再逐份从磁盘回读，与事先保存的独立预期值比较。未使用真实企业报表；本轮无 GitHub Actions 结果。


### 软件验收证据

- `python -m unittest tests.test_regional_enterprise_delivery tests.test_enterprise_input_boundaries tests.test_energy_enterprise_word` 的双入口批次实跑 23/23。每行业先直接填写 Qt 控件，再单独通过 Excel 导入，同手算值比对；后续检查项目重开、追加记录及冻结报告。后续为 Word 单元汇总追加了 tCO₂ 专项。
- `python -m unittest tests.test_enterprise_workflow tests.test_enterprise_input_boundaries tests.test_energy_enterprise_word tests.test_enterprise_narrow_ui` 在最终适配器修订中 8/8。另从电网行业页面实际调用注册的 Excel 入口、重开项目、生成两条记录和 Word，重跑 1/1。
- 三个行业组的分项试算覆盖输入单位、百分数与比例、缺项、零值、跨年、互斥路径、异常边界和气体表征。不能只靠企业总量验算；例如燃料和购电各自算错时合计也可能相同，故同时核对各来源和独立公式。
- 成品、样例和正式发布的区分：此版供本机 Windows 复核；程序与样例分别打包。真实企业场景、无开发环境目标机安装及用户签认仍属正式验收事项。

Windows 成品功能源为 bb7b57e4e443fc2a12c1af36b9c06ba5c1531f0e。成品自身已验证 PNG/SVG、中文按钮、炭素 Excel→项目→IF97→Record→Word 以及十七行业的未修约独立预期和三份参数资产。发布 ZIP 内 249 个文件已与清单逐个复核，SHA-256 为 4fa7dada5364b41f0c01a039721d0b1b13f48ce8947f1bb85a5f7cbed32b7f05。合成样例 ZIP 共 25 个条目，含十七份行业模板和四份经当前版本回放的炭素有效及无效用例。首次并行压缩遇到临时 SQLite 日志，已将半成品移出交付目录，仅按成品清单生成最终文件。

两次原生 Windows 启动均从全新、可写的用户目录开始，检查本进程真实主窗口标题、WM_NULL 响应、三库、application_started 事件、WM_CLOSE 与正常退出。C 盘 NVMe 解压交付 ZIP 后为 20.038 秒、25.640 秒；G 盘解压副本为 39.099 秒、34.186 秒，四次均通过。固定 8 秒的旧检查提前失败，已改为在两个空用户目录分别等待数据库和本次窗口就绪事件。不可写的测试目录另复现“应用日志无法打开”，关闭提示后正常告知失败，未触碰实际用户数据。证据见 build/regional-final/ssd-launch-1dd4498d.json、ssd-launch-209f2470.json 和 ssd-launch-9ca6142e.json。首次启动较慢，目标机仍需独立验收。

在 C 盘解压的同一成品、可写用户目录和 Windows 私有桌面上，以原时限依次重跑四个探针，PNG/SVG 1.018 秒、中文 0.799 秒、炭素全链 17.505 秒、行业核算 0.658 秒，均以退出码 0 完成。炭素 IF97 成品预期 0.2804902595924022000 tCO₂；17 项行业成品结果与独立预期全部相符。详见 build/regional-final/four-native-probes-bc39ccd7/summary.json。另在并发构建时观察过图片探针超过 30 秒。

数值扫描原来把构建 wheel 遗留在 build/lib 的源码副本误报为新业务调用。现扫描仓库全部实际源码目录，保留对正式业务误用容差的原断言；专项 20/20 复验通过。

### 最终回归结果

Windows 本地按文件独立运行 `python -m unittest -v tests.<模块>`，共 152 个模块、1,308 项测试，耗时 4,084.9 秒。首次完整运行通过 1,306 项，两项炭素界面用例在高并发下超过计时门槛：三档缩放各 60 秒，动态行滚动区域在 100 毫秒内须采样至少 8 次。调度从 e2b1db9 开始；运行期间行业工作簿适配器和冻结单位检验更新至 bb7b57e，并对受影响入口分别复验。完整调度日志为 build/regional-final.log。

- 缩放用例改为复用父测试已生成的只读 Canonical 目录，单独运行仍可建库。保留原三个 DPR、1366×768 客户端、60 秒时限和全部业务及几何断言。完整回归结束后重新运行 `python -m unittest -v tests.test_uir04_finalization.UIR04FinalizationTests.test_common_windows_scale_factors_keep_controls_visible`，1/1 通过。100%、125%、150% 分别耗时 35.012、34.059、36.564 秒。输出见 build/last-three-scales.log。
- `python -m unittest -v tests.test_uat02_geometry` 在 Windows 原生及 offscreen 后端分别 1/1 通过，原 100 毫秒稳定采样门槛未改动。单测总耗时分别 164.744 秒、25.125 秒，包含建窗、20 行燃料增删、动作、断言及关闭。计数诊断中燃料增至 5 行与 20 行均未触发行业切换。

截至交付，1,308 项均已取得通过结果，首次完整运行和两项独立复跑的证据分开记录。企业真实数据、用户签认与无开发环境目标机验收仍待后续实施。

全仓与三档缩放复验结束后，对同一 bb7b57e 成品顺序执行 `python -m scripts.smoke_standalone dist/regional-bb7b57e/QingzhouCarbonAccounting --starts 2`，一次完整通过图片、中文、炭素、十七行业和两个独立空目录启动检查，两次窗口与数据库就绪分别为 4.0 秒、3.5 秒。此次离屏就绪日志与前面的真实原生窗口计时分别保留，详见 build/final-post-regression-smoke.log。

### 本地交付文件

解压 Windows 软件包后运行 QingzhouCarbonAccounting.exe。示例包解压后，按示例清单选择相同的标准及版次，导入相应工作簿。程序包不含企业样例或标准全文。

| 文件 | 内容 | SHA-256 |
|---|---|---|
| dist/十九项复核/青舟温室气体核算-Windows-x64-bb7b57e.zip | Windows x64 复核包，66,873,508 字节 | 4fa7dada5364b41f0c01a039721d0b1b13f48ce8947f1bb85a5f7cbed32b7f05 |
| dist/十九项复核/十九项核算样例.zip | 独立行业年度样例、炭素有效/无效工作簿、化工冻结 Word 与分页 PDF | efded2019c15e6d74fe94e23b28ee23a4149deec81fe236fe45afbc5da1d4fc5 |

## PR #65 合并基线历史证据

# 多标准离线边界与功能修复

## 平台 / Contract 预检查

业务基线 1b37e391ec41720e743510e68347fa2d21d160f1，中央 Frozen 基线 ee5feb0cc34dbd99790500fadd0c4c932e202a20。Architecture V2.1 要求业务内核独立于平台、控件和具体存储。Numeric v1 要求正式路径消费所声明的 Profile，调用环境不得改变结果。此前继承 Decimal traps / 指数范围属于 LOCAL DEFECT，炭素 p40 / HALF_UP 属 ALLOWED PROJECT DIFFERENCE。中央现行 UI 指南按 GUIDE_INDEX 读取。无需升级中央 Contract。Workspace 相关公共规范仍为 DRAFT。

本包沿用全部已登记的标准解释。与测试场景有关的台账包括 001（44/12）、017（蒸汽物性）和 020（烟气分段）。修复未改变上述解释、公式、官方参数或算法版本。正式支持范围与产品路线沿用原批准范围。

## 实现与验收范围

- 数值上下文在正式入口和计算策略中独立构造；显示修约为展开的整数位和进位保留精度。验证启用 Inexact、缩小指数范围以及大数燃料记录生成 Word。
- 可变项目采用事务内版本检查；正式记录关联单独持久化并可重试。验证旧副本改名、交错追加、恢复排队和旧项目增量迁移。records.sqlite 继续只追加成功记录。
- 应用服务通过标准及版本选择计算器、输入编解码器与冻结报告投影。普通项目页面按保存身份选择编辑器；炭素专用项目升级、记录字段和导入提示位于标准对应的适配器。
- 草稿分开保存版本化业务数据与 Qt 呈现状态。旧项目沿用兼容读取。第二种标准仅用于测试，覆盖真 SQLite 保存、重开、正式追加与历史报告分派。受限端能力通过测试宿主验收；当前交付平台为 Windows。

## 本地回归

在 Python 3.12 的独立工作树运行以下命令。各组可能包含相同测试，按命令分别计数。

| 命令 | 结果 |
| --- | --- |
| python -m unittest tests.test_architecture_boundaries tests.test_numeric_contract_v1_adoption tests.test_qzc_n01_c_numeric_unit_pilot | 34 通过 |
| python -m unittest tests.test_offline_standard_dispatch tests.test_project_workspaces tests.test_architecture_boundaries | 20 通过 |
| python -m unittest tests.test_project_workspaces tests.test_canonical_project_inputs tests.test_numeric_contract_v1_adoption tests.test_b1_fuel_lifecycle | 实施阶段 39 通过 |

全量 Windows 测试与独立包的执行来源为 GitHub Actions，以本 PR 当前 head 的检查回执为准。其他操作系统的安装、运行、商店发布及小程序运行时不在本次 Windows 包交付范围内。

### 集成复验

- Python 3.12 执行 python -m unittest tests.test_standard_dispatch tests.test_offline_standard_dispatch tests.test_architecture_boundaries，23 项通过。python -m unittest tests.test_g06_carbon_material tests.test_offline_standard_dispatch，30 项通过。
- python -m unittest tests.test_g08_delivery tests.test_standard_library_pilot tests.test_g07_records tests.test_record_summaries tests.test_project_workspaces tests.test_canonical_project_inputs 首轮 71 项，58 项通过、12 项错误、1 项失败。修复了普通记录格式化的依赖与项目启动失败提示；同一 Python 3.12 环境按首轮日志重跑全部 13 个受影响用例，13 项通过。
- Qt 本地工作树回归中，炭素项目界面最初 22 项中 15 项通过。修复业务草稿恢复、结果指纹及桌面展示恢复后，将 7 个失败场景与新增未完成输入场景分两组重跑，8 项通过。本组由实施者使用本机 Python 3.13 Qt 执行。标准计算回归使用项目 Python 3.12。
- python scripts/validate_canonical.py 通过，覆盖 9 项标准目录、12 项来源、102 项参数、138 项因子；python -m compileall -q apps packages scripts tests 通过。
- Computer Use 在 Windows 会话以独立数据目录启动测试进程，未枚举到可操作的产品窗口，原生点击未验证。新用户点击核算后重新打开记录的真实 Qt 离屏用例通过。完整门禁以 [PR 65](https://github.com/adgo07/GHGTOOL/pull/65) 对应提交的 CI 检查为准。

首轮 GitHub Windows 全量回执（c2f61a6）运行 1169 项，1164 项通过、5 项失败。项目详情展开状态、启动提示、恢复标记文案和关联错误提示均在本地复验覆盖。数值测试另暴露测试顺序依赖：Decimal 的 Inexact 状态在测试开始前可能已存在。回归现在分别从已置位和未置位启动，逐项比较正式计算前后的全部 flags，同时校验结果及证据相同。python -m unittest tests.test_numeric_contract_v1_adoption -q 本地 9/9 通过。[首轮 CI](https://github.com/adgo07/GHGTOOL/actions/runs/46099578459)
