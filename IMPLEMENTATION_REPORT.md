# 状态同步、实际使用验收及RS04 Golden执行报告

2026-11-18，结论：**RS04 Gate BLOCKED**。步骤1状态同步完成；步骤2原生验收未执行；步骤3候选验证已执行，新增Golden6/6通过，G08来源exact对账1失败。RS05未启动。本轮未改生产代码、算法、来源策略或标准解释，停止等待独立验收与后续修复工作包。

## 平台 / Contract预检查

业务仓基线`1b37e391ec41720e743510e68347fa2d21d160f1`，origin已核adgo07/GHGTOOL并fetch，隔离分支codex/rs04-acceptance-closeout。locked central `ee5feb0cc34dbd99790500fadd0c4c932e202a20`保持；Architecture V2.1、Numeric v1/Profiles/Conformance为已采用Frozen。MUST保持分层、declared-profile consistency、ambient independence、项目p40/ROUND_HALF_UP、full-value exact、GUI/Excel同核、可变Project与不可变Record分离。MUST NOT自动升级Frozen、用显示修约或epsilon判业务、报告重算历史或本地冻结公共Excel交换规则。项目Numeric差异为ALLOWED PROJECT DIFFERENCE；无需改中央Contract，中央Excel Numeric仍OPEN/PARTIAL。

相关Standard Issue015/016/017/018/020及既有批准解释沿用，本轮无新解释。FCh来源差异是本轮验收发现的实现缺陷候选，修复前须核既有来源策略，不把两入口任选一方当标准事实。

## 状态同步与历史证据

四根文档、CORE_CHECK/GAPS已同步当前事实，保留唯一路线、标准未SUPPORTED、历史10项关闭/009债。PR63/PR64已合并；PR63 head `eb20e81d254d01e774bc4248459ba343a320b841`的[既有Actions42859240059](https://github.com/adgo07/GHGTOOL/actions/runs/42859240059)全量1156/1156、Standalone22/22成功，是既有GitHub回执，本轮未新跑CI或本地全量。

PR63报告原17500字节存档：[历史报告](docs/rs04/pr63-implementation-history.md)，SHA256 `3774dca84e7b3f496225c87128427fcc71d458e754178e7733a5d248fd90ac3e`。CORE_CHECK原17070字节SHA256 `1d821bfcf5740ac7d32dd8dbcafd3f8fb6f8b6006a057720e16dd44b1cb60ad1`；GAPS原7573字节SHA256 `3112fb5af0be1a95bbb095290bd8e94dcfe69c83401020d3a081effbd96cab9a`，见[历史目录](docs/rs04/history/)。root使用git rev-parse HEAD:原路径与git hash-object --path=原路径 历史副本核三组Git规范内容一致、全exit0；对象分别c21ed92cbc5584ba375129d7d9ae0e86ccb677b5 / f3036d8415f0954e828ed83b8c938619a4c41952 / 6077c59a23dd9014f0a6d7961f108d5e8caef9da。Git规范内容与原磁盘byte SHA分列；此前Python subprocess独立核验挂起后中断exit1，未当作通过。

## 本轮本地验证

根既有忽略环境Python3.12.14 x64；requirements-build的18个固定distribution版本18/18一致。`python -B -m pip check`1次失败：环境无pip模块，未安装/改依赖。以下python均明确使用该已核解释器、cwd隔离worktree；不把组间重叠累计成全量。

| 命令/范围 | 实际结果 | 原始日志 |
|---|---|---|
| `python -B -m unittest tests.test_numeric_contract_v1_adoption tests.test_qzc_n01_c_numeric_unit_pilot tests.test_pr48_mapping_arithmetic tests.test_b_heat_if97 tests.test_b_heat_runtime tests.test_b_fume_segments -v` | 首次101/101，17.163s、wall21.156s、exit0 | tmp/rs04-regression/core-regression.log；[摘要](docs/rs04/core-regression-summary.json) |
| `python -m unittest tests.test_rs04_golden -v` | 最终新增6/6，5.294s、exit0 | tmp/rs04-golden/golden-six-final.log |
| `python docs/rs04/acceptance_g08.py -v` | 独立1项0通过/1失败，37.235s、exit1 | tmp/rs04-golden/g08-source-fail-final.log |
| `git diff --check` | exit0；仅换行提示，无空白错误 | 本轮工具回执 |

101模块回归对子进程设置已存在tmp/rs04-regression为TMP/TEMP。Golden/G08对子进程设置tmp/rs04-golden/temp和Qt offscreen，沙箱内Qt DLL初始化失败，最终用同解释器沙箱外执行；不改依赖。离屏不替代原生验收。

新Golden覆盖完整多源、独立热量路径、材料角色、脱硫批次、监测覆盖及已知焓，固定预期见[Golden证据](docs/rs04/GOLDEN_CASES.md)和conformance JSON。早期夹具/环境失败及临时24项23通过/1错误、17项既有方法运行保留历史，不累计为本轮最终6项结果；失败及修正细节见Golden证据。历史g08-acceptance-final.log的7项/1 mock属性错误不是最终G08来源失败回执，不改报通过。

## G08验收发现

实际Qt控件与v11整本工作簿均达到固定分项/总量、状态一致；项目保存重开、预览零Record、三条不同成功Record、冻结快照及Word回放先完成。随后原始来源exact断言正式FAIL：同一烟气FCh=.02tC/GJ，GUI来源STANDARD_DEFAULT、Excel来源USER_DEFINED，双方factor_id为None。不能据数值/总量相同隐去来源断言或将整组改PASS。

热力原始False/None及输出边界OUTSIDE_ENTERPRISE/UNCONFIRMED差异也保留，路径适用性说明见Golden证据，不静默归一。后续需按既有来源策略定位GUI `_fume_segment_inputs`/`_process`、Domain `_coerce_parameter`与Excel `_factor_cell`，另开最小实现修复包；本轮不先选择来源真值、不新增标准解释。

## 合成样例与无写保护

[原执行样例摘要](docs/rs04/sample-manifest.json)与[可复现脚本](docs/rs04/prepare_samples.py)。首次通过解释器`-B -c`编译执行tmp/rs04-native/prepare_samples.py；v11空母版原字节SHA256 b1e843a1eb8980c5a9bf4ee11d5b2369abcb89ebf4ca5b8659d8cccaefd166c4。有效预览1/1、负数/公式/文本数字拒绝3/3；四次预览均0Record。明确保存Canonical项目重开相等后，正式Application新增1Record，ET=.308、独立补充20.308断言通过，再从冻结Record渲染合成QA Word；不冒充企业验收。

原运行脚本SHA256 c1ab7b90e69306790fd699f062cd9b8317b4907f19a6a00f03c5eb22aab53577。可复现版随后增加--output-dir、由__file__定位仓根及docs/rs04位置校验、项目导入前非空拒绝；未重新生成样例。首次直接保护检查因sys.path缺根ModuleNotFoundError退出1，仅证明无写；日志sample-guard.log保留。修正后同一命令`python -B docs/rs04/prepare_samples.py --output-dir tmp/rs04-native`明确拒绝exit1，前后全部文件hash相同（初次11个、原生新增副本后12个），原始回执tmp/rs04-regression/sample-guard-rev2.log/json；没有覆写用户或样例数据库。

## 原生NOT_RUN与未闭门禁

详见[原生逐项报告](docs/rs04/native-acceptance.md)。用户没有看到顶级CU授权提示，不等于拒绝权限；随后工具报告physical Escape停止，已停止全部CU。源码pythonw owner mismatch、console绑定授权300s超时；未向GHG窗口输入，无截图。Excel/Word16.0.20326.20318确认安装，启动命令返回0但未核界面；WPS未发现。06工作簿只预操作副本，非原生保存回导。不将工具失败写成产品UI失败。

原生鼠标/IME/当前v11 Excel回导/Word分页/人工DPI等NOT_RUN；真实企业、干净目标机、全产品许可与Release保持OPEN。中央Excel Numeric OPEN/PARTIAL、G08来源语义FAIL和原生未执行共同阻止完整Gate PASS；不宣布SUPPORTED。

## 后续顺序

1. 先核既有来源策略，另开小工作包修GUI/Excel来源元数据一致性并重跑G08；不为凑parity改断言。
2. 用户明确恢复CU后补原生实际使用，WPS需另具备相应环境；原生停止不等同拒绝授权。
3. 前置出口闭合后执行RS04独立验收。RS05未启动。本轮验收包供独立复核，未推送或新建PR。

## BLOCKED

问题：当前无法满足RS01～RS03剩余实际使用出口及完整RS04验收条件；G08来源元数据exact不一致，原生实际使用未执行。

证据：独立G08最终1项0通过/1失败、37.235s、exit1，最后来源断言失败；FCh=.02tC/GJ的GUI STANDARD_DEFAULT与Excel USER_DEFINED均无factor_id。原生日志回执为绑定未完成、physical Escape停止；WPS环境未发现。具体见Golden及native-acceptance报告。

为什么不能按原方案继续：数值/总量通过不能替代来源语义一致，自动化不能替代原生实际使用；不得以删断言、旧CI或未核界面把Gate改判PASS。本轮验收包停止等待独立验收，RS05未启动。

可选方案A：先按现有来源策略小包修元数据并重跑G08，用户明确恢复CU且具备相应环境后补原生，再独立验收RS04。

可选方案B：保留当前候选和完整失败/NOT_RUN证据，不推进Gate，不宣称正式支持。

建议：A。普通Bug修复已有AGENTS §11.1授权，不需重复请求批准；修复须核既有来源策略并保留exact验收断言。

需要决策的具体问题：用户何时明确恢复CU原生操作；WPS可用验收环境如何提供或安排。用户未见顶级授权提示不等同拒绝授权。
