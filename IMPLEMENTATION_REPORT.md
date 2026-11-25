# 核算产品规则实施记录（2026-11-25）

## 平台 / Contract 预检查

业务基线为 GHGTOOL@1b37e391ec41720e743510e68347fa2d21d160f1，平台锁为 Qingzhou-contracts@ee5feb0cc34dbd99790500fadd0c4c932e202a20。本任务不涉及中央公共 Contract。仓内既有的计算分层、物性子 Profile 与正式记录冻结要求继续适用，无 Contract 冲突，无需中央变更。相关标准问题 007、009、010、011、014、016、017，沿用已批准解释。

## 变更

AGENTS.md §2.1 收录数据来源提醒、缺项处理、物性与折标复用、因子集中管理、精简填报与 Word 披露的要求。参数注册库架构引用同一规则。现有碳素蒸汽 IF97 方法、计算边界和已批准因子继续使用；国家库数据接入留待替代关系确定。正式入口回归增加了缺少必需数值时记录库为空的断言。

## 本地验证

Windows、Python 3.12.14，Qt 使用 offscreen。命令如下。

```powershell
python -m unittest tests.test_b_heat_if97 tests.test_b_electricity_channels tests.test_uat02_usability.UAT02UsabilityTests.test_blank_enterprise_factor_source_warns_but_missing_value_blocks tests.test_main_integration_ui.MainIntegrationUiTests.test_word_export_after_catalog_change_uses_frozen_record tests.test_g07_records.G07UiTests.test_historical_snapshot_stays_stable_after_catalog_parameter_change
git diff --check
```

首次受限环境中物性测试 22 项通过，4 个 Qt 测试模块加载 DLL 失败。本机重跑上述完整选择，30 项通过、0 失败、0 错误。覆盖 IF97 参考点与适用边界、电力因子渠道、来源说明留空、燃料必需参数缺失、目录变更后的历史快照与 Word 导出。差异格式检查通过。仅调整治理与测试断言，未运行全量套件、GitHub Actions 或安装包构建。
