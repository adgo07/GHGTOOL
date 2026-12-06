# 全量代码审查实施报告

工作分支 `fix/full-code-audit`。实施比较基线为 `origin/main@cccd653eceb845d4cf1649aa75bb32734ecd9b50`。审查使用的代码快照为 `4bbbf8a5`，实施前逐项检查主线差异。待独立验收。

## 平台与标准预检查

平台基线为 `Qingzhou-contracts@ee5feb0cc34dbd99790500fadd0c4c932e202a20`。适用的 Frozen 文件为 Architecture V2.1、Numeric Contract v1 与 Numeric Profiles v1。落实 Application/Domain 与 Qt、SQLite、Excel/Word 对象的分层边界，并继续依赖同一标准版本的 Canonical 输入及 Calculator。正式比较保留全值十进制比较，项目声明的精度、舍入和调用方 Decimal 上下文独立性继续有效。历史项目、正式记录、规则和报告按现有版本读取。检查归类为仓内分层缺陷及维护问题，未发现需要修改中央 Contract 的冲突。

本轮涉及既有登记事项，包括物料 004/016/018、电力 007–011/014/021/022、热力与 IF97 003/015/017/019、烟气 020 及国家因子政策 GHG-POL-NCSC-001/002。沿用其软件决定。未新增标准问题或改变既有解释、适用工况、方法、冻结正式结果和验收状态。标准目录提供元数据，运行注册、产品组合及独立验收状态各有既有依据。

## 实施内容

| 范围 | 处理 |
| --- | --- |
| 核算、规则与来源 | 按来源拆分炭素 Calculator 和输入、结果、证据模型。归并物料输入结构、燃料单位、目录绑定事实匹配及规则追溯重复代码。现行 G05 规则表迁至标准层，抽分 Resolver 查询步骤；逐项对比 41 条通用及 10 条行业规则对象。参数查询实现更名为 `catalog_parameter_queries.py`，旧导入继续指向同一实现。旧蒸汽参考表离开生产计算路径，保留旧调用入口与测试基准。 |
| 桌面入口与界面 | 拆分首页、标准库、因子库、Excel 导入、历史和设置页面；炭素页面按输入控件、选择器、项目状态和反馈拆分。炭素协调页约从 9,270 行缩至 970 行。燃料、脱硫及电热输入装配和证据判断在无 Qt 的 Application 边界执行，桌面组合入口统一注入服务。 |
| Application、持久化和 Word | Excel 读写适配器归入 Excel 层，使用 Application 的 Canonical 输入。冻结报告模型、项目 DTO 与字段协定下沉，SQLite 事务和项目载荷编解码分开。Word 导出用例验证冻结记录、既有报告审计顺序和路径安全。报告共用表格工厂、来源标签与数值展示助手。 |
| Excel 附录 B | 按表拆分读取实现，归并 FCh 和脱硫缺省值采纳路径，保留用户填入值、来源与诊断。核验过的母版结构用于历史格式识别和校验。统一运行、发行及分发验证使用的母版身份和能力表。v1 由兼容夹具覆盖，当前分发 v2 至 v11。 |
| 目录、打包和死代码 | 去除空预留包、无引用协议、目录的五个无引用方法及冗余兼容转发。完整产品的动态加载和 PyInstaller 模块验收使用同一显式年度注册。001 目录仅在确切的后续可选表缺失、且历史和元数据确认版本时返回空。现代目录缺表及其他 SQL 错误报告失败。SQLite 迁移脚本按包资源定位。成品诊断与启动分拆，保留原有命令行验证。 |
| JSON 与历史快照 | 共用七处排序紧凑序列化与两个规则相同的 Canonical JSON 读取器。保留各格式的非有限值策略、数据转换、错误类型与消息。记录快照遇语法损坏报告具体字段，完整校验各组成部分后才判为旧版或详版。 |
| 测试与执行工具 | 共用重复的核算、旧版母版及 UI 场景夹具，继续验证各流程自身的断言。增加静态分层边界守卫，低风险清理覆盖的测试文件由 5,382 行收敛到 5,229 行，保留全部 120 个测试名称及其独立断言。保留历史证据路径、模板派生工具与成品独立验收。调整 PR 并发和独立配置的门禁顺序。 |

## 本地 Windows 验证

主要运行环境为 Python 3.12.14。桌面自动化测试使用 Qt 离屏环境。专项命令之间存在覆盖重叠，各项数量单列。

| 验证 | 命令 | 结果 |
| --- | --- | --- |
| 目录、迁移与旧库兼容 | `python -m unittest tests.test_g02_persistence tests.test_electricity_region_persistence tests.test_g04_catalog` | 29 通过，0 失败。覆盖 001 缺表兼容、现代库缺表、其他 SQL 错误及 002 区域字段兼容。 |
| 冻结样例与跨标准 | `python -m unittest tests.test_g06_carbon_material tests.test_remaining_cross_standard_golden tests.test_rs04_golden tests.test_uat01b_material_steam` | 基线与候选各 45 通过，0 失败。 |
| 正式记录与 Word 基线对照 | `python scripts/industry_word_acceptance.py <空输出目录>`，分别在基线和候选执行 | 各生成 52 条 Excel 来源的正式记录及 52 份 Word。逐版次对比总量、独立预期、单位、表数和标题，52/52 一致；解包 `word/document.xml` 后对比表格单元格文本，12,196/12,196 一致。 |
| 附录 B 历史模板 | `python -m unittest tests.test_exb01_template_acceptance tests.test_fuel_power_template_v5`；`python -m unittest tests.test_g08_delivery -k template` | 13/13 与 4/4。覆盖 v1 至 v11 的兼容矩阵。 |
| 分发母版 | `python scripts/verify_distribution_templates.py --output-dir <输出目录>` | wheel、sdist 和安装目录均核对 10 份分发母版的字节身份。 |
| Windows 全配置成品 | `python -m scripts.build_standalone --output-root <输出目录>`；`python -m scripts.smoke_standalone <成品目录>` | PyInstaller 6.22.3 构建通过。PNG/SVG、中文翻译、炭素 Excel → 项目 → IF97 → Record → Word（0.36463733747012286000 tCO₂）和因子目录通过。年度探针精确核对 51 个结果、19 项来源拦截和 8 个资源字节；两次隔离启动分别用时 2.5 秒和 2.0 秒。 |
| 迁移分发资源 | `python -m pip wheel --no-index --no-cache-dir --no-deps --no-build-isolation --wheel-dir <输出目录> .`；Windows PyInstaller 冻结资源探针 | wheel 内 14 个迁移 SQL 与源文件逐字节一致，空审计包已退出分发。PyInstaller 6.22.3 冻结探针读取全部 14 个相对路径，全配置成品亦含 14 个 SQL。 |
| Canonical JSON、项目、历史记录和目录指纹 | `python -m unittest tests.test_canonical_project_inputs tests.test_project_workspaces tests.test_rs02_record_evidence tests.test_g07_records tests.test_record_summaries tests.test_g02_persistence tests.test_factor_library_context tests.test_enterprise_input_boundaries` | 72/72。验证合法历史快照与损坏字段的区别，以及项目恢复、年度输入与目录指纹。 |
| Excel 入口、历史模板与项目链 | `python -m unittest tests.test_exb01_ingress tests.test_b_fgd_legacy_templates tests.test_b_electricity_channels tests.test_b_heat_chain tests.test_b_fume_chain tests.test_main_integration_excel tests.test_pr46_parameter_source_policy tests.test_exb01_template_acceptance tests.test_fuel_power_template_v5 tests.test_b_external_review` | 115/115。另跑 GUI/Excel、正式记录及冻结 Word 联合 7/7，和迁移参数查询后 FCh 5/5。 |
| Windows 启动、目录、注册和发布检查 | `python -m unittest tests.test_g00_layout tests.test_g02_persistence tests.test_electricity_region_persistence tests.test_g04_catalog tests.test_standard_dispatch tests.test_industry_output_identity tests.test_energy_enterprise_word tests.test_standalone_industry_probe tests.test_build_environment tests.test_g08_delivery tests.test_ui_chinese tests.test_startup_logging` | 105/105。 |
| 领域计算与规则 | `python -m unittest` 运行 `tests.` 下的 `test_g01_decimal_units test_g01_models test_g01_domain_dependencies test_g05_rules test_g05_multi_electricity test_g06_carbon_material test_b_heat_if97 test_b_heat_specialist test_b_heat_runtime test_b_fgd_specialist test_b_electricity_table5_policy test_b_electricity_queries test_b_electricity_channels test_b_material_normalization test_b_fume_segments test_qzc_n01_c_numeric_unit_pilot test_numeric_contract_v1_adoption test_uat01b_material_steam test_uat03_rules test_g04_catalog test_grid_enterprise test_energy_enterprises test_fuel_power_runtime_policy test_business_field_policy_isolation` | 328/328。完整 G06、p50 试点、边界阻断的冻结快照散列与基线相同。最后收拢目录参数查询后，电力政策、G05 规则和燃料输入 8 个模块 58/58。 |
| 桌面业务与记录 | `python -m unittest tests.test_business_pages_visual tests.test_p3_ab_standards tests.test_p3_df_factors tests.test_record_summaries tests.test_p3_c_records_ui`；`python -m unittest tests.test_carbon_material_fuel_inputs tests.test_p3_df_accounting tests.test_b1_fuel_consumers tests.test_pr46_fuel_confirmation` | 70/70 与 31/31，覆盖标准与因子、冻结记录、炭素录入及目录与自定义燃料来源。 |
| 电热与脱硫输入下沉复验 | `python -m unittest tests.test_b_electricity_channels tests.test_b_heat_chain tests.test_uat03_page tests.test_g06_page.G06PageTests.test_legacy_project_steam_kg_and_manual_enthalpy_restore_without_loss`；`python -m unittest tests.test_g06_fgd_ui` | 42/42 与 7/7。覆盖旧蒸汽项目恢复、燃料与购售电业务口径及脱硫输入。 |
| 分层、独立宿主与 Word 导出异常 | `python -m unittest -q tests.test_architecture_boundaries tests.test_offline_standard_dispatch tests.test_independent_hosts tests.test_report_export_review` | 24/24。验证模块依赖、独立配置组合、离线分发能力及同名文件竞态的安全报错。 |
| 独立本地回归 | `python -m unittest tests.test_architecture_boundaries tests.test_report_export_review tests.test_b_external_review tests.test_independent_hosts` | 22/22，88.964 秒。复核架构守卫、冻结记录与 Word、外部 CO₂ 结果及独立配置。 |
| 交互场景脚本 | `python scripts/uir04_manual_gui_acceptance.py` | A 至 E 共 5/5。相同煅烧输入仍分别覆盖拒绝和成功路径。 |
| 发布归档往返 | `python -m scripts.verify_release_archive <成品目录>` | 257 个可见文件，ZIP 往返后 manifest 对账通过。 |

JSON 对照以同一炭素输入调用 `encode_canonical_input`，分别核对外层封套和专用载荷。基线与候选的 2,139 字节封套及 2,004 字节载荷逐字节一致。两个解码器分别测试重复键、NaN、截断文本和非字符串输入，共 8 个异常类型及消息一致。用 `build_catalog_database` 重建的数据库文件散列和 `reference_data_identity` 同样一致。

上述成品取自并行整合期间的工作树。EXE SHA256 `f0613ed6f8c96ad4e0bfed81993e63c44f1820da621ec98c4a374b9a41e0a529`。独立配置 Windows 成品、Inno 安装与人工逐标准 Stage D 未在本轮本地执行。最终提交的 GitHub Actions 状态以相应 PR 检查为准。历史未决工况继续见[标准问题台账](STANDARD_ISSUES_REGISTER.md)。

静态守卫精确列出 50 条现有跨层导入，包括 7 条旧接口兼容、4 条桌面文件适配器、27 条类型、异常、文案或字段元数据导入，以及 12 条仍调用领域行为的 UI 导入。新增跨层边和失效许可均会报错。

## 审查取舍与兼容

- 采用显式年度实现注册，并用它校对成品中动态载入的模块。目录中列出的标准用于查询资料。一个版次能启动和出记录的证据来自运行入口，独立验收另有要求。保留既有支持状态，标准目录整理与模块目录全面重排延期。
- 保留历史 Excel v1–v11 读取、旧项目输入封套、运行时表单状态映射和冻结报告读取。旧项目仍会用到数字索引及旧热力、电力、物料输入的恢复。只移除空包和经全仓引用检查确认无调用的接口。仍被脚本、测试或非桌面宿主使用的 workbook/仓储/查询兼容导入继续转发到当前实现。
- 保留仍可复核结果的工具及审核证据。`industry_word_acceptance.py` 用于这次 52 个版次的基线对照。P3-AB 与标准输入脚本用于重现不同平台和场景，按历史提交保留。N 性能脚本、相关 benchmark 夹具和 Excel 受控母版派生脚本继续按对应证据使用。历史截图和重复证据沿用原路径，本轮未收到外迁授权。源码调用点和固定 SHA 用于判断哪些测试与脚本继续承担复验。
- 共用 JSON 写法的地方使用相同键顺序、紧凑分隔和 Unicode 策略。Canonical 输入拒绝重复键和非有限常量；项目外层载荷维持既有历史读取条件及项目错误提示。记录 JSON 负责解码已保存证据并报告损坏字段。持久化增加快照版本字段需单独设计，当前保留现有列及合法历史数据的识别。原生 Excel/WPS 操作未执行。旧 Qt 控件依然参与历史工作区恢复，留在现有兼容路径。界面校验定位仍沿用现有字段 ID 转换与旧草稿回填的对应关系，全局目标注册、统一反馈和项目流程另行设计。
