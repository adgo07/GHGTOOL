# 多标准离线边界与功能修复

## 平台 / Contract 预检查

业务基线 1b37e391ec41720e743510e68347fa2d21d160f1，中央 Frozen 基线 ee5feb0cc34dbd99790500fadd0c4c932e202a20。Architecture V2.1 要求业务内核独立于平台、控件和具体存储。Numeric v1 要求正式路径消费所声明的 Profile，调用环境不得改变结果。此前继承 Decimal traps / 指数范围属于 LOCAL DEFECT，炭素 p40 / HALF_UP 属 ALLOWED PROJECT DIFFERENCE。中央现行 UI 指南按 GUIDE_INDEX 读取。无需升级中央 Contract。Workspace 相关公共规范仍为 DRAFT。

本包沿用全部已登记的标准解释。与测试场景有关的台账包括 001（44/12）、017（蒸汽物性）和 020（烟气分段）。修复未改变上述解释、公式、官方参数或算法版本。正式支持范围与产品路线沿用原批准范围。

## 实现与验收范围

- 数值上下文在正式入口和计算策略中独立构造；显示修约为展开的整数位和进位保留精度。验证启用 Inexact、缩小指数范围以及大数燃料记录生成 Word。
- 可变项目采用事务内版本检查；正式记录关联单独持久化并可重试。验证旧副本改名、交错追加、恢复排队和旧项目增量迁移。records.sqlite 继续只追加成功记录。
- 应用服务通过标准及版本选择计算器、输入编解码器与冻结报告投影。普通项目页面按保存身份选择编辑器；炭素专用项目升级、记录字段和导入提示位于标准对应的适配器。
- 草稿分开保存版本化业务数据与 Qt 呈现状态。旧项目沿用兼容读取。第二种标准仅用于测试，覆盖真 SQLite 保存、重开、正式追加与历史报告分派。受限端能力通过测试宿主验收；当前交付平台为 Windows。

## 本地回归

在 Python 3.12 的独立工作树运行以下命令。各组可能包含相同测试，按命令分别计数。

| 命令 | 结果 |
| --- | --- |
| python -m unittest tests.test_architecture_boundaries tests.test_numeric_contract_v1_adoption tests.test_qzc_n01_c_numeric_unit_pilot | 34 通过 |
| python -m unittest tests.test_offline_standard_dispatch tests.test_project_workspaces tests.test_architecture_boundaries | 20 通过 |
| python -m unittest tests.test_project_workspaces tests.test_canonical_project_inputs tests.test_numeric_contract_v1_adoption tests.test_b1_fuel_lifecycle | 实施阶段 39 通过 |

全量 Windows 测试与独立包的执行来源为 GitHub Actions，以本 PR 当前 head 的检查回执为准。其他操作系统的安装、运行、商店发布及小程序运行时不在本次 Windows 包交付范围内。

### 集成复验

- Python 3.12 执行 python -m unittest tests.test_standard_dispatch tests.test_offline_standard_dispatch tests.test_architecture_boundaries，23 项通过。python -m unittest tests.test_g06_carbon_material tests.test_offline_standard_dispatch，30 项通过。
- python -m unittest tests.test_g08_delivery tests.test_standard_library_pilot tests.test_g07_records tests.test_record_summaries tests.test_project_workspaces tests.test_canonical_project_inputs 首轮 71 项，58 项通过、12 项错误、1 项失败。修复了普通记录格式化的依赖与项目启动失败提示；同一 Python 3.12 环境按首轮日志重跑全部 13 个受影响用例，13 项通过。
- Qt 本地工作树回归中，炭素项目界面最初 22 项中 15 项通过。修复业务草稿恢复、结果指纹及桌面展示恢复后，将 7 个失败场景与新增未完成输入场景分两组重跑，8 项通过。本组由实施者使用本机 Python 3.13 Qt 执行。标准计算回归使用项目 Python 3.12。
- python scripts/validate_canonical.py 通过，覆盖 9 项标准目录、12 项来源、102 项参数、138 项因子；python -m compileall -q apps packages scripts tests 通过。
- Computer Use 在 Windows 会话以独立数据目录启动测试进程，未枚举到可操作的产品窗口，原生点击未验证。新用户点击核算后重新打开记录的真实 Qt 离屏用例通过。完整门禁以 [PR 65](https://github.com/adgo07/GHGTOOL/pull/65) 对应提交的 CI 检查为准。

首轮 GitHub Windows 全量回执（c2f61a6）运行 1169 项，1164 项通过、5 项失败。项目详情展开状态、启动提示、恢复标记文案和关联错误提示均在本地复验覆盖。数值测试另暴露测试顺序依赖：Decimal 的 Inexact 状态在测试开始前可能已存在。回归现在分别从已置位和未置位启动，逐项比较正式计算前后的全部 flags，同时校验结果及证据相同。python -m unittest tests.test_numeric_contract_v1_adoption -q 本地 9/9 通过。[首轮 CI](https://github.com/adgo07/GHGTOOL/actions/runs/46099578459)
