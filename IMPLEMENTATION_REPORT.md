# 桌面核算与复核界面

## 平台 / Contract 预检查

业务基线为 `2e525fa3ffd14984655227c6353a9956cf23ca43`，中央锁定 `ee5feb0cc34dbd99790500fadd0c4c932e202a20`。本任务不涉及中央公共 Contract。沿用 Architecture V2.1 分层和 Numeric v1 的显示与正式计算分离要求。已核对标准问题台账，本次没有新增或改变标准解释，没有相关冲突。

## 界面与证据

- 首页五个主要入口在 Qt 应用样式加载后被压缩，修复后图标和标题均在可点击区域内。
- 共用年度表单将企业边界、活动数据与项目结果分组；因子依据紧邻活动明细；须处理的校验、提醒与一般反馈有文字和颜色区分。冻结记录的数值右对齐。
- 记录详情直接读取该记录的既有审计日志，列出本地事件时间、操作人及导出文件名。这里展示软件记录的操作，不表示第三方已完成复核。
- Word 导出窗口显示冻结记录的核算期间，区分补充资料与核算数据。小屏滚动填写时，继续导出与取消保留在窗口底部。

## 本地验收

Windows / Qt 离屏模式下检查七个导航入口、冲压企业年度表单、示例企业的操作历史与 Word 导出窗口。以已有记录生成和报告导出事件检查时间顺序。样例数据与业务文件隔离。

```powershell
$env:QT_QPA_PLATFORM='offscreen'
python -m unittest tests.test_business_pages_visual tests.test_report_export_review tests.test_enterprise_narrow_ui tests.test_g03_shell tests.test_uir04_finalization tests.test_frozen_business_tables tests.test_regional_enterprise_delivery tests.test_uat02_usability -q
```

共 122 项通过、0 项失败，含 1366 × 768 客户区的 100%、125%、150% 缩放。调整导出窗口滚动与操作日志间距后，运行 `python -m unittest tests.test_report_export_review tests.test_business_pages_visual.BusinessPageVisualTests.test_record_history_shows_latest_export_and_creation -q`，11 项通过。调整活动表焦点顺序后再运行 `python -m unittest tests.test_enterprise_narrow_ui -q`，1 项通过。上述为本地证据。未进行真实企业用户可用性访谈、读屏器实机验收或逐行业标准符合性复审，本次只验收展示与操作。

---

# 全行业支持范围与统计人员试用

## 范围与平台预检查

业务基线为 b479368b7674a9313c61f0ec6e835ef4f906760a，中央锁定 ee5feb0cc34dbd99790500fadd0c4c932e202a20。按 Architecture V2.1 对报告模型与 Qt 展示分层，沿用 Numeric v1 和 Carbon Decimal40。显示值不回流核算，报告只消费冻结记录。本任务不涉及中央公共 Contract 的变更，无新增标准解释或 Contract 冲突。铝封存、钢铁电极等问题沿用原台账决定。

## 范围核对

从本地标准原文的 53 个 PDF 文件名提取标准号与版次，与 Canonical 目录做集合双向比较，双方各 53 项，差集均为空。1 项通则配套 52 个行业。产品路线改为全行业逐版次交付。各行业已开放工况、所需资料和解释边界见[支持清单](docs/USER_STANDARD_SUPPORT.md)。

## 软件变化

年度活动多于七种时可按关键词查找，只有已登记的类型能切换活动表。新生成的年度记录在报告快照中冻结所填字段的业务名称和单位。Word 以企业信息、活动表名称和原表行号列出有值的字段，包括实际零值、实填来源和项目说明，另列采用的参数、分项计算值及已有条款。历史记录继续使用自身冻结的信息。炭素材料沿用专用附录报告。

## 本地验证

Windows 本地离屏执行以下命令。使用合成企业数据，51 个年度版次分别经过桌面填报和 Excel、项目重开、正式记录追加及 Word 导出。另覆盖炭素工作簿和报告集成。

```powershell
python -m unittest tests.test_enterprise_narrow_ui tests.test_remaining_enterprise_desktop tests.test_regional_enterprise_delivery tests.test_energy_enterprise_word tests.test_remaining_industry_workflow tests.test_regional_catalog_integrity tests.test_exb01_rpt02_integration -q
```

70 项通过，0 项失败。未取得真实企业的凭证或签章报告。本轮未完成 52 个行业逐条报告格式及全部工况的 Stage D 验收。GitHub Actions 运行与合并证据以本工作包 PR 为准。
