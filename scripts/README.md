# 仓库工具入口

`scripts/` 是仓库构建与验证工具，不纳入产品安装包的 package discovery。支持以文件路径直接执行的脚本，必须在导入 `scripts.*` 或本仓 `packages.*` 前，按自身 `__file__` 将仓库根加入 `sys.path`，不能依赖调用目录、editable 安装或外部 `PYTHONPATH`。对应测试应在无 `PYTHONPATH`、非仓库工作目录下执行真实子进程，并同时检查合法输入成功、非法输入正常审计失败。

## 按用途查找

| 用途 | 入口 | 执行位置与证据 |
|---|---|---|
| 来源、因子与数据库 | `validate_canonical.py`、`generate_annual_factor_library.py`、`validate_national_factor_release.py`、`initialize_databases.py`、`build_catalog.py` | [Windows CI](../.github/workflows/windows-ci.yml) 校验来源与因子并初始化隔离库。`build_catalog.py --output <路径>` 是单库重建入口。 |
| Windows 成品 | `build_standalone.py`、`inspect_release.py`、`verify_release_archive.py`、`smoke_standalone.py` | CI 构建全行业、炭素和建筑石膏候选。`standalone_entry.py`、`standalone_*_probe.py` 与 `pyinstaller_hooks/` 供构建和烟测调用。发布步骤见[交付说明](../docs/DELIVERY.md)。 |
| 模板及规则生成 | `project_appendix_b_v*.py`、`repair_appendix_b_v5_xml.py`、`project_*_rules.py`、`verify_distribution_templates.py` | 按版本使用母版投影或修复入口。既有母版、生成输入及历史验证关系随版本保留。 |
| 候选规则评审 | `business_rules_candidate.py`、`business_rules_review_*.py`、`validate_business_rules_candidate.py`、`build_business_rules_review.mjs`、`build_external_supplement_sheet.mjs`、`test_business_rules_review.mjs` | 规则审阅、投影及评审资产回归，定位见[候选规则证据](../docs/architecture/business-rules)。 |
| Excel 与 Word 验收 | `build_industry_examples.py`、`industry_word_acceptance.py`、`rpt02_acceptance_samples.py`、`rpt02_wps_acceptance.ps1`、`verify_frozen_record_word.py` | 可生成行业样本与报告，复验冻结记录和 WPS 分页。`industry_word_acceptance.py <输出目录> --audit-table-index <JSON>` 核对既有 Word、指纹及分页结果。 |
| 桌面验收与截图 | `uir04_manual_gui_acceptance.py`、`uir04_scale_acceptance.py`、`p3_*_ui_acceptance.py`、`standard_input_ui_acceptance.py`、`capture_*`、`run_family_ui_review.py`、`generate_family_icon_variants.py` | UIR04 在 CI 检查独立场景和缩放。其余入口按[对应轮次](../docs/ui)复验截图、交互与预着色图标。 |
| 性能证据复验 | `measure_n_baseline.py`、`profile_n_*.py`、`probe_n_*.py`、`snapshot_n_first_open.py`、`summarize_n_*.py`、`repeat_n_from_seed.py` | 按[测量协议](../docs/performance)运行，部分脚本使用 `tests/benchmark_navigation.py` 提供的测量夹具。 |

合并引用作业覆盖全量回归和开发期检查，精确提交作业覆盖候选构建、成品审计与烟测。独立行业候选在合并引用作业成功后构建。同一个 PR 的新事件可取消旧运行，主线推送、手动运行和其他 PR 独立执行。作业耗时及既有覆盖关系见 [CI 耗时审计](../docs/governance/CI_HISTORY_AUDIT_2026_12_02.md)和[测试成本复核](../docs/ui/family-ui-final/TEST_COST_REVIEW.md)。

## 历史成品复验

B-HEAT 和 B-EXTERNAL 的脚本依赖当时的 Windows 候选包、配套历史记录和回执。对应结果保存在 [CI 证据目录](../docs/ci)。需要复查旧候选包时，请使用固定版本的 [B-HEAT 成品复验脚本](https://github.com/adgo07/GHGTOOL/blob/74424fc7c29b4be2e2fb175d99c0a3f4e455a605/docs/ci/B_HEAT_PACKAGE_VERIFIER.py) 和 [B-EXTERNAL 成品复验脚本](https://github.com/adgo07/GHGTOOL/blob/74424fc7c29b4be2e2fb175d99c0a3f4e455a605/docs/ci/B_EXTERNAL_PACKAGE_VERIFIER.py)。当前成品使用 [smoke_standalone.py](smoke_standalone.py) 复核。

P3-AB 的离屏探针与标准输入整合的 Windows 原生 Qt 探针采用不同平台和场景。复核 PR59 或业务页面 V2 的历史结果时，请依照对应清单的 `code_head` 取得整棵源码树，校验脚本 SHA-256 后运行。[PR59 验收清单](../docs/ui/pr59-review/FULL_FINAL_SUMMARY.json) · [业务页面 V2 验收清单](../docs/ui/business-pages-v2/local-full-summary.json)
