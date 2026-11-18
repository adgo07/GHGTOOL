# RS04来源缺陷修复与同输入自动化复验报告

2026-11-18。e0582da验收发现的P04A FCh来源缺陷已最小修复，同输入G08完整exact自动化复验通过。用户恢复后的原生补验已有回执，两项限定通过，其余NOT_RUN；完整RS04 Gate BLOCKED，RS05未启动，不宣布SUPPORTED或Release。

## 平台 / Contract预检查

修复从e0582da19f50e20629586dc70bf58b2caffd115f开始；代码与测试已本地提交`92aa10b7ba5da899390f8eac4564ab600856bf32`，测试先在随后同内容提交的工作树执行；origin已核adgo07/GHGTOOL，沿用隔离分支codex/rs04-acceptance-closeout。locked central ee5feb0cc34dbd99790500fadd0c4c932e202a20、Architecture V2.1、Numeric v1/Profiles/Conformance不变。保持分层、declared-profile consistency、ambient independence、项目Decimal40/HALF_UP、full-value exact、GUI/Excel同核、可变Project与不可变Record分离；不以epsilon或显示修约判业务、不自动升级Frozen、不私自冻结Excel交换规则。中央Excel Numeric仍OPEN/PARTIAL；无需改中央Contract。相关015/016/017/018/020既有解释不变，来源缺陷为LOCAL DEFECT，无新增标准解释。

## 修复与保护范围

GUI `_process`为烟气填写FCh显式创建USER_DEFINED参数，无factor/source/version目录身份；Excel `_parse_fumes`明确相同语义并删除孤立_factor_cell，保留原警告代码、原文、位置和label。P04A无已采用默认绑定，输入恰与C.1焦油`.022`相同也不授予官方身份。Domain默认、公式、Calculator/算法版本、数值求值顺序、热力生产与历史Record/Word均未改；新记录来源将如实冻结用户填写值及提醒。

G08热力差异经核实为样例未作同一声明：GUI默认OUTSIDE/False，原Excel购入K空、输出J/K空。只修合成工作簿为购入/输出均明确J边界外/K未计入，原exact断言完整保留。真实importer四例确认原空K仍None、输出空J仍UNCONFIRMED，不统一生产默认或改写草稿；见[热力证据](docs/rs04/heat-declarations-verification.json)。

## 本地测试及失败历史

所有命令使用根既有.venv Python3.12.14、cwd隔离worktree，进程TMP/TEMP隔离。Qt组沙箱内DLL初始化受限，最终同解释器沙箱外offscreen执行，未改依赖。

| 命令/范围 | 真实结果 | 原始日志 |
|---|---|---|
| `python -m unittest tests.test_rs04_fume_sources -v` 初始定向 | 2/2，30.644s、exit0 | tmp/rs04-fume-fix/sources-initial.log |
| `python -m unittest tests.test_rs04_fume_sources tests.test_b_fume_chain tests.test_rs04_golden -v` 最终 | 27/27（来源2+烟气链19+Golden6），202.596s、exit0 | tmp/rs04-fume-fix/targeted-final.log |
| `python docs/rs04/acceptance_g08.py -v` 最终 | 1/1，52.757s、exit0 | tmp/rs04-fume-fix/g08-final.log |
| v11热力显式/空白四例importer检查 | 4/4、exit0；空白仍None | tmp/rs04-heat-declarations/verify.log |
| 前轮6核心模块回归 | 101/101，17.163s、exit0 | tmp/rs04-regression/core-regression.log |
| e0582da新增Golden最终 | 6/6，5.294s、exit0 | tmp/rs04-golden/golden-six-final.log |
| e0582da G08来源失败 | 1项0通过/1失败，37.235s、exit1 | tmp/rs04-golden/g08-source-fail-final.log |

以上重叠不累计为唯一用例数或全量。原G08 exact语义断言未删改；最终十源分项/总量、状态、来源/方向/方法/覆盖、项目恢复、预览零Record、三条不同追加Record、冻结快照/资格及禁止Calculator/Resolver/Catalog后的Word回放均通过。旧失败、环境/夹具失败和临时17项等见[Golden记录](docs/rs04/GOLDEN_CASES.md)，不重标历史。前轮环境18固定distribution一致，但pip check因无pip失败的事实保留。未运行新CI、本地全量、build或RS05。

## 状态同步与历史证据

四根文档、CORE_CHECK/GAPS已同步当前事实，保留唯一路线、标准未SUPPORTED、历史10项关闭/009债。PR63/PR64已合并；PR63 head `eb20e81d254d01e774bc4248459ba343a320b841`的[既有Actions42859240059](https://github.com/adgo07/GHGTOOL/actions/runs/42859240059)全量1156/1156、Standalone22/22成功，是既有GitHub回执，本轮未新跑CI或本地全量。

PR63报告原17500字节存档：[历史报告](docs/rs04/pr63-implementation-history.md)，SHA256 `3774dca84e7b3f496225c87128427fcc71d458e754178e7733a5d248fd90ac3e`。CORE_CHECK原17070字节SHA256 `1d821bfcf5740ac7d32dd8dbcafd3f8fb6f8b6006a057720e16dd44b1cb60ad1`；GAPS原7573字节SHA256 `3112fb5af0be1a95bbb095290bd8e94dcfe69c83401020d3a081effbd96cab9a`，见[历史目录](docs/rs04/history/)。root使用git rev-parse HEAD:原路径与git hash-object --path=原路径 历史副本核三组Git规范内容一致、全exit0；对象分别c21ed92cbc5584ba375129d7d9ae0e86ccb677b5 / f3036d8415f0954e828ed83b8c938619a4c41952 / 6077c59a23dd9014f0a6d7961f108d5e8caef9da。Git规范内容与原磁盘byte SHA分列；此前Python subprocess独立核验挂起后中断exit1，未当作通过。

## 先前验收报告与样例

[e0582da完整验收报告](docs/rs04/history/e0582da-acceptance-report.md)保留来源失败、原生停止、样例/安全拒绝及前轮命令，不以本次修复回写它。合成QA母版、样例摘要和可复现生成器见docs/rs04；样例不是企业材料，未触碰用户数据库或参考文件。当前修改无需破坏性迁移，不改Frozen lock。

## 原生最终回执及阶段边界

用户恢复后的[原生最终回执](docs/rs04/native/2026-11-18-native.md)已取得。两项限定通过：①源码首页经Tab/Space进入新建核算，树出现保存项目/计算并生成记录/燃料开关，焦点企业名称；②Excel16.0.20326.20318实际打开当前v11合成副本受保护视图，AX读到B.5及B.6～B.9/软件补充。只证明导航和读取抽查，不扩大到表单操作或保存回导。

其余NOT_RUN：PR63窄窗错误定位/字段整框、鼠标、来源切换、折叠/多条目、中文IME/实际字段输入、原生项目/Record链、Excel保存回导、WPS、Word分页、人工DPI/多屏。具体工具限制为coordinate input geometry unavailable、窗口截图/FrameArrived超时、焦点未可靠转移、Word节点continuation过期。合成输入未获字段值回执；隔离accounting_records只读查询0。960×600仅启动请求，无实测像素/DPI。Word只枚举到受保护视图，未获正文/页数，不计第三项PASS。

Excel已取AX片段未见启用编辑/另存为，无法确认可用保存入口，不等于用户拒绝或全局禁止保存。三个应用均无新保存副本，CU会话已正常总结停止。06仍预操作副本，未重导或冒充回导；WPS在应用/路径/卸载登记未发现。[逐项汇总](docs/rs04/native-acceptance.md)。首次未见顶级提示及physical Escape停止是历史，用户已明确恢复，不再要求再次授权CU。

独立复核对照路线、矩阵及已执行证据，未发现除原生使用/WPS/人工DPI外的其他明确RS04硬前置。中央Excel Numeric仍OPEN/PARTIAL、GAP009仍非阻塞债；真实企业材料、干净Win10/11、完整许可、正式构建发布及全量Release门禁归RS05，不新增为当前RS04阻塞。RS04整体仍BLOCKED，RS05未启动，标准未SUPPORTED。

## BLOCKED

问题：自动化来源修复和G08已通过，仍缺可靠原生实际使用、Excel保存回导/WPS、Word分页及人工DPI等出口证据。

证据：源码导航与Excel读取两项限定PASS，其余NOT_RUN，原生0 Record、无另存副本；最终回执列明图像/几何/焦点及节点读取限制，WPS环境缺失。完整exact G08通过不能替代这些原生操作。

为什么不能按原方案继续：现有Windows会话无法提供可复核窗口图像及可靠输入焦点，不能将启动/AX读取、预备副本或offscreen替代完整原生验收；不得据此将RS04判PASS或进入RS05。

可选方案A：换用能获取窗口图像且焦点可靠的Windows会话，或由人工按场景提供操作/截图/文件回执；具备WPS环境后补齐，再独立验收RS04。

可选方案B：保留当前自动化已通过和原生有限通过的候选包，缺项继续NOT_RUN，不推进Gate或宣称正式支持。

建议：A。现有验收授权有效，无需再次请求CU授权；若产品出现普通Bug，按已有授权小包修复并复验，不为凑验收改断言。

需要决策的具体问题：可提供的可靠Windows/人工验收会话及WPS环境安排。不是再次请求原生操作授权。

本验收包供独立复核，未推送或新建PR；本轮停止等待独立验收。RS05未启动。
