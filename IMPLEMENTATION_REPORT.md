# 审查清理与回归验收

## 平台 / Contract 预检查

业务基线为 `70dd5c60d7e8ddc1b0f9a1424f277090fc69027d`，中央锁定为 `ee5feb0cc34dbd99790500fadd0c4c932e202a20`。沿用 Architecture V2.1、Numeric v1 与项目 Decimal Profile：Calculator 使用声明的精度与修约策略，显示格式独立于正式结果，成功核算追加冻结 Record。本次不改变公共 Contract、行业范围、历史记录格式或标准解释。已核对标准问题台账，相关既有问题包括购电 010、热力 015/017 与烟气 020；未发现需要中央处理的冲突。

## 实施结果

- 表 5 和热力 C.3 各以完整的历史绑定取得有效资格，再分别注入三种和四种故障；现行正式入口另行验证退役参数被拒绝及零 Record。历史记录测试在临时目录中使用同一 Catalog，改库后重建窗口与记录仓库。
- 外部 CO₂ Excel 用例从重开后的项目计算。B.6 直接读取 Word 表格中的两段流量和缺口备注，B.9 用 Pa/K 区分新旧显示路径。P3-C 范围核验接受独立的祖先提交，并核对保护路径与目标提交一致。
- 保留 PR48 算例的原路径与映射，七项可显式运行。修复物料测试类被热力模块重复发现、同名 Excel 方法被覆盖等问题。删除已被其他入口覆盖的局部断言。
- 生产改动集中于不可达规则分支、只写局部量、SQL 写入前未消费的字典字段、报告脚注及 CLI 的重复构造。保留 Resolver 调用、正式 SQL 列、Excel 旧版识别和发布包检查。

## 本地验证

Windows，Python 3.12.14；Qt 使用 `QT_QPA_PLATFORM=offscreen`。

| 命令 | 结果 |
|---|---|
| `python -m unittest tests.test_b_electricity_table5_policy tests.test_b_heat_runtime` | 17 项通过；加强断言后购电 3 项单独复验通过 |
| `python -m unittest tests.test_g07_records` | 14 项通过 |
| `python -m unittest tests.test_b_external_excel tests.test_b_heat_report_units tests.test_b_fume_chain` | 25 项通过 |
| `python -m unittest tests.test_pr48_mapping_arithmetic` | 显式运行 7 项通过；使用 discover 单独匹配该文件时收集 0 项 |
| `git diff --check` | 通过 |

本地交叉回归分两组执行，计数包含重叠用例。生产及工具改动相关的规则、目录、记录、Excel、报告与 GUI 共 19 个模块，261 项通过。测试清理相关的 9 个模块（EXB 导入、热力、物料草稿、G00、G01、Numeric Pilot、Numeric Adoption、物料核算和区域年度交付），138 项通过。当前 P3-C 离屏验收在独立输出目录运行，1366×768、100% 下通过 21 项。范围核验另以归档 PR #42 提交作正控，自比、工作树保护文件改动和已提交越界三个反例均遭拒绝。

受限进程无法初始化 PySide6 DLL，涉及 GUI 的专项已改在本地正常 Windows 进程复验。GitHub Actions 全量、打包、ZIP 往返和 smoke 的结果以本 PR 对应提交的检查记录为准。
