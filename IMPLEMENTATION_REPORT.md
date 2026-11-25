# 九项目录与炭素功能完善

## 平台 / Contract 预检查

起点 GHGTOOL@1b37e391ec41720e743510e68347fa2d21d160f1；结合 5c5e857 核算产品规则、fe3a780 炭素验收分支。Frozen 源按 platform-lock.json 锁定 Qingzhou-contracts@ee5feb0cc34dbd99790500fadd0c4c932e202a20。适用 Architecture V2.1、Numeric v1 和项目 Decimal40 Profile：UI 和数据访问分层，采用值、版本和来源可追溯，显示修约不回流计算，IF97 物性参考点容差只用于核验。现有项目差异获准，无中央 Contract 修改。UI、标准治理指南按中央已合并的 829853a943c421e0b9864d84f3d94970d2ddf688 核对。

## 本轮产品变更

- 按官方原始目录页和本地原文封面核对九项标准编号、版本及日期。修正钢铁标准已实施后仍显示即将实施的问题。水泥原文封面与官方目录发布日期相差一天，已登记 GHG-STD-32151-8-001。保留目录发布日期，实施日一致。未改变正式业务解释。
- 九项目录支持文件名和键盘中常见标准编号写法。多项实现注册时，直接发起业务可明确选择标准，取消保留此前页面，同一页面切换标准实际切换编辑器。Excel 仅展示和接受当前标准的项目输入；显式版本封套缺失标准版本时拒绝恢复。
- 旧项目升级副本单独核算，原项目及正式记录保留。清除副本中原单元的记录链接，避免历史归属指向新项目。
- 纳入先前 RS04 已验证的烟气手填参数来源修正与同输入十源对账，关联炭素问题 016、020。其余物性、热力及跨源核验参照 009、014、015、017、018。早期验收证据见 docs/rs04/；新测试独立记录。
- 增加附录 B 混合算例，走 Excel 预览、保存、移除源表、重开、正式核算、Record、Word。独立预期：燃料 1.25×389.31×0.0153×0.99×44/12 = 27.0273601125；脱硫 10×0.9×0.44 = 3.96；直接量 30.9873601125 tCO₂。间接量 (100−2)×0.5306+(1−0.5)×2800×0.001×0.11 = 52.1528 tCO₂。合计 83.1401601125 tCO₂；Word 展示 83.14。
- 为实际 Windows 独立包增加 Excel、项目恢复、IF97、SQLite 和 Word 业务诊断。使用临时数据库、1 t 过热蒸汽、0.0035 MPa、26.85 ℃。按 IF97 表 15 打印焓值及精度验证独立包；正式计算仍采用原物性输出。

## 本地验证

python scripts/validate_canonical.py：1 次通过，9 标准、12 来源、102 参数、138 因子；pip check 校验当前 3.12 环境通过。python -m scripts.standalone_entry --probe-accounting（源码，离屏）取得 0.2804902595924022000 tCO₂ 和含 IF97 的 Word。14 项定向断言通过，首轮目录用例清理存在一个 SQLite 句柄错误；显式关闭测试连接后，原目录用例再次执行 1/1 通过。本次没有新 GitHub Actions 回执。

## 九项标准交付范围

| 标准 | 适用对象 | 实施日 | 当前功能 |
|---|---|---|---|
| [GB/T 32150—2025](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=6E4997D6B3118055931BC13C71B9A452) | 工业企业通则 | 2026-07-01 | 通用规则及参数引用 |
| [GB/T 32151.34—2024](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=E32D6CB8AF14D795CC640F8BBC85538D) | 炭素材料生产企业 | 2025-03-01 | 炭素核算、项目、记录和 Word |
| [GB/T 32151.1—2015](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=C3AD3D9EA0DA87FEA0344B960CDF0073) | 发电企业 | 2016-06-01 | 目录、检索及官方原文入口 |
| [GB/T 32151.4—2026](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=D9326C7BB9C30346C0BFEA26F1450444) | 铝冶炼企业 | 2026-08-01 | 目录、检索及官方原文入口 |
| [GB/T 32151.5—2026](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=31093310962538CE25DAA30330B1BA83) | 钢铁生产企业 | 2026-10-01 | 目录、检索及官方原文入口 |
| [GB/T 32151.7—2023](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=59EEEA566EF58A3065BE81C31F37F34D) | 平板玻璃生产企业 | 2024-07-01 | 目录、检索及官方原文入口 |
| [GB/T 32151.8—2023](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=DD40B4BCA50AA5F90469E38EBB86CD26) | 水泥生产企业 | 2024-07-01 | 目录、检索及官方原文入口 |
| [GB/T 32151.13—2023](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=C659D4569181F800FB5887D1A3514571) | 独立焦化企业 | 2024-07-01 | 目录、检索及官方原文入口 |
| [GB/T 32151.41—2024](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=6B813C7EFCC0BF81BDEA9458BCFDA3F4) | 工业硅生产企业 | 2025-04-01 | 目录、检索及官方原文入口 |

## 炭素实施经验在本次的应用

- 对照此前烟气热值含碳量的来源丢失案例，在十源 GUI 与 Excel 对账中同时核验来源身份、期间、采用值和正式记录。外部补充排放单列，核心合计与扩展合计分别断言。
- 旧项目升级为独立副本，新项目的单元不继承原记录链接。直接打开已保存的标准输入时按注册实现定位。多标准路由只用测试替身验证，生产目录仍只注册炭素计算。
- 按此前窄窗首点不能定位、WPS 缺失、Word 分页未核实的待办，在开发机取得新证据。96 DPI 单屏上验证 960×600、1280×800 窗口，目标窗口收到 Windows 鼠标和中文字符消息；Qt 进程缩放 150% 下用新窗口和数据库连接恢复草稿。保存草稿后 1 个项目、0 条正式记录。拼音输入法候选操作和双屏移动仍待实测。
- 复用同一份冻结记录核对 Word。WPS 从 12 页缩减至 8 页，Microsoft Word 同为 8 页、11 张表。新旧报告所有非空段落及表格内容一致。Excel 及 WPS 各另存四份，八次回导均取得独立预期，异常各定位一次到“软件补充!B5”。详见 [原生验收记录](docs/rs04/native-acceptance.md)。

## 本地验证与复核包

| 执行入口 | 已观察结果 |
|---|---|
| 最终版 tests.test_b_external_review、tests.test_rpt02_appendix_b、tests.test_rs03_excel_project_workflow | 33/33，含 PR52 原始 Word 哈希和最新记录精简版 |
| 九项适用范围、目录持久化、页面和交付模块合组 | 72/72。首次运行 71 通过、1 项因项目虚拟环境缺 pip 报错；以 Python 3.12 自带 ensurepip 离线补齐后整组通过，wheel、sdist 与安装后模板字节均已核验 |
| tests.test_b_external_excel、tests.test_rpt02_appendix_b、混合算例 | 20/20 |
| tests.test_standard_dispatch、tests.test_g04_catalog | 28/28，含九项标准 PDF 文件名与“碳素”检索、不同标准间的项目定位 |
| QT_QPA_PLATFORM=windows，tests.test_pr59_compatibility_navigation | 9/9，含窄/宽窗口错误定位和旧项目恢复 |
| tests.test_rs04_golden 等来源回归 | 8/8 |
| docs/rs04/acceptance_g08.py | 十类排放源 GUI/Excel 对账，离屏 1/1、Windows 原生 Qt 1/1（69.020 秒） |
| scripts.build_standalone、scripts.smoke_standalone | 已构建、审计归档、两次独立启动、中文翻译和图标验证通过；包内实际业务链合计 0.2804902595924022000 tCO₂ |
| Windows 原生 Office 实测 | Microsoft Excel、WPS 表格各 4 份回导；Microsoft Word、WPS 文字均通过分页抽查 |

九项原生 Qt 详情页逐项核验为 9/9，使用包内 catalog.sqlite 核对官方链接及入口状态。将实际 ZIP 解压到含中文及空格的目录，给测试进程清除 Python/Qt 开发路径并仅保留 Windows 系统 PATH。中文用户目录中的包内 IF97 业务复核通过；真实 Windows 窗口两次启动后均通过关闭消息正常退出，退出码均为 0。该测试位于开发机。

最终 Windows 包的清单 SHA 为 5a8658b18a803930c4976ac0d0f8d6865ef66bf5，含分页兼容修复 11194d3。ZIP 收录 246 个文件、66,654,993 字节，SHA-256 为 525e56201ab79cb3e2fae01338c5be36d2a17dd79208a0c62fb71ef794e009fd。目录数据版本 2026.11.25-standards.2。开发机为 Windows 10 专业版 22H2（19045）、64 位。文件位于任务工作树，可直接打开：

- [Windows 复核 ZIP](dist/acceptance/青舟温室气体排放核算软件-九项目录复核版-5a8658b.zip)
- [炭素合成样例 Word](build/office-delivery/05-synthetic-QA-frozen-record.docx)，[Microsoft Word 实际分页 PDF](build/microsoft-delivery/核算报告.pdf)

报告分页按正式记录创建审计中保存的布局版本选择；既有记录没有该标记，继续使用原分页。未迁移或更新历史数据库。已对旧 PR52 原始项目两次重开并逐字节检查 Word 主文档 XML 哈希；当前复核样例用精简和原分页分别导出，37 个非空段落及全部 11 张表的单元格文字一致。


## 通则与七项原文映射

[GB/T 32150—2025 通则对照](specs/common/GB_T_32150_2025_ACCOUNTING_MAPPING.md)覆盖边界、计量单位、数据来源、质量保证、回收与非化石电力条件。炭素沿用[已批准的标准映射](specs/carbon_accounting/GB_T_32151_34_2024_MAPPING.md)。

2026-11-25 用户明确批准提前开展 Stage A。对七份映射逐项核验了七份原件哈希、官方目录和问题链接；独立分数运算校对七个手算例，7/7 通过。每份工作稿注明官方目录、原件 SHA-256、PDF 页码、条款和式号，并提供条件输入和独立手算例。请按以下顺序任意抽看。原文与技术判断分别记录。当前审核状态为草案。

| 原文映射 | 这次核对的行业差异 |
|---|---|
| [发电](specs/carbon_accounting/GB_T_32151_1_2015_STAGE_A.md) | 燃煤热值与单位热值含碳量分别加权，外购电量按其自身计算 |
| [铝冶炼](specs/carbon_accounting/GB_T_32151_4_2026_STAGE_A.md) | 区分企业、单元工序、电解阳极消耗、阳极效应和厂内预焙阳极生产 |
| [钢铁](specs/carbon_accounting/GB_T_32151_5_2026_STAGE_A.md) | 企业与六个主要工序分开，区分工序间二次能源转移和跨边界进出 |
| [平板玻璃](specs/carbon_accounting/GB_T_32151_7_2023_STAGE_A.md) | 企业与生产口径分开，生产净电量扣余热电站供电量 |
| [水泥](specs/carbon_accounting/GB_T_32151_8_2023_STAGE_A.md) | 熟料 CaO、MgO 扣除非碳酸盐来源，熟料净电量扣余热电站发电量，替代燃料及协同处置单报 |
| [独立焦化](specs/carbon_accounting/GB_T_32151_13_2023_STAGE_A.md) | 三种炉型、煤气回炉、其他副产品及回收 CO₂ 的气态和液态分别核对 |
| [工业硅](specs/carbon_accounting/GB_T_32151_41_2024_STAGE_A.md) | 同品种燃烧与还原用途分账，电极、碳酸盐、尿素分别映射 |

## 待确定事项

| 对象 | 原文问题或产品选择 | 当前处理 |
|---|---|---|
| 通则 | 废弃物和逸散分项在总量式中的归属 | GHG-STD-32150-001，具体行业逐项核对，保留原文式（6）的符号 |
| 铝冶炼 | 6.1 d) 提到扣除封存、利用量，但式（1）未列扣项 | 已登记 GHG-STD-32151-4-001，需权威解释后确定正式总量 |
| 钢铁 | 外购且用于电炉的电极同时出现在式（8）、（9）相关文字 | 已登记 GHG-STD-32151-5-001。需要明确同一笔电极的归属 |
| 独立焦化蒸汽 | 原文指定表外内插，产品选定统一 IF97 | 已登记 GHG-STD-32151-13-001。后续以标准表内点和表间点比对并确认披露方式 |
| 独立焦化焓表编号 | 正文写 C.6、C.7，附录实际为 C.3、C.4 | 已登记 GHG-STD-32151-13-003。1 MPa、210 ℃ 的手工内插与 IF97 相差约 1.00116 kJ/kg |
| 独立焦化导热油 | 表 1 有导热油量和温度，正文仅提供热水和蒸汽的质量折热公式 | 已登记 GHG-STD-32151-13-002。已有热量可核对，仅有油量温度时需补充方法依据 |
| 水泥目录 | 原文封面与官方目录发布日期差一天 | 暂用官方目录日期；实施日期一致，GHG-STD-32151-8-001 |
| 新建项目年份 | 当前新建及重置默认 2025，期间会影响适用参数 | 建议默认上一个完整自然年并允许改选；待用户确认。已保存项目继续按原期间恢复 |

七项 Stage B、行业算法、正式验收仍按原路线安排。需要您就铝、钢、焦化口径作决定时，可先指出认可的权威解释或实际样例；已整理的其他条目可独立复核。
