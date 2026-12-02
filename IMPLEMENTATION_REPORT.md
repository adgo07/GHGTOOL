# Windows CI 负载与偶发失败

业务基线 `2e525fa3ffd14984655227c6353a9956cf23ca43`。近期运行数据、平台预检查、修复范围、完整本地命令及实包对照见[CI 专项报告](docs/governance/CI_HISTORY_AUDIT_2026_12_02.md)。本地 G08 回归 26 项通过；修复后 3 次有效探针正常、6 次负例均以退出码 1 直接结束，两次干净启动成功。其余历史问题逐项按证据分类。新 PR 的 CI 结果由 GitHub Checks 单列。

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
