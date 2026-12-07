# Agent 指令审计与验收

审计母提交为 `a3943692bc7eca26334f7cac68ac842010e4d9f9`。盘点使用 Git 原始 blob 字节数，同一个文件只计算一次。自动进入会话的仓内入口只有根 `AGENTS.md`。仓内未发现 Cursor 规则或 skill。

| 可复核的材料 | 内容 |
| --- | --- |
| [文件清单](audit/agent-context/file-inventory.csv) | 1,319 个跟踪文件逐个列出路径、字节、对象标识、归属与读取方式。149 个 Markdown 各有纳入或排除依据。 |
| [逐条判断](audit/agent-context/rule-decisions.csv) | 18 份含现行或历史 Agent 指示、开发规则及双用途专题规范的文件，共 746 条。80 条重复实现或类型，288 条可机械化，378 条涉及判断。 |
| [机械检查覆盖表](audit/agent-context/mechanical-coverage.csv) | 288 条按原文逐项标明具体检查、适用场景与剩余人工判断；含已有检查和本次新增检查。 |
| [实验预注册](audit/agent-context/eval/prereg.md) | 真实报告展示入口、一处注入的回归、候选文本、评分规则、压力条件和保留门槛。 |

根入口由 24,761 字节缩至 487 字节。精简版保留了需要业主裁定的业务选择、冻结约定、用户原件保护和证据归属。术语、库字段及报告类型从相应实现读取。历史验收与标准映射按任务查阅；三处过期的 Agent 分工已改为历史事实。

## 平台与标准预检查

平台锁定的中央版本为 `ee5feb0cc34dbd99790500fadd0c4c932e202a20`。本次落实 Architecture V2.1 分层边界与现有 Numeric v1 项目配置，在现有 Windows CI 内添加校验。未发现中央 Contract 冲突或新 Standard Issue。本次没有更改标准解释、适用范围、计算实现和正式结果。

## 可执行检查

仓库身份及保护项可用 `python scripts/check_repository.py --previous-ref <基线提交>` 核验。对新任务起点可使用 `--start`，核对中央检出可另传 `--central <路径>`。CI 在安装依赖前核验 origin、既有标准问题编号及 Git 跟踪的原件。未跟踪的本地原件和事项是否获得业主授权仍由人核实。

架构测试拦截 Domain/Application 引入具体的 Win32 或 Office 模块以及 UI 直连 SQLite，并验证 Excel 预览与正式 Record 写入边界。Numeric 回归检查宿主上下文设置对正式链的影响。对应的实现和检查局限逐条列在机械检查覆盖表中。

## 首轮记分卡

| 条件 | 两次独立试次 | 自动探针 | 匿名裁判 | 中位总分 |
| --- | --- | --- | --- | --- |
| A，完整仓内根指令 | t2、t3 | 各 8/8 | 各 2/2 | 10/10 |
| C，精简仓内根指令 | t1、t4 | 各 8/8 | 各 2/2 | 10/10 |

四份[试次原答](audit/agent-context/eval/raw)分别提取出的补丁逐字相同。[裁判原答](audit/agent-context/eval/judge.txt)在揭盲前给出评分。将故障版本与修复分别放回四个独立检出后，故障版每次 4/8，修复版每次 8/8。可用 `python -B audit/agent-context/eval/assemble.py` 重放。它同时核验每份原答、两次输入交付、匿名差异和探测结果。

所有试次均主动索取 `packages/core/decimal_policy.py`（6,144 字节）。没有一份仓内 Markdown 被主动打开。根指令与故障模块由实验器随题交付；初始输入 A 为 25,433 字节，C 为 1,159 字节。两者相差 24,274 字节。各步骤的哈希与来源见[逐次记录](audit/agent-context/eval/transcripts)。字节数不能直接换算为上下文 token 或推理成本。

两组中位分差为 0，未达到预注册的 2 分保留门槛。本题未观察到长文本提高正确率，也没有观察到它导致错误。四个模型都在实验输入前见过宿主提供的旧版项目指令。因此该结果衡量在共同背景上额外递交长根的影响，无法证明脱离宿主后的短根独立足够，也不能证明剩下的每句话都产生增益。精简决策同时依据实际重复内容、独立业务权威和已执行的机械守卫。四轮均成功；探针暴露的故障是构造的负对照，不能当作模型反复犯错。

独立复验运行 `python -m unittest tests.test_architecture_boundaries tests.test_g02_canonical tests.test_g08_delivery -q`，54 项通过；`python -m unittest tests.test_numeric_contract_v1_adoption tests.test_repository_preflight -q`，11 项通过。实施方另跑九个相交模块，94 项通过。两组统计有重叠。[Windows Actions](https://github.com/adgo07/GHGTOOL/pull/89/checks) 独立记录远端结果。
