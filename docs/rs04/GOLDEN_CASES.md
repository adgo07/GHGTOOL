# RS04 独立业务 Golden 候选

状态：**PARTIAL CANDIDATE / G08自动化复验PASS / 原生缺项使Gate BLOCKED**。不构成 RS04 Gate PASS、SUPPORTED 或 Release。本资产不关闭原生Office、中文IME、鼠标、人工DPI及RS01—RS03出口缺项，不引入第二条路线。

## 平台 / Contract 预检查

业务基线为已合并PR63/64的main `1b37e391ec41720e743510e68347fa2d21d160f1`。Frozen锁保持 `Qingzhou-contracts@ee5feb0cc34dbd99790500fadd0c4c932e202a20`；Numeric v1已采用。适用MUST：声明Profile一致、ambient独立、全值精确比较、显示修约不得回流；MUST NOT：不得设置业务epsilon、不得将44/12或44/16归为普通单位换算、不得用生产Calculator输出反造预期。项目Profile为Decimal40 / ROUND_HALF_UP，不是平台统一默认。本包在e0582da候选验收后最小修复GUI/Excel的P04A填写值来源，新增业务资产和测试；没有公共schema、Calculator、Mapping、Frozen或中央Contract改动；未识别需修改中央Contract的冲突。

相关Standard Issue：004/005/006/007/010/014/016/017/018/020。沿用其已批准的软件决定；不改变既有解释。整份当前Mapping仍为 `SM01-2026-10-17-R11-CANDIDATE`；局部软件决定的采用不把整份映射重新标为FROZEN。JSON记当前Mapping文件SHA256及Calculator版本，测试使用固定预期，预期不从运行结果生成。

## 预期依据与独立性

标准事实为GB/T 32151.34式(1)—(16)、表C.2及热量单位关系；可执行例定位Mapping §16.1、§16.5。材料收到基/逐角色碳量、烟气分段/覆盖、物性替代、非化石证明软件核验边界等是已登记Owner软件决定，不能称为发布机构解释。IF97官方参考点验证独立物性实现，不以C.4/C.5历史表值替代当前物性真值。

Golden作者先提交全部输入及逐分项手算，root另以Python标准库Fraction独立复算，不导入生产模块或Golden测试；两者结果一致后固定JSON。生产Calculator仅为被测对象。所有输入和预期十进制采用字符串；测试不得通过float或显示两位数回填预期。

## G01 完整多源合成输入

年度2025（365天）、边界确认，十类排放源全部涉及。明细原值完整保存在 `conformance/carbon_accounting/rs04_golden_candidates.json`。固定碳/挥发分表中百分数按收到基输入，K1/K2/K3均0.35。所有实测标签只表示合成输入渠道，不伪装企业检测资料。

| 分项 | 独立算式（tCO₂） | 固定预期 | root独立Fraction |
| --- | --- | --- | --- |
| 多燃料 | 体积2×.015×.98×44/12；质量3×.3×44/12；质量3t×1GJ/t×.03tC/GJ×44/12 | .1078 + 3.3 + .33 = 3.7378 | 18689/5000 |
| 煅烧 | (10×.9−5×.6)×44/12 + (10×.1−5×.1)×.35×44/16 | 22.48125 | 3597/160 |
| 焙烧 | (10×.3+10×.6−0−10×.6)×44/12 + (10×.1+10×.2)×.35×44/16 | 13.8875 | 1111/80 |
| 石墨化 | (10×.3+10×.6−0−10×.6)×44/12 + 10×.1×.35×44/16 | 11.9625 | 957/80 |
| 烟气 | 1000×10×30×.02×.98×365×24×44/12×10⁻⁹ | .1888656 | 118041/625000 |
| 脱硫 | 100×(.8×.440+.1×.522)+10×.5×.440；分别按批次整剂分母 | 42.62 | 2131/50 |
| 直接排放 | 上述六项求和 | 94.8779156 | 237194789/2500000 |
| 电力 | 购入100×.5+20×.25+非化石10×0；输出10×.5+2×.25 | 购入55；输出5.5 | — |
| 热力 | 购入1000×2800/10⁶×.11 + 500×2000/10⁶×.08；输出200×2800/10⁶×.11 | 购入.388；输出.0616 | — |
| 净间接 | 55+.388−5.5−.0616 | 49.8264 | 62283/1250 |
| 原标准总量 | 94.8779156+49.8264 | 144.7043156 | 361760789/2500000 |

G01正式结果状态预期为 `COMPLETED_WITH_WARNINGS`：2025跨标准实施日期、其他来源电力和未核验证明/来源等提示不阻断。非化石零必须采用独立登记的适用零因子，不能手填0冒充官方身份。其余电力明确OTHER；热力采用显式实测值。直接Canonical算术对照的碳酸盐EF为实测输入，G08 GUI/Excel共同选择已登记C.2缺省；这是明确分列的参数来源对照，不能据数值相同宣称三渠道来源身份完全一样。

G01.H另以3GJ×.03tC/GJ×44/12=.33验证Calculator独立热量路径。当前v11 B.2只支持t/10⁴Nm³，不能据本用例宣布Excel直接支持HEAT路径。G01 GUI/Excel第三燃料共同使用3t、LHV1GJ/t、FCh.03，活动语义相同；不在验收中修改模板或扩大输入能力。

## 八组覆盖与执行入口

| 组 | 覆盖 | 独立预期/证据 |
| --- | --- | --- |
| G01 | 十类源、多燃料、多购售电、非化石、多购售热、正式Record、ambient6/17/60 | 上表；所有分项与三总量exact |
| G02 | 煅烧不同角色、同含量退化、CC零而UCC正、显式干转收到基、非法方法零Record | POL014/016及既有独立Decimal测试；226.829166…、162.6625、18.333333…按p40固定 |
| G03 | 多批整剂分母、多组分、零/空/来源切换 | POL002/010；42.62；复用已有实际GUI/Excel和正式链回归 |
| G04 | 完整覆盖、5天空档、同源重叠、异源同期、单日时长 | POL017/018和Issue020；25.696、25.344、38.544；单日见下文工作修约 |
| G05 | 独立已知焓、实测/缺省因子、内部已计燃料不重复、官方物性点及产品域 | .308/.224；官方物性容差只核参考有效位，不用于业务判定 |
| G06 | 因子自身期间、实施日提醒、非化石证明边界、表5明确身份 | 精选既有来源/期间/冻结身份回归，方法名列JSON |
| G07 | 非法参数零新增、缺失与不涉及、外部补充空/零/正值 | Mapping VAL/POL及既有正式入口回归，方法名列JSON |
| G08 | G01实际Qt控件输入、v11工作簿、输入语义/来源/方法对账、项目保存重开、预览零Record、重复成功追加、冻结Record/Word | 独立专项runner，保留来源语义exact断言；e0582da时FCh来源FAIL保留；修复后完整exact语义复验PASS，非原生Office证据 |

JSON的 `existing_tests` 明确列出复用方法，专项验收按这些完整方法名单独执行；导入失败或方法不存在必须失败，不跳过。新模块只含6项新Golden方法，不向全量discover重复添加既有用例。G08位于 `docs/rs04/acceptance_g08.py`，不会将已知Gate失败带入普通全量回归。业务语义比较保留数值、单位、来源类型、方向、方法及监测覆盖，真实Catalog factor_id不忽略；仅生成ID及GUI控件/Excel单元格定位分别保留为渠道provenance。材料对照的是标准化业务语义，不能声称原始Canonical字节一致。Qt离屏不替代原生Office或鼠标/IME/DPI验收。

### G08历史来源失败与修复复验

同一烟气FCh=.02tC/GJ，GUI生成 `STANDARD_DEFAULT`，Excel生成 `USER_DEFINED`，两者都没有绑定factor_id。这是e0582da时点的实质来源元数据差异，不能按渠道生成ID忽略，也不能据数值相同判来源parity通过。GUI从 `_fume_segment_inputs` 调 `_process(..., FumeIncinerationInput, row)`，标量FCh经 `FumeIncinerationInput.__post_init__` 的 `_coerce_parameter` 默认来源；Excel `_parse_fumes` 经 `_factor_cell` 采用用户值。定位：`packages/ui/carbon_material_page.py`、`packages/standards/carbon_material.py`、`packages/excel/appendix_b.py`。该项是实现缺陷候选，不是新标准疑义，不新增Standard Issue或改标准解释。

最小复现是本G01全源样例中的单烟气段（1000/10/30/.02/98%、2025完整年）：GUI实际控件组装 `_input` 与v11 B.6回导，分别检查 `fume_segments[0].measurements.fch.source_kind`。e0582da时专项runner完成项目、记录和冻结报告测试后，以原始exact语义差异断言正式FAIL。禁止以负向差异断言将该组改报PASS。

e0582da样例另保留热力原始差异：边界外购热两渠道同为OUTSIDE，但供热燃料声明GUI=False、Excel=None；输出热力GUI为OUTSIDE/False，Excel为UNCONFIRMED/None。外购已明确边界外，输出不要求购入热源资格，这些字段在相应路径不承担同一资格门槛；后续核对确认两渠道样例没有录入相同J/K声明，故只把工作簿购入/输出均明确填边界外/未计入以匹配GUI；没有改生产或exact断言。原空白解析仍保持None、输出空边界仍UNCONFIRMED，4/4 importer核验见[热力声明证据](heat-declarations-verification.json)。

### G04 单日的精确参考与声明Profile结果

数学有理数为44/625=.0704。当前已版本化式(9)helper在p40/HALF_UP先求44/12，再按Q、QVar、HM、FCh、FOx、T、24、该系数、10⁻⁹逐乘；声明Profile结果为 `.07040000000000000000000000000000000000001`。root另用Decimal40独立复算：系数3.666666666666666666666666666666666666667，前项积19200000.00，乘系数70400000.00000000000000000000000000000001，再乘10⁻⁹。JSON并列数学参考与工作序列预期，正式测试exact，不设epsilon。该末位不是标准打印真值，也不以数学等价重排替换既定正式求值序。依据为Mapping式9、locked Numeric §8/11.1、版本化helper调用序及既有 `test_b_fume_segments` 对数值参考的注释，不构成新软件解释。

## 本地验证与限制

执行环境：根既有.venv Python3.12.14，当前隔离工作区；Qt采用进程内offscreen。日志保留于 `tmp/rs04-golden/`。沙箱中Qt原生DLL初始化失败；将TMP/TEMP限定已存在目录仍失败，同解释器沙箱外执行可加载，不修改依赖或换Python。

初轮 `initial.log`：5项，1通过、2夹具失败、2环境导入错误；夹具补齐FGD设施/批次/组分身份并改正手填电力单位后 `direct-retry.log` 2/2通过。`qt-first.log`：2项失败，分别为B.7合并格填写错误及上述单日有理数/工作修约预期未区分；`qt-second.log`保留B.8非化石文字填错导致的夹具诊断。均保留原失败，不改生产或放宽exact。最终结果由实际完成的定向日志与本阶段报告记录，候选验证通过也不关闭整体Gate。

执行命令：`python -m unittest tests.test_rs04_golden -v`（明确使用既有Python3.12.14路径）。root其他已完成的Numeric/独立算术/IF97/runtime/分段六模块101/101证据位于 `tmp/rs04-regression/core-regression.log`，与本组重叠不累计总数。

最终普通Golden定向：`python -m unittest tests.test_rs04_golden -v`，`golden-six-final.log`，**6/6通过、5.294s、exit0**。本地执行，不是GitHub Actions。

精选既有17项方法（JSON列出的完整名单）在 `candidate-suite-first.log` 实际执行，17/17通过；该轮历史临时 `load_tests` 同时加载7项新测试，总计24项中23通过、1个自有材料投影字段名错误，77.713s、exit1。临时加载钩子现已移除，未把这轮写成全通过；后续投影修正及G08实质来源缺陷按独立runner分列。命令为当时 `python -m unittest tests.test_rs04_golden -v`，不得将其历史24项清单冒称当前六项模块的清单。

最终G08专项命令：`python docs/rs04/acceptance_g08.py -v`，`g08-source-fail-final.log`，**1项、0通过/1失败、37.235s、exit1**。该次已实际完成GUI/Excel十源与三总量exact、三条Record状态、项目保存重开、预览不新增、两次Excel成功追加、全部历史快照/资格与ReportModel相等、禁止当前Calculator/Resolver/整个Catalog连接情况下Word渲染；随后最后的来源语义断言正式失败。普通六项成功不能覆盖本失败。

中间的 `g08-acceptance-final.log` 保留验收脚本拦截不存在的Catalog方法导致ERROR；已修成实际 `_connection` 防线。`golden-final-attempt.log`、`parity-quantity-retry.log`及`parity-semantic-diff.log`分别保留字段/测试单位投影退修与真实来源差异首次完整诊断；没有覆盖旧失败。上述为e0582da候选验收时点：当时未执行全量回归、GitHub Actions、原生Office及Release门禁，未修生产，G08失败。后续最小来源修复与当前自动化结果见下节，不反写历史。

## 来源修复后的最终自动化复验

沿用既有来源策略：P04A-FCH没有已采用的目录缺省绑定或来源选择器；新GUI输入显式USER_DEFINED，Excel保留用户输入来源和原提醒，不因与C.1焦油值同值取得官方身份。新回归验证`.02`和恰等C.1焦油`.022`都无factor/source/version身份；缺失仍缺失、错误零Record。未改Domain默认、公式、Calculator/算法版本、正式数值、热力生产或历史Record/Word。

根既有Python3.12.14、隔离worktree、进程TMP/TEMP=tmp/rs04-fume-fix/temp、QT offscreen，沙箱外本地执行：`python -m unittest tests.test_rs04_fume_sources tests.test_b_fume_chain tests.test_rs04_golden -v`，27/27（来源2、既有烟气链19、Golden6），202.596s、exit0，原日志tmp/rs04-fume-fix/targeted-final.log。`python docs/rs04/acceptance_g08.py -v`，1/1、52.757s、exit0，原日志tmp/rs04-fume-fix/g08-final.log。原`assertFalse(differences,repr(differences))`保留；仅结果打印按真实差异动态表述，不改exact要求。

两组与此前101及六项Golden有覆盖重叠，不累计全量。e0582da的1失败/37.235s及原日志不抹去，修复后结果不能反写历史。用户恢复后的[原生最终回执](native/2026-11-18-native.md)仅两项限定PASS（源码导航、Excel读取），其余NOT_RUN；0Record、无原生保存副本，WPS缺失；完整Gate BLOCKED，自动化PASS不代替它，完整RS04不据本组自动宣布PASS或SUPPORTED。

当前来源修复代码及测试本地提交`92aa10b7ba5da899390f8eac4564ab600856bf32`；定向测试在随后提交相同内容的工作树执行，不称新GitHub CI。

原生剩余项需要可获取图像/可靠焦点的Windows会话或人工操作回执，以及WPS环境；无需再次CU授权。独立复核未发现其他明确RS04硬前置；真实企业/许可/干净机/正式发布与全量Release归RS05，中央Excel Numeric OPEN/PARTIAL与GAP009不另作为新阻塞。RS05未启动。
