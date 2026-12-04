# 会话修改复核与适配

以 6587d626（PR #82）为业务基线，核对 22 个本机项目会话、原有 79 个工作树登记（31 个已无工作目录）、本地及远端分支、1 项 stash 和 GitHub PR 历史。未清理原工作树或 stash。中央锁定 ee5feb0cc34dbd99790500fadd0c4c932e202a20。本次两个局部适配不涉及中央公共 Contract，无相关 Standard Issue，未改变标准解释。

| 原会话改动 | 与主线核对后的处理 |
| --- | --- |
| 维护审计 7a210ede、42daeaad | 记录宽表的无用宽度合计、燃料无效回退已移除。删除仍会在刷新中执行、返回值无人读取的燃料策略调用，保留逐字段来源判断。Statsig 调查和提示规则试验仅为旧基线研究。 |
| 行业报告 85e48854 | 恢复重复表头与首行的分页绑定。新增 Word 文件结构断言。原分支的行业附表、正式核算校验是独立工作包，原验收材料记录 340 个表号中检出 152 个。其余 188 个仍缺，原分支保留。 |
| 国家库审计 cc3ee1fb、产品规则 5c5e8571 | 主线已含逐版审计、后续国家库接入、缺项零记录断言。 |
| 旧 P3、Excel、Numeric 和 B 系列专题 | 核对替代的 PR 和现有实现。正式记录 UI 已经 PR #42 及后续改版，原 stash 保留。材料、脱硫、烟气、热力、外部 CO₂ 分别由 #49 至 #53 集成。 |
| 工作区文件 | 根目录工作簿与主线内容不同，含 B.2、B.6、B.7、B.8 单元格差异，保留用户原件。标准 PDF、试用输出、历史评审目录和临时数据库未加入提交。 |

本地 Windows、Python 3.12 的两组命令分别通过 18 项和 17 项，0 项失败。重复表头测试读取实际生成的 DOCX，验证单层和双层表头与下一行保持同页、普通数据行照常分页。本轮未重新执行 WPS 人工分页或本地全量，远端状态见本 PR。

```powershell
python -m unittest tests.test_uat02_usability tests.test_report_export_review -q
python -m unittest tests.test_rpt02_appendix_b -q
```

# 会话改动梳理 · Windows 成品诊断

业务基线 6587d626，中央锁定 ee5feb0cc34dbd99790500fadd0c4c932e202a20。本任务不涉及中央公共 Contract。无相关 Standard Issue，未改变软件解释。上一阶段试用报告见 [PR #82 对应版本](https://github.com/adgo07/GHGTOOL/blob/6587d626/IMPLEMENTATION_REPORT.md)。

恢复 PR #79 的无人值守探针异常退出和错误原因传递。普通桌面启动维持原异常处理。CI 历史记录仅描述原审计期间。

本地 Windows、Python 3.12 执行以下命令，2 项通过，0 项失败。该轮仅覆盖故障入口，未在本地重建 EXE。远端全量和成品检查以本次 PR 的 Actions 记录为准。

```powershell
python -m unittest tests.test_g08_delivery.G08DeliveryTests.test_windowed_diagnostic_exits_on_error_and_smoke_surfaces_the_cause tests.test_g08_delivery.G08DeliveryTests.test_diagnostic_does_not_catch_desktop_startup_failure
```
PR #83 首次 CI 运行 1614 项，历史 PR52 记录在两次重开时的 Word XML 指纹发生变化。将表头分页调整限定为当前紧凑排版后，本地执行 python -m unittest tests.test_b_external_review.ExternalReviewTests.test_actual_pr52_sqlite_project_close_reopen_keeps_result_and_frozen_word tests.test_rpt02_appendix_b -q，18 项通过，保留原冻结指纹。
