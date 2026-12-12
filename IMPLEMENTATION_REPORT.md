# 企业与地区统计人员工作流复核

## 平台 / Contract 预检查

业务基线 `adgo07/GHGTOOL@a3943692bc7eca26334f7cac68ac842010e4d9f9`，首轮代码候选 `307f08c9bb0e0d4c4de653488fc33a1fd825f1e5`。PR 的最终 head 和成品证据见对应 GitHub 检查。原工作区的未提交模板和本地资料未进入分支。[上轮审查](https://github.com/adgo07/GHGTOOL/blob/a3943692bc7eca26334f7cac68ac842010e4d9f9/IMPLEMENTATION_REPORT.md)保留在基线。

中央锁定 `Qingzhou-contracts@ee5feb0cc34dbd99790500fadd0c4c932e202a20`，采用 Architecture V2.1、Numeric Contract v1、Numeric Profiles v1。业务核心不依赖桌面、Office 或 SQLite 对象。正式数值保持十进制原值、声明的精度 40 与 ROUND_HALF_UP，调用方上下文和显示舍入不得影响正式比较。此精度为项目允许差异。其余修复归入本地缺陷与可用性改进，无中央冲突，无需变更 Contract。UI 采用当前指南 v0.2。

相关已登记事项有 GHG-POL-NCSC-001/002。仅改善输入失败反馈，沿用原解释、公式、参数和结果。未新增标准解释。既有未决事项如 GHG-STD-32151-6-001 继续按[台账](STANDARD_ISSUES_REGISTER.md)处理。

## 使用情境与检查结果

| 情境 | 措施和边界 |
|---|---|
| 同一企业连续两年报送 | 首页及年度项目列表区分年度。改写已有企业名称或年度时对照旧值，默认取消。重开当前项目时先处理未保存编辑，保存后重新取最新版本，避免再保存时发生冲突。 |
| 将企业编号错贴到年份栏 | Excel 与桌面调用相同四位年度规则，超长输入不会触发日期溢出。保留原始值和单元格以供核对。因子、购电和冷媒等错误不再显示底层十进制解析信息。 |
| 企业资料尚未收齐 | 年度模板为边界核对提供是、否选项和缺资料提示。错表列出缺少和多出的工作表，未知数据列提示坐标。分项与企业模板共用按实际单元格读取的逻辑，覆盖百万行位置、末列样式、原行号、零值和越界列。 |
| 多家报告拆页复核 | Word 页脚随本次导出主体、期间和页码变化，长名称只缩短页脚，清空名称不带回历史名称。签署说明、提醒与后文尽量同页。宽表复用行单元格，避免按列重复遍历。Word 校样复核后，将原表行改为明细序号，避免与 Excel 物理行号混淆。年度报告保留核算时填报的名称，主体变更或被清空时提醒核对。 |
| 标准、算法与记录 | 1 项通则、炭素专用链和 51 个年度版次分别检查。年度向量比较默认环境与精度 3、ROUND_DOWN、Emax 2、Inexact trap 下的输出，覆盖独立预期与缺来源阻断。项目、预览和正式记录继续分开。实际工况与限制见[逐项清单](docs/USER_STANDARD_SUPPORT.md)。 |

## 结构、冗余与移动端准备

按 AST 比较 apps 与 packages 共 234 个 Python 文件中首尾行差至少 8 的 1114 个普通函数体，完全相同组为 0。此检查不覆盖近似重复。实际合并了稀疏行遍历、数值纠错和录入预检。年度编辑页减少两个直连标准层的依赖，分层测试增加 Windows 专属模块限制。

Android 与 iOS 可在各自展示层按标准及版次对接 StandardRegistry、StandardRuntime.services、Canonical Input、ProjectWorkspaceService 和 RecordRepository 等现有边界。持久化、文件选择、Excel 与 Word 渲染由宿主适配。Qt form_state 仅供桌面，禁止直接作为交换协议。Workspace 与 qzpack 仍为草案。当前没有移动端安装包、公开移动 API 或跨端运行验证。

## 本地 Windows 验证

Python 3.12.14 本体加载项目虚拟环境依赖，Qt 离屏。初次虚拟环境启动器无法写临时目录，切换到同版本解释器后重跑。以下各组有重叠，均为零失败，不相加。

```powershell
# 22 项
python -m unittest tests.test_architecture_boundaries tests.test_regional_workbook tests.test_enterprise_input_boundaries tests.test_enterprise_narrow_ui tests.test_annual_disclosures -v
# 21 项
python -m unittest tests.test_remaining_enterprise_desktop tests.test_enterprise_narrow_ui tests.test_standard_library_pilot -v
# 66 项
python -m unittest tests.test_report_export_review tests.test_rpt02_appendix_b tests.test_exb01_rpt02_integration tests.test_energy_enterprise_word tests.test_uat03_report tests.test_b_heat_report_units tests.test_pr46_report_template_identity tests.test_rpt01_report_excel
# 182 项
python -m unittest tests.test_annual_national_factor_policy tests.test_standalone_industry_probe tests.test_power_enterprise tests.test_cold_store_refrigerants tests.test_remaining_cross_standard_golden tests.test_remaining_issue_boundaries tests.test_numeric_contract_v1_adoption tests.test_rs04_golden tests.test_g01_decimal_units tests.test_industry_formula tests.test_enterprise_input_boundaries tests.test_industry_remaining_a tests.test_industry_remaining_b tests.test_industry_remaining_c tests.test_existing_industry_formulas tests.test_regional_industry_formulas tests.test_ncsc_industrial_process tests.test_regional_catalog_integrity
```

Word 校样后的复验命令如下。首轮完整回归在 PR52 历史项目的两次重开子例发现正文 XML 哈希变化。恢复非紧凑版的页脚距离和提醒标题分页规则后，原夹具及哈希未改，历史项目复验通过。名称差异提醒紧跟企业信息表，年度校样 5 页，避免单独一页。目录校验得到 53 项标准、56 项来源、102 个参数、138 个因子。

```powershell
# 年度报告与逐版次工作流 87 项通过，0 失败
python -m unittest tests.test_report_export_review tests.test_regional_enterprise_delivery tests.test_annual_disclosures tests.test_energy_enterprise_word -v
# 旧版式兼容修复后 15 项通过，0 失败
python -m unittest tests.test_b_external_review.ExternalReviewTests.test_actual_pr52_sqlite_project_close_reopen_keeps_result_and_frozen_word tests.test_report_export_review -v
# 两种缩放均通过，0 失败
python scripts/uir04_scale_acceptance.py --scale 1.25
python scripts/uir04_scale_acceptance.py --scale 1.5
python scripts/validate_canonical.py
python scripts/validate_national_factor_release.py --previous-ref origin/main
```

完整回归使用 `python -m unittest discover -s tests -t . -v`。提交时本地完整测试正在执行。GitHub Actions 另行检查合并候选、全目录成品及两种独立配置。未对每份标准逐条重新解释，未做真实企业数据试用、物理多屏、WPS 和实体打印验证。已用 Microsoft Word 检查首轮年度 5 页及炭素 11 页测试样例的打印布局，退出后台实例时遇到 RPC 错误，两份校样均已完整生成。上述验证不提升任何标准的正式支持等级。

## PR #90 复验

GitHub Actions [运行 48914235819](https://github.com/adgo07/GHGTOOL/actions/runs/48914235819) 在历史报告修复后执行 1633 项，0 失败、1 错误。取消覆盖测试在完整套件中未获取到活动弹窗。改为在本次对话框进入模态前检查实例并返回取消，避免依赖全局焦点和计时器。产品代码不变。重新运行上列 21 项桌面测试，21 通过，0 失败。最终检查见 [PR #90](https://github.com/adgo07/GHGTOOL/pull/90/checks)。
