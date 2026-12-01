# 审查后清理与炭素草稿恢复

## 平台 / Contract 预检查

业务基线为 GHGTOOL 主线 2bb20cd7afb008a36155ed8efe37878c0fa3e519，包含已合并的 PR #73。本轮实现提交为 db1f302ce12778e9626e08fb5f181c67826bf450。中央 Frozen 基线为 ee5feb0cc34dbd99790500fadd0c4c932e202a20。Architecture V2.1 要求隔离 Qt 表单状态、可恢复的 Workspace 与不可变的正式 Record。报告使用已冻结的输入、结果和参数，只在显示端修约。本轮沿用项目的 Decimal Profile，未修改任何 Calculator、舍入规则、数据模型或数据库迁移。当前 UI 指南 v0.2 要求操作失败原因就近可见。本任务不涉及中央公共 Contract 的变更，无冲突，无需中央修订。相关既有取值政策为 GHG-POL-NCSC-001、GHG-POL-NCSC-002，本轮无新增 Standard Issue，未改变既有标准解释。

## 修改及规模

- 因子库页面和离线成品探针共用 FactorLibraryQuery。移除已退出页面的全库混合搜索、原表渲染、结果类型与转发方法。测试直接核对国家库原值、绑定、版次与蒸汽参考数据。
- 候选规则验证器从 Application 原样移入 scripts。验证 CLI 和构建期投影仍可读取同一批规则。两条路径的 Git blob 相同，原审阅资产的来源 SHA 保持有效。
- 炭素页面显式保存和成功记录关联共用当前核算单元的草稿采集。购入与输出方向分别保留临时值，按业务值恢复选择的逻辑同时服务新草稿与适用的旧表单。仅按索引保存的旧下拉框继续按索引恢复。
- 项目读写捕获存储异常。损坏的 JSON、文件访问权限与其他存储故障显示不同提示；首页打开失败或取消时返回失败状态。附录 B 的普通文本直接显示，有限数值才进行修约、极小非零数的科学计数展示和精确值说明。
- 实现提交中，应用入口及 packages 的物理行数净减 2,308 行，其中 2,038 行原样移入开发工具，另净减 270 行。Git 识别移动后，包含测试、脚本和说明的实现提交新增 245 行、删除 481 行。

## 本地验证

- Windows / Python 3.12.14，Qt 离屏。执行 python -m unittest tests.test_accounting_projects_ui tests.test_exb01_rpt02_integration tests.test_project_workspaces，39 项通过、0 失败，覆盖项目保存和重开、脏状态、旧项目、正式关联、历史 Word。
- 执行 python -m unittest tests.test_business_rules_candidate tests.test_business_rules_candidate_assets tests.test_business_rules_candidate_paths tests.test_business_rules_candidate_revisions tests.test_business_field_policy_isolation tests.test_fuel_power_runtime_policy tests.test_b_material_policy，Python 3.12.14 下 91 项通过、0 失败。另以隔离环境运行规则验证及投影命令，构建的 wheel 与 sdist 均不含候选加载器。
- 执行 python scripts/build_standalone.py --output-root dist 和 python scripts/smoke_standalone.py dist/QingzhouCarbonAccounting。全目录版构建通过，成品验收 0 失败。Excel → 项目 → IF97 → 正式 Record → Word 的精确总量为 0.36463733747012286000 tCO₂；51 个年度行业总量逐项精确相等，19 个缺依据场景被阻断，6 项参数资产逐字节相符。国家库购电绑定和仅供查阅煤条目通过。两次全新用户目录启动分别用时 2.5 秒和 2.3 秒。
- 核对成品清单 source_commit 与实现提交一致。读取 EXE 内嵌 PYZ 并将本轮 9 个成品模块与源码编译结果逐一比对，9 个一致，归档中没有候选规则验证器。
- Windows / Python 3.12.14 全套 python -X utf8 -m unittest discover -s tests -t . -v 共 1,578 项，首次 1,577 通过、1 项超时、0 跳过。超时发生在 100% 缩放子进程的 60 秒限时。保持原限时与全部断言，单独执行 python -m unittest -v tests.test_uir04_finalization.UIR04FinalizationTests.test_common_windows_scale_factors_keep_controls_visible，1 项通过。100%、125%、150% 三个比例分别耗时 44.431、41.223、34.476 秒。以上均为本地证据。本轮未提交远端 PR，未运行 GitHub Actions，等待独立验收。
