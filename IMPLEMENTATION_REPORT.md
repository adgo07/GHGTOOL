# 退役代码与归档复现器复核

## 平台 / Contract 预检查

业务基线为 83632c577a784883d58d849b03673c2aa3c16a35，含主线 74424fc 与上一轮本地清理。本轮实现为 b742c48ffd90f158e44f014f5e034a318a08b4e5。Frozen 基线为 Qingzhou-contracts@ee5feb0cc34dbd99790500fadd0c4c932e202a20。Architecture V2.1 允许版本化行业 Calculator；Numeric v1 及本模块声明的 Decimal Profile 约束正式数值。实现必须保留既有数值和来源选择、独立 Workspace 与冻结 Record，禁止展示状态回流。中央 ACTIVE UI 指南 v0.2 要求按用户入口组织页面，保留错误定位、必要状态及追溯。无公共 Contract 冲突，无需中央变更。涉及已登记的 GHG-STD-32151-34-017，沿用既有 IF97 决定，未变更标准解释、参数或计算公式。

## 复核与删除

按生产入口、行业装配、存储与查询、桌面页面、Excel／Word、数据资产和脚本分区核对。候选项对照代码、字符串访问、Qt 信号、保存／恢复、注册表、打包入口、验收调用及历史索引。无可靠退出证据的对象保留。

- 炭素核算页原先在实际来源目录之外，还创建永久隐藏的下拉框和八个来源开关。去掉旧控件与相应同步代码，验收改用用户当前可操作的目录或开关。移除仅承载文字的隐藏追溯面板。正式结果的追溯原文仍写入单元快照，旧草稿的选项及历史正式记录仍可读取。
- 炭素计算器的私有旧蒸汽查表分支已无正式调用。保留 C.4、C.5 参考表与相应接口。测试现在直接监测实际表查询和 IF97 入口，核对已知焓、自动焓与拒绝回退。
- 九种历史 Excel 母版共用读取和 SHA-256 检查，按最新匹配的版本特征选择原母版。保留各版特征冲突、合并区域和表头验证。移除导入器无读者的字段、无用导入和局部状态，保留目录来源绑定和单位规则唯一性检查。
- 两份只适用旧热力／外部 CO₂ 候选包的复现脚本，以及只用于生成 PR59 定版截图的脚本移出当前树。三份源码的固定版本见[工具索引](scripts/README.md)与[截图索引](docs/ui/pr59-review/README.md)。历史回执、截图、兼容母版、旧项目恢复和现行验收脚本保留。

本轮实现提交净减 1,034 行，其中生产 packages 净减 231 行、三个归档脚本共 794 行。其余差额包括迁移验收入口、强化蒸汽负向用例及更新归档链接。统计均为 Git 物理行数。

## 本地验证

Windows x64 / Python 3.12.14。逐一加载 v1 固定样本和 v2～v11 受控母版，11 个格式均识别为预期版本。逐一替换 v2～v10 的参考母版为无效字节，9 次均在哈希校验处拒绝。热力运行时、专项和 IF97 测试通过 56 项。

- 全仓 175 个 test_*.py 模块按文件名排序分组。使用 python -m unittest -v 执行，三个并行组分别运行 558、566、445 项；最后单独串行运行 tests.test_uir04_finalization 的 9 项。合计 1,578 项，首轮 1,576 通过、1 项失败、1 项报错、0 跳过。独立缩放组通过，保留每个子进程原有的 60 秒限时。
- 几何用例仍从新版开关的 QPushButton.text() 读取状态，实际状态文字在目录按钮与开关的子标签中。测试改为通过可见目录启用、通过卡片开关停用、通过占位开关重新启用，继续检查滚动范围、卡片可见性和草稿输入。运行 python -m unittest -v tests.test_uat02_geometry，1 项通过。
- 涂料 Excel 反例在替换测试工作簿时遇到 Windows 访问拒绝。以默认临时目录运行 python -m unittest -v tests.test_remaining_issue_boundaries，原用例及同模块其余用例共 14 项通过。未调整逻辑或放宽断言。
- 运行 python scripts/uir04_manual_gui_acceptance.py，五个程序驱动的场景通过。运行 python scripts/p3_df_ui_acceptance.py --scale 1.25 --width 1920 --height 1080 --output-dir build/history-review-qa/p3df，53 项通过，生成 8 张离屏截图。这两项是自动化界面证据。
- 运行 python scripts/build_standalone.py --output-root dist/history-review 及 python scripts/smoke_standalone.py dist/history-review/QingzhouCarbonAccounting，成品清单的 source_commit 与实现提交一致。两次隔离启动分别为 2.5 秒和 2.1 秒，Excel → 项目 → IF97 → Record → Word 精确总量为 0.36463733747012286000 tCO₂。51 个年度行业总量匹配，19 个缺依据场景按预期阻断，6 项参数资产逐字节一致。
- 本轮为本地验证。未推送分支或运行 GitHub Actions。全目录 Windows 成品已验证，未重复构建两个独立配置；独立装配由本地回归覆盖。
