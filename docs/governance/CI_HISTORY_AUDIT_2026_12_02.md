# Windows CI 负载与偶发失败审计

审计快照为 `2e525fa3ffd14984655227c6353a9956cf23ca43`。取数范围为 2026-11-18 00:00 至 2026-12-02 09:48 UTC，共 14.4083 天。按创建时间分页查询整个仓库的 Actions runs，逐次获取 jobs、steps 和非成功作业日志。这个窗口只有 Windows CI 一个工作流。[运行列表](https://github.com/adgo07/GHGTOOL/actions/workflows/windows-ci.yml) · [工作流快照](https://github.com/adgo07/GHGTOOL/blob/2e525fa/.github/workflows/windows-ci.yml)

## 03　按每日可节省的 runner 分钟排序

76 次运行包括 62 次 PR、14 次主线推送。36 次成功、38 次失败、2 次取消。254 个作业中，177 成功、39 失败、2 取消、36 跳过。按实际运行作业的 `completed_at − started_at` 计得 **2,763.58 Windows runner 分钟，日均 191.80 分钟**。并行作业分别累加；队列时间、计费倍数和费用均未计入。

| 顺序 | 调整与适用条件 | 历史窗口节省量 | 每日估计 | 成本与验收 |
|---|---|---:|---:|---|
| 1 | 为同一 PR 设置 concurrency group，提交新 head 时取消旧 run；主线推送、手动发布保留各自运行。 | 787.22 分钟，涉及 36 个旧 run 的 48 个作业 | **≤54.64 分钟** | 用同一来源仓与分支的下一次 PR run 创建时间作历史触发代理。计入其后剩余作业时间及尚未开始的作业。实际使用 PR 编号分组，取消延迟、需要保留的诊断和重跑会减少收益。[相邻提交示例](https://github.com/adgo07/GHGTOOL/actions/runs/46452606743) |
| 2 | 对主线合并后重复执行的全量 unittest 建条件复用。继续做主线来源检查、发布构建、离线烟测。 | 447.88 分钟，14 个主线全量测试步骤 | **≤31.09 分钟** | 14 次 push 均准确关联到已通过 PR 的第二父提交。另从 PR checkout 日志取实际测试 SHA，从 Git 对象读取树，与最终主线树逐一比对，14/14 相同。实施时还须校验工作流、依赖、runner 镜像与可信结果来源；无匹配时运行全量。查询和回执耗时未扣除。[PR 测试](https://github.com/adgo07/GHGTOOL/actions/runs/46841514088) · [对应主线](https://github.com/adgo07/GHGTOOL/actions/runs/46847738571) |
| 3 | 两个独立装配矩阵项依赖合并引用全量测试成功，再执行构建。 | 104.20 分钟，24 个失败候选的 48 个已执行独立作业 | **≤7.23 分钟** | 在历史失败或取消的 PR 集成作业中累计两种装配的耗时。成功候选需多等待一个矩阵阶段；独立装配诊断也会延后。[出现两类故障的同一次运行](https://github.com/adgo07/GHGTOOL/actions/runs/46382079122) |

第一项按每个作业计算 `max(0, completed_at − max(started_at, 新 run 创建时间))`。三项分别评估，第一与第三项有约 2.10 分钟的历史交集。当前没有 pip 缓存冷暖机对照；安装、升级步骤实测总共 146.05 分钟，只能作为优化池，不能将其全数计为缓存收益。本次只提交建议，运行规则由项目单独决定。

## 04　失败分类与复查

同一窗口的 76 次运行有 76 个唯一 head，每个 run 仅 1 次 attempt，缺少同 head 的 GitHub 红绿对照。已读取全部 41 份失败和取消作业日志，提取 unittest 终局的 `FAIL:/ERROR:` 而非负例主动输出的异常。共识别 32 个不同用例名称。附表包含每个非成功作业。

| 候选 | 实际证据 | 处置 |
|---|---|---|
| 石膏独立成品中文资源探针超时 | [失败作业](https://github.com/adgo07/GHGTOOL/actions/runs/46382079122/job/141723333984) 的 `--probe-chinese` 达到 30 秒；邻接提交的[同探针](https://github.com/adgo07/GHGTOOL/actions/runs/46383191183/job/141726964856)通过。相邻版本探针、工作流及 Qt 初始化代码无差异。 | 下文记录本地可重现的无头测试挂起、修复及有效边界。托管日志没有超时前的 Python 异常，原次根因仍待证实。 |
| 参数表换行行高 | 历史阈值断言实测 `83 < 88`。旧快照 `c7e6af9` 四档缩放复验共 12/12 失败，当前基线同条件 12/12 通过。[历史作业](https://github.com/adgo07/GHGTOOL/actions/runs/46450305032/job/141958669734) | 复核已合入的[布局修复](https://github.com/adgo07/GHGTOOL/commit/e2c7520)。`05b2b36` 的[失败作业](https://github.com/adgo07/GHGTOOL/actions/runs/46462219843/job/142001228965)其余用例失败，行高用例已绿。 |
| Windows 短路径与长路径 | [失败日志](https://github.com/adgo07/GHGTOOL/actions/runs/46154233922/job/141007219410) 比较 runneradmin 与 RUNNER~1 两种路径。 | [已用 samefile 比较身份](https://github.com/adgo07/GHGTOOL/commit/f960c06)，保留 51 份工作簿及业务内容检查。 |
| 首页项目选择 | [失败作业](https://github.com/adgo07/GHGTOOL/actions/runs/46823423785/job/143262489493) 的 Mock 未跟上项目服务恢复接口，选择器没有打开。 | [已更新测试夹具](https://github.com/adgo07/GHGTOOL/commit/08a1498)。 |
| Windows 控制台字符集 | 独立烟测连续四次报 cp1252 不能输出箭头；另两次因子验证也有字符编码错误。[烟测日志](https://github.com/adgo07/GHGTOOL/actions/runs/46164121225/job/141043616181) · [因子作业](https://github.com/adgo07/GHGTOOL/actions/runs/46548041009/job/142303863646) | 对应编码环境可复现，按工具输出编码处理。不同代码提交之间的红绿变化没有证明测试随机失败。 |

### 石膏成品诊断挂起复现与修复

本地现有 Windows 独立包在写入不可访问的临时目录时触发 Python PermissionError。其 PyInstaller 窗口标题为 `Unhandled exception in script`，30 秒子进程超时可复现。CI 在石膏包中文资源探针等待 30 秒时失败，日志没有当时的子进程回溯。相邻候选只改了目录、Excel、因子及相应测试，两者的诊断程序、GUI 资源初始化和打包依赖相同，仍无法回溯证明托管机器也遇到了本地 ACL 问题。

用固定的 Windows Python 3.12.14、PySide6 6.11.2、PyInstaller 6.22.3 及相同生产打包参数重建两个石膏包。对照使用主线基线文件树 `e5b7b9e9af07b1c2575b343d4ba7962f1bdc5bd2`；处理组应用本 PR 的诊断修改。两组在同一可写目录各启动 9 个独立进程。检测只记录此次自建 PID 的原生错误框；对照组出现错误框后终止实验进程。

| 中文自检输入 | 未修复包 | 修复包 |
|---|---|---|
| 可写、全新证明文件 | 3/3 成功，取消按钮、Qt 翻译均正确 | 3/3 成功 |
| 输出文件已存在 | 3/3 弹出模态错误框 | 3/3 退出码 1，无弹窗，保留旧文件及 FileExistsError 证据 |
| 输出父目录不存在 | 3/3 弹出模态错误框 | 3/3 退出码 1，无弹窗；该目录不可用于保存诊断文件 |

六次修复包负例在 0.65–0.69 秒内退出。资源自检的 30 秒超时和实际证明内容校验保留。只捕获诊断入口异常，打印到可用的标准错误流，在可写目录排他创建同名 `.error.txt`。烟测收到非零退出码即失败，优先呈现该诊断；正常桌面启动异常保留原语义。不可写的输出目录和无控制台标准错误流同时出现时，调用方仍能看到探针名和失败退出码。

本地执行 `python -m unittest tests.test_g08_delivery -q`，26 项通过、0 失败。以 `python -m scripts.build_standalone --standard-profile building-gypsum --output-root …` 分别构建两组成品。修复成品执行 `python -m scripts.smoke_standalone <石膏成品目录>`，验证了图像、中文、Excel → 项目 → 记录 → Word（5.3 tCO₂）、两次干净启动（1.9 和 2.0 秒）。GitHub 对本 PR 新 head 的证据另见其 Checks。

本任务不涉及中央公共 Contract。冻结基线为 `ee5feb0cc34dbd99790500fadd0c4c932e202a20`。无相关 Standard Issue，无新增解释。改动只影响工程验收诊断路径，保留核算规则和成品验收失败条件。

## 非成功作业索引

每行链接含原始 job 和运行 ID。重复断言保留用例名，方便识别跨提交复现。作业被取消时保留截至取消时已输出的断言。

| 运行和作业 | 结果 | 失败阶段 / unittest 用例 |
|---|---|---|
| [46099578459 · Merge-ref Full Tests](https://github.com/adgo07/GHGTOOL/actions/runs/46099578459/job/140838735198) | 失败 | `test_report_data_and_reusable_evidence_restore_from_project_form_state`、`test_project_database_startup_failure_is_explained_to_user`、`test_formal_record_is_independent_of_ambient_traps_and_exponents`、`test_marker_cleanup_failure_reports_saved_link_and_retained_marker`、`test_project_association_failures_explain_recovery_state_without_technical_details` |
| [46100010270 · Merge-ref Full Tests](https://github.com/adgo07/GHGTOOL/actions/runs/46100010270/job/140840075389) | 失败 | `test_marker_cleanup_failure_reports_saved_link_and_retained_marker`、`test_formal_record_is_independent_of_ambient_traps_and_exponents` |
| [46100180778 · Merge-ref Full Tests](https://github.com/adgo07/GHGTOOL/actions/runs/46100180778/job/140840605001) | 失败 | `test_formal_record_is_independent_of_ambient_traps_and_exponents` |
| [46153980347 · Merge-ref Full Tests](https://github.com/adgo07/GHGTOOL/actions/runs/46153980347/job/141006463036) | 失败 | Run UIR04 GUI acceptance scenarios |
| [46154233922 · Merge-ref Full Tests](https://github.com/adgo07/GHGTOOL/actions/runs/46154233922/job/141007219410) | 失败 | `test_001_and_002_databases_upgrade_without_losing_projects_or_links_schema`、`test_complete_set_is_published_together_and_preserves_existing_destination` |
| [46155845099 · Merge-ref Full Tests](https://github.com/adgo07/GHGTOOL/actions/runs/46155845099/job/141012206864) | 取消 | `test_complete_set_is_published_together_and_preserves_existing_destination` |
| [46157458279 · Merge-ref Full Tests](https://github.com/adgo07/GHGTOOL/actions/runs/46157458279/job/141017165923) | 取消 | Run full merge-ref test suite |
| [46161230610 · PR-head Standalone Audit](https://github.com/adgo07/GHGTOOL/actions/runs/46161230610/job/141040359409) | 失败 | Smoke-test standalone startup |
| [46161764368 · PR-head Standalone Audit](https://github.com/adgo07/GHGTOOL/actions/runs/46161764368/job/141041335053) | 失败 | Smoke-test standalone startup |
| [46162075563 · PR-head Standalone Audit](https://github.com/adgo07/GHGTOOL/actions/runs/46162075563/job/141039883416) | 失败 | Smoke-test standalone startup |
| [46164121225 · PR-head Standalone Audit](https://github.com/adgo07/GHGTOOL/actions/runs/46164121225/job/141043616181) | 失败 | Smoke-test standalone startup |
| [46202542130 · Merge-ref Full Tests](https://github.com/adgo07/GHGTOOL/actions/runs/46202542130/job/141157783754) | 失败 | `test_environment_variable_cannot_bypass_main` |
| [46202649355 · Merge-ref Full Tests](https://github.com/adgo07/GHGTOOL/actions/runs/46202649355/job/141158124582) | 失败 | `test_environment_variable_cannot_bypass_main` |
| [46251287941 · Merge-ref Full Tests](https://github.com/adgo07/GHGTOOL/actions/runs/46251287941/job/141309866509) | 失败 | `test_chemical_units_and_green_power_visible_but_not_counted_twice` |
| [46251364187 · Merge-ref Full Tests](https://github.com/adgo07/GHGTOOL/actions/runs/46251364187/job/141310103305) | 失败 | `test_chemical_units_and_green_power_visible_but_not_counted_twice` |
| [46251568298 · Merge-ref Full Tests](https://github.com/adgo07/GHGTOOL/actions/runs/46251568298/job/141310732411) | 失败 | `test_chemical_units_and_green_power_visible_but_not_counted_twice` |
| [46340506912 · Merge-ref Full Tests](https://github.com/adgo07/GHGTOOL/actions/runs/46340506912/job/141590789472) | 失败 | `test_import_tab_order_follows_visible_business_grid`、`test_catalogue_rules_replay_independent_examples`、`test_each_mapped_heat_terminal_uses_actual_standard_direction` |
| [46340641076 · Merge-ref Full Tests](https://github.com/adgo07/GHGTOOL/actions/runs/46340641076/job/141591216845) | 失败 | `test_import_tab_order_follows_visible_business_grid`、`test_catalogue_rules_replay_independent_examples`、`test_each_mapped_heat_terminal_uses_actual_standard_direction` |
| [46376079942 · Merge-ref Full Tests](https://github.com/adgo07/GHGTOOL/actions/runs/46376079942/job/141703795926) | 失败 | Run UIR04 GUI acceptance scenarios |
| [46378864713 · Merge-ref Full Tests](https://github.com/adgo07/GHGTOOL/actions/runs/46378864713/job/141712849674) | 失败 | `test_gui_excel_dry_parity_drafts_identity_sqlite_and_upgrade_cancel`、`test_gui_and_workbook_save_same_es_et_and_preview_writes_no_record`、`test_record_view_and_word_share_values_units_sources_and_missing_states`、`test_process_cards_show_standard_default_parameter_summary` |
| [46382079122 · Merge-ref Full Tests](https://github.com/adgo07/GHGTOOL/actions/runs/46382079122/job/141723333598) | 失败 | `test_full_source_names_wrap_and_short_search_gives_detail_space`、`test_neutral_offline_components_load_without_desktop_or_industry_packages`、`test_gui_excel_formal_paths_keep_five_table_values_and_each_direction`、`test_word_projection_uses_frozen_electricity_when_live_catalog_and_calculator_are_unavailable`、`test_gui_excel_dry_parity_drafts_identity_sqlite_and_upgrade_cancel`、`test_gui_and_workbook_save_same_es_et_and_preview_writes_no_record`、`test_record_view_and_word_share_values_units_sources_and_missing_states`、`test_production_hosts_complete_the_offline_chain_in_new_processes` |
| [46382079122 · building-gypsum](https://github.com/adgo07/GHGTOOL/actions/runs/46382079122/job/141723333984) | 失败 | Smoke-test the packaged accounting chain |
| [46383191183 · Merge-ref Full Tests](https://github.com/adgo07/GHGTOOL/actions/runs/46383191183/job/141726964420) | 失败 | `test_full_source_names_wrap_and_short_search_gives_detail_space`、`test_gui_excel_formal_paths_keep_five_table_values_and_each_direction`、`test_word_projection_uses_frozen_electricity_when_live_catalog_and_calculator_are_unavailable`、`test_gui_excel_dry_parity_drafts_identity_sqlite_and_upgrade_cancel`、`test_gui_and_workbook_save_same_es_et_and_preview_writes_no_record`、`test_record_view_and_word_share_values_units_sources_and_missing_states` |
| [46383942129 · Merge-ref Full Tests](https://github.com/adgo07/GHGTOOL/actions/runs/46383942129/job/141729483522) | 失败 | `test_full_source_names_wrap_and_short_search_gives_detail_space`、`test_gui_excel_formal_paths_keep_five_table_values_and_each_direction`、`test_word_projection_uses_frozen_electricity_when_live_catalog_and_calculator_are_unavailable`、`test_record_view_and_word_share_values_units_sources_and_missing_states` |
| [46439307995 · Merge-ref Full Tests](https://github.com/adgo07/GHGTOOL/actions/runs/46439307995/job/141919717747) | 失败 | `test_nonfossil_and_other_cannot_borrow_table5_and_no_selection_does_not_use_it`、`test_old_national_factor_remains_in_registry_without_being_adopted` |
| [46441989385 · Merge-ref Full Tests](https://github.com/adgo07/GHGTOOL/actions/runs/46441989385/job/141929201648) | 失败 | `test_production_hosts_complete_the_offline_chain_in_new_processes` |
| [46443629235 · Merge-ref Full Tests](https://github.com/adgo07/GHGTOOL/actions/runs/46443629235/job/141935020463) | 失败 | `test_production_hosts_complete_the_offline_chain_in_new_processes` |
| [46449105033 · Merge-ref Full Tests](https://github.com/adgo07/GHGTOOL/actions/runs/46449105033/job/141954420856) | 失败 | `test_complete_set_is_published_together_and_preserves_existing_destination`、`test_each_dynamic_implementation_and_packaged_parameter_is_exercised`、`test_parameter_rows_and_trace_label_remain_readable_after_resize` |
| [46450305032 · Merge-ref Full Tests](https://github.com/adgo07/GHGTOOL/actions/runs/46450305032/job/141958669734) | 失败 | `test_parameter_rows_and_trace_label_remain_readable_after_resize` |
| [46452606743 · Merge-ref Full Tests](https://github.com/adgo07/GHGTOOL/actions/runs/46452606743/job/141966871263) | 失败 | `test_parameter_rows_and_trace_label_remain_readable_after_resize` |
| [46454283754 · Merge-ref Full Tests](https://github.com/adgo07/GHGTOOL/actions/runs/46454283754/job/141972867606) | 失败 | `test_parameter_rows_and_trace_label_remain_readable_after_resize` |
| [46454816581 · Merge-ref Full Tests](https://github.com/adgo07/GHGTOOL/actions/runs/46454816581/job/141974786856) | 失败 | `test_parameter_rows_and_trace_label_remain_readable_after_resize` |
| [46456973494 · Merge-ref Full Tests](https://github.com/adgo07/GHGTOOL/actions/runs/46456973494/job/141982509153) | 失败 | `test_period_warning_preserves_exact_total_and_common_standard_is_companion`、`test_annual_grid_through_workbook_and_sqlite`、`test_complete_set_is_published_together_and_preserves_existing_destination`、`test_parameter_rows_and_trace_label_remain_readable_after_resize`、`test_numeric_trace_identifies_the_formal_profile_in_results_and_sqlite`、`test_annual_gbt_32151_2_2015` |
| [46459195886 · Merge-ref Full Tests](https://github.com/adgo07/GHGTOOL/actions/runs/46459195886/job/141990435314) | 失败 | `test_period_warning_preserves_exact_total_and_common_standard_is_companion`、`test_annual_grid_through_workbook_and_sqlite`、`test_complete_set_is_published_together_and_preserves_existing_destination`、`test_parameter_rows_and_trace_label_remain_readable_after_resize`、`test_numeric_trace_identifies_the_formal_profile_in_results_and_sqlite`、`test_annual_gbt_32151_2_2015` |
| [46462219843 · Merge-ref Full Tests](https://github.com/adgo07/GHGTOOL/actions/runs/46462219843/job/142001228965) | 失败 | `test_period_warning_preserves_exact_total_and_common_standard_is_companion`、`test_annual_grid_through_workbook_and_sqlite`、`test_complete_set_is_published_together_and_preserves_existing_destination`、`test_numeric_trace_identifies_the_formal_profile_in_results_and_sqlite`、`test_annual_gbt_32151_2_2015` |
| [46548041009 · Merge-ref Full Tests](https://github.com/adgo07/GHGTOOL/actions/runs/46548041009/job/142303863646) | 失败 | Verify national factor package against approved baseline |
| [46548287313 · Merge-ref Full Tests](https://github.com/adgo07/GHGTOOL/actions/runs/46548287313/job/142304710326) | 失败 | Verify national factor package against approved baseline |
| [46548661511 · Merge-ref Full Tests](https://github.com/adgo07/GHGTOOL/actions/runs/46548661511/job/142305982796) | 失败 | `test_historical_refresh_preserves_database_bundle_and_legacy_identity` |
| [46694046197 · Merge-ref Full Tests](https://github.com/adgo07/GHGTOOL/actions/runs/46694046197/job/142808988703) | 失败 | `test_standard_software_note_and_official_action_are_separate`、`test_gui_and_workbook_save_same_es_et_and_preview_writes_no_record` |
| [46696715747 · Merge-ref Full Tests](https://github.com/adgo07/GHGTOOL/actions/runs/46696715747/job/142818634285) | 失败 | `test_standard_software_note_and_official_action_are_separate`、`test_gui_and_workbook_save_same_es_et_and_preview_writes_no_record` |
| [46823423785 · Merge-ref Full Tests](https://github.com/adgo07/GHGTOOL/actions/runs/46823423785/job/143262489493) | 失败 | `test_home_all_projects_selects_any_saved_edition_and_cancel_preserves_draft` |
