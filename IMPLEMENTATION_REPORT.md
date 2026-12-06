# 逐企业碳排放核算与结果清单｜Windows 桌面试用

本轮交付方案 A，供独立验收。四轮盲评最高 7/10，交付第三轮。尚未达到两名评论员均给出 9/10 的完成条件。

## 实测范围

固定使用 52 家脱敏企业，覆盖主线的 52 个行业版次。建筑石膏企业按相同输入核算两次，检查两条正式记录的识别与回读。企业数按已填写名称去重，不能区分同名法人。清单保留各条记录原有的 tCO₂ 或 tCO₂e 单位。[逐条结果（CSV）](docs/ui/enterprise-results-review/sample-results.csv)

四轮均在 Windows Qt 原生窗口以 1360 × 850 逻辑像素、设备像素比 1.0 截取主窗口。每轮重新生成模板和隔离数据库。51 个年度版次经桌面的导入按钮载入已填模板、保存项目、计算记录。自动操作代选本地文件；未启动 WPS。炭素材料经附录 B 导入器和正式核算用例生成记录，另以桌面工作流测试覆盖其项目保存、正式核算及历史回读。截图使用 Python 3.13、PySide6 6.11.1，交付版另用项目要求的 Python 3.12.14、PySide6 6.11.2 重跑全部样例。

## 四轮观察与处理

| 轮次 | 评分 | 同次连续截图，依次为核算后、清单、搜索、详情 | 核实与取舍 |
|---|---:|---|---|
| 1 | 6.5 | [核算](docs/ui/enterprise-results-review/r1/1.png) · [清单](docs/ui/enterprise-results-review/r1/2.png) · [搜索](docs/ui/enterprise-results-review/r1/3.png) · [详情](docs/ui/enterprise-results-review/r1/4.png) | 导入后停在空活动表；同企业两行无法区分；清单与详情、分项的显示精度不一致。调整活动落点、结果身份与单位显示，预览和正式记录继续走原入口。 |
| 2 | 7 | [核算](docs/ui/enterprise-results-review/r2/1.png) · [清单](docs/ui/enterprise-results-review/r2/2.png) · [搜索](docs/ui/enterprise-results-review/r2/3.png) · [详情](docs/ui/enterprise-results-review/r2/4.png) | 详情缺同期序次，完成后下一家入口不明显。将同期序次带入详情并列出标准版次，完成后突出查看本条，增加同行业下一家，把因子取值依据移到对应数值旁。保留行业原有测试标记，它反映产品当前标识。 |
| 3 | **7** | [核算](docs/ui/enterprise-results-review/r3/1.png) · [清单](docs/ui/enterprise-results-review/r3/2.png) · [搜索](docs/ui/enterprise-results-review/r3/3.png) · [详情](docs/ui/enterprise-results-review/r3/4.png) | 同行下一家与历史身份已可用。跨行业续做仍须回到顶部，来源提醒尚未定位到具体字段。为第四轮试验底部切换行业、具名提醒与最新标识。 |
| 4 | 6.5 | [核算](docs/ui/enterprise-results-review/r4/1.png) · [清单](docs/ui/enterprise-results-review/r4/2.png) · [搜索](docs/ui/enterprise-results-review/r4/3.png) · [详情](docs/ui/enterprise-results-review/r4/4.png) | 改进的提醒能报出活动，但仍需横滚找来源说明；六个动作争夺注意力；最新标识在期间列挤成三行。保留第三轮。默认折叠历次记录会影响查找旧记录，本次未采用。 |

四份有效评分来自四名全新上下文的 GPT-6.2-sol 评论员，中等推理强度。第三轮一次提示词复制遗漏已中止，由新的评论员使用完整原文评分。无一轮触发独立复评。

## 结果与边界

四轮逐条比较企业、标准、排放总量、单位和完成状态，53/53 一致。交付版与基线逐条比对分项排放、参数采用值、单位和选择方式。重开桌面后按企业搜索、打开原记录、查看只读输入并返回，53/53 保留原搜索和选中记录。炭素导入每次生成的技术标识不同，比对时消除该标识中的单元指纹。以上为合成样例的软件回归，未对各标准全部工况作合规验收。

交付版保留第三轮界面，随后恢复既有预览提示中的“预览 · 年度排放量”以兼容窄窗口回归；四个截图节点均在正式核算之后。行业切换、字段级提醒和从清单直接查原始输入仍有改进空间。

## 平台 / Contract 预检查

本任务不涉及中央公共 Contract。业务基线 `cccd653eceb845d4cf1649aa75bb32734ecd9b50`，中央 Frozen 基线 `ee5feb0cc34dbd99790500fadd0c4c932e202a20`。沿用 Architecture V2.1 的分层、Numeric v1 的显示与计算分离；窗口只读取已保存的总量、单位、记录时间和标准元数据。按中央适用 UI 指南开展。无 Contract 冲突或升级，无相关新增 Standard Issue，未改变既有标准解释。

## 本地回归

以下命令均在交付版使用 Python 3.12 执行，合计 58 项通过、0 项失败。

- `python -m unittest tests.test_p3_c_records_ui tests.test_record_summaries`，23 项通过。
- `python -m unittest tests.test_remaining_enterprise_desktop tests.test_remaining_industry_workflow`，5 项通过。
- `python -m unittest tests.test_rs03_excel_project_workflow tests.test_uat03_formal_workflow`，16 项通过。
- `python -m unittest tests.test_enterprise_narrow_ui tests.test_standard_library_pilot`，14 项通过。

交付版另实测从已保存项目再次计算后开始下一家，企业字段和项目记录链接清空，原项目及历史记录保留。探索阶段曾执行 `python -m unittest discover -s tests`，进程返回 1 且未输出完整汇总，因此未取得全仓通过结论。本报告采用本地证据，未取得 GitHub Actions 结果。
