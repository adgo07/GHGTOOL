# 全仓历史残留清理

## 基线与平台 / Contract 预检查

[PR #74](https://github.com/adgo07/GHGTOOL/pull/74) 的合并引用全量回归、完整 Windows 成品审计以及炭素与建筑石膏独立版检查均在 [Windows CI 391](https://github.com/adgo07/GHGTOOL/actions/runs/46667166026) 成功。本次清理从合并提交 74424fc7c29b4be2e2fb175d99c0a3f4e455a605 开始，代码提交为 375454b8204528fdba61c090fb9fd8037b40affb。

中央锁定版本为 ee5feb0cc34dbd99790500fadd0c4c932e202a20。Architecture V2.1 要求分开可变项目、Qt 表单状态与冻结记录，报告读取冻结证据。当前 UI 指南 v0.2 要求输入、恢复以及判定所需信息在相应操作处可见。本任务不涉及中央公共 Contract。无 Contract 冲突，无需中央变更。无相关新增或变更的 Standard Issue，未改变标准解释。

## 清查范围和删除依据

逐区检查应用和库、运行资源、脚本、CI、测试、规范、迁移和证据文档。对候选代码核对直接调用、字符串访问、Qt 信号、控件查找、动态装配和打包引用。通过 Git blob 对照相同内容文件，并检查目录约束和验收清单。

- Excel 导入器每次构造时读取母版并建立一份数值索引，唯一使用该索引的方法没有调用者。移除了这条解析路径和另一处已退出流程的碳酸盐查找。历史版本蒸汽输入仍读取对应年代的母版并核对实际输入。
- 炭素页面已通过统一能源行展示取值详情，旧购电行仍服务草稿兼容。清理旧行的占位详情、未连接按钮、旧取值辅助及只写状态。清理记录页的孤立格式化链、未使用的 Excel 预览区构造器、标准页重复缓存与无引用样式常量。
- 删除一次性脚本 capture_accounting_ca.py 和 pr46_source_policy_ui_acceptance.py。前者对应已完成的 C+A 版面截图，后者仍断言已退役的提示文案。来源目录、导航、来源资格与多组分回归由现行测试覆盖。七个已含跟踪文件的目录移除占位；保留布局测试要求的空目录。
- 旧 Excel 母版、迁移与历史报告证据有实际读取或复验入口。重复图片分别属于独立验收清单，Git 已共享相同内容对象。用户参考文件、其他工作树和用户数据库均不在本次 Git 删除范围。

实现提交共删除 9 个文件。生产代码净减 376 行，两个一次性脚本减少 271 行，另移除 7 行占位。交付说明中两行过期的能力描述已更新。

## 本地验证

Windows x64、Python 3.12.14、QT_QPA_PLATFORM=offscreen。以下三组 unittest 共 295 项通过、0 失败。

| 命令 | 通过 |
| --- | ---: |
| python -m unittest tests.test_b_fgd_legacy_templates tests.test_b_heat_chain tests.test_exb01_rpt02_integration tests.test_pr46_parameter_source_policy tests.test_ncsc_factor_lifecycle | 40 |
| python -m unittest tests.test_accounting_projects_ui tests.test_accounting_source_directory tests.test_g06_page tests.test_uat03_page tests.test_g06_fgd_ui tests.test_pr59_compatibility_navigation | 114 |
| python -m unittest tests.test_g00_layout tests.test_g03_shell tests.test_g04_catalog tests.test_g07_records tests.test_g08_delivery tests.test_rs02_record_evidence tests.test_p3_c_records_ui tests.test_exb01_gui_parity tests.test_exb01_ingress tests.test_family_ui | 141 |

执行 python scripts/build_standalone.py --output-root dist 及 python scripts/smoke_standalone.py dist/QingzhouCarbonAccounting，构建、清单核对及成品探针通过。两次独立启动分别为 1.7 秒和 1.9 秒。Excel → 项目 → IF97 → 正式记录 → Word 总量为 0.36463733747012286000 tCO₂；51 个年度行业总量准确，19 个缺依据场景按预期阻断，6 个参数资产逐字节相符。

本次删除以受影响模块回归和全目录成品作本地验证；本轮未重复执行全量 unittest 或独立配置构建。PR #74 的 Actions 结果仅覆盖上一轮合并。本轮清理在独立任务分支等待验收。
