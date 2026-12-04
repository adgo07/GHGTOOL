# 行业会话整合验收

依据本次确认的 main 全目录范围，复核本地 85e48854 与 PR #82 的重叠。上阶段会话清点和诊断见 [PR #83](https://github.com/adgo07/GHGTOOL/pull/83)。

## 平台与标准预检查

业务基线 6587d626，整合含 #79、#83。中央锁定 ee5feb0cc34dbd99790500fadd0c4c932e202a20。按锁定 Architecture V2.1 和 Numeric v1，正式计算采用声明的 Decimal Profile、不得受调用环境影响；Word 消费冻结快照。读取中央 ACTIVE 标准开发和桌面指南。无中央冲突，无需修改 Contract。行业状态沿用 main 的逐版次验收口径。

以本地原件 SHA-256 与 Canonical JSON 逐份比对。发电标准正文 5.2.2.3.2、5.2.2.3.3 及 PDF 第 16 页表 B.1，对应 8 个列明油气品种、单位热值含碳量及氧化率。冷库 PDF 第 26 页附录 D 对应 23 种单一冷媒、3 种列明混合物和组分质量加权方法。发电未列品种的两项凭证及其他混合物的配比留痕属于已确认的软件决定。涉及问题 1-001、1-002、50-001；报告涉及 4-003、39-002。新记录实施这些已登记解释。6-001 民航问题仅登记，原会话无已确认的正式校验实现。

首次 GitHub 全量运行 1622 项，2 项失败。发电零用量样例缺少新必填的燃料品种，冷库断言沿用旧算法版本。补上燃煤品种、同步版次断言后，本地按失败用例全名运行 unittest，2 项通过，保留原有零值、来源和热量方向断言。52 份合成报告另已通过 WPS 分页及文件指纹复核。

## 计算与报告

发电、冷库通过共享正式入口实施新记录校验，使用带版本的本地参数资源。两个资源纳入完整程序的字节指纹检查。保留已有发电、电网、水泥投影、来源说明、历史记录提示与编制稿身份，接入其他适用的行业附表。锻造和冲压登记资料以及水泥补录字段均可随单次导出保存。水泥使用专用 B.1；没有购售明细的样例继续提示补表，未以空表增加覆盖数。

## 本地验收

Windows、项目 Python 3.12。以下前两条分别通过 29、4 项，零失败。第三条逐份从工作簿产生 52 条正式记录，按独立算例核对总量，从 SQLite 取回并导出 Word，逐份核对导出指纹。比较实际 DOCX 表名与本机原件索引，340 个应核表号出现 150 个，15 份表号齐全；无重复表号。其余 190 个尚待编制与逐栏验收。本 PR 验收已有会话改动，未将任何行业标为整标准验收通过。GitHub Actions 以本 PR 运行记录为准。

```powershell
python -m unittest tests.test_power_enterprise tests.test_cold_store_refrigerants tests.test_report_export_review tests.test_independent_hosts -q
python -m unittest tests.test_standalone_industry_probe -q
python scripts/industry_word_acceptance.py build/session-industry-final
```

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
