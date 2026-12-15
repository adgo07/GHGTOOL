# 桌面核算与报告可用性复核

## 平台 / Contract 预检查

已核对 adgo07/GHGTOOL 默认分支 main，业务基线 `113ceb079ed19521fee8ca7a4c88644aff4b9814`，代码候选 `26b9d88cd4c72eb7a766c414870fcf319d9948df`。原工作区已有修改和资料均未带入。[上一轮实施报告](https://github.com/adgo07/GHGTOOL/blob/113ceb079ed19521fee8ca7a4c88644aff4b9814/IMPLEMENTATION_REPORT.md)保留在基线。

中央仓已核对来源。按 platform-lock.json 锁定 Qingzhou-contracts@ee5feb0cc34dbd99790500fadd0c4c932e202a20 的 Architecture V2.1，界面状态留在 Presentation，业务层不得依赖 Qt 或 Office。Numeric Contract v1 与 Profiles v1 沿用原有项目配置，未触及数值、比较、单位或存储语义。UI 按中央 GUIDE_INDEX 所列家族规格、指南 v0.2 和验收清单核对，参考旧版 v0.1。未更改公共 Contract 或锁定基线，无中央冲突。预览保护属于 LOCAL DEFECT，其余为本地展示和交互改进。无新增或需变更的 Standard Issue，编号不适用，未改变已有解释、支持范围或正式验收状态。

## 九组建议的独立判断

| 事项 | 核查与处理 |
| --- | --- |
| 1 版次与范围 | 成立。年度详情原先使用通用说明。现将[支持清单](docs/USER_STANDARD_SUPPORT.md)按版次投影到桌面，测试逐行校对 52 个版次。年度录入显示边界及工况、资料提示。记录列表与详情分开说明核算结果和当前版次状态，首页记录带状态。未推断新拦截条件。 |
| 2 附表完整性 | 成立。既有年度报告按表号比对附表。现将已有缺表说明前置到记录摘要和 Word 封面，保留正文。年度标为测试，炭素标为待验收，封面及默认文件名带编制稿。未补造缺表或宣布正式支持。 |
| 3 年度交互 | 部分成立。原有逐格定位、预览和记录跳转已存在。本轮补上下文、保存前置和范围提示。保留通用表格和经记录导出路径，未重做全部编辑器。 |
| 4 入口 | 首页多行业新建先选行业，新建复用已有未保存确认。侧栏“核算录入”返回编辑器。首次从首页导入且尚未选行业时先选择。原年度入口已自动聚焦导入，本轮增加模板身份提示。行业选择在会话内保留，未新增跨启动偏好或合并项目管理器。 |
| 5 项目状态 | 年度项目在滚动区外及窗口标题显示企业、年度、行业和保存状态，后台尚未保存的年度项目计数可见。打开后回到页首。当前输入与已保存输入一致才启用记录按钮，业务层原校验保留。炭素 Excel 预览未保存时关闭、切换文件和打开项目均确认，修改上下文使预览失效后仍保护。未增加自动保存。 |
| 6 Excel | 炭素检查后定位摘要。年度模板已有下拉校验、冻结表头和批注，现补输入底色、模板版本及提示。严格工作表身份校验继续有效，不插入示例行或说明页。 |
| 7 Word | 合并版本与期间，使用内置两级标题，末行与连续脚注设置同页约束，纯文字章节和尾部说明回到纵向。实际分页受打印环境影响。未把未启用解释为无活动，未删减来源提醒。 |
| 8 主体复用 | 同一记录已有回填。跨记录复用应先明确企业身份匹配和用户确认，直接按名称取上一条有串用联系人与地址的风险。本轮保留原行为。 |
| 9 细节 | 记录表末列利用剩余宽度，炭素总量标题改用业务语言。首页项目增加行业，设置显示配置版本和项目、记录、日志文件夹。未扩展最近项目数量或构建来源。 |

## 本地验证

Windows、项目 Python 3.12、Qt offscreen。以下是迭代中各批次的通过结果，共 276 次，按完整测试名去重为 224 项，失败 0，跳过 0。各批次在对应改动后执行，非一次最终全量运行。命令中的 python 指项目虚拟环境。

```powershell
$env:QT_QPA_PLATFORM = 'offscreen'
$env:PYTHONUTF8 = '1'
# 39 项通过
python -B -m unittest -v tests.test_enterprise_narrow_ui tests.test_remaining_enterprise_desktop tests.test_enterprise_workflow tests.test_energy_enterprise_word tests.test_enterprise_input_boundaries tests.test_standard_library_pilot
# 40 项通过
python -B -m unittest -v tests.test_rs03_excel_project_workflow tests.test_frozen_business_tables tests.test_rs03_excel_entrypoints tests.test_main_integration_ui tests.test_exb01_rpt02_integration tests.test_p3_e_excel_import
# 58 项通过
python -B -m unittest -v tests.test_g03_shell tests.test_industry_scope tests.test_business_pages_visual tests.test_export_location tests.test_ui_copy_presentation tests.test_export_directory_ui
# 49 项通过
python -B -m unittest -v tests.test_remaining_enterprise_desktop tests.test_standard_dispatch tests.test_accounting_projects_ui tests.test_navigation_background tests.test_enterprise_narrow_ui
# 40 项通过
python -B -m unittest -v tests.test_industry_scope tests.test_rpt02_appendix_b tests.test_energy_enterprise_word tests.test_frozen_business_tables tests.test_remaining_enterprise_desktop
# 28 项通过
python -B -m unittest -v tests.test_architecture_boundaries tests.test_report_export_review tests.test_pr46_report_template_identity tests.test_offline_standard_dispatch
# 22 项通过
python -B -m unittest -v tests.test_remaining_enterprise_desktop tests.test_enterprise_narrow_ui tests.test_standard_library_pilot
git diff --check origin/main
```

首次沙箱中 QtCore 加载失败，10 个测试模块未启动。改用获准的本地环境后，旧测试因新增的放弃预览确认等待输入，终止该轮并补充确认场景。年度首轮 39 项中 6 个失败断言涉及两档视口、保存前置、Excel 追加行和可访问说明。已修复内容高度刷新、改用列样式避免占用第 3 行、同步按钮说明与可见提示，更新禁用行为测试后复跑通过。

本轮未执行全量测试、GitHub Actions、安装包构建、原生高 DPI、Word/WPS 实机打印或逐版次正式验收。DOCX 检查覆盖生成文件的文字、样式和页面方向，不能证明每份报告的脚注都不会独占一页。后续建议优先按逐版次验收矩阵验证真实缺表、数据来源和分页。

## PR #91 独立复核与历史版式修正

首轮提交 1a6848aeb364a8d1b8d902a94e8324b3470c9307 由 GitHub PR 引用重新解包。独立验证 52 个默认文件名、51 份合成缺表封面、连续脚注及横表后纵向签署。系统临时目录不可写导致 24 个测试报错，改用可写的临时目录后，本地 python -B -m unittest -v tests.test_remaining_enterprise_desktop tests.test_enterprise_narrow_ui tests.test_rs03_excel_project_workflow tests.test_frozen_business_tables tests.test_industry_scope 共 27 项通过，0 失败。

[首轮 GitHub Windows CI](https://github.com/adgo07/GHGTOOL/actions/runs/49464799452) 的合并回归运行 1637 项，同一历史项目两次重开均在 Word 正文校验失败。旧炭素记录未声明 compact-v1，须保留原正文、标题、版本位置及分页。修正后这类报告仍通过记录页面与默认文件名提示待验收及编制稿，正文不追加新封面标记。未改动原始验收凭据、哈希、计算结果或正式记录。属于本地兼容缺陷，不改变标准解释或中央契约。

本地 python -B -m unittest -v tests.test_b_external_review tests.test_frozen_business_tables tests.test_industry_scope tests.test_report_export_review tests.test_rpt02_appendix_b 共 41 项通过，0 失败。最终提交与完整构建结论以 PR #91 对应提交的 GitHub 检查为准。
