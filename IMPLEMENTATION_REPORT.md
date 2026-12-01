# 行业测试支持和桌面交互

## 平台 / Contract 预检查

业务实现提交 f9b4a389deb598a4ab41a986612ea99b0373ed85，包含前序清理 f15ae02。中央 Frozen 基线 ee5feb0cc34dbd99790500fadd0c4c932e202a20。沿用 Architecture V2.1 的桌面展示层隔离要求，测试标识只用于软件能力展示。计算 Profile、输入、正式记录及其冻结快照沿用既有规则。本任务不涉及中央公共 Contract。无冲突，无相关新增 Standard Issue，无标准解释变更。

## 用户可见变化

- 其余 51 个已实现的行业版次纳入产品测试范围。新建核算、Excel 入口和标准库使用同一份桌面装配信息，石膏独立版同样显示测试身份。标准法定状态、版次边界、软件验收状态各有自己的含义。查阅[逐版填报清单](docs/USER_STANDARD_SUPPORT.md)可以确定已开放和受限的工况。
- 首页突出新建核算，调整五个主入口到设置之间的键盘顺序。炭素页头及页尾均可生成核算记录。年度页说明正式核算每次成功都会新增不可编辑记录。
- Excel 预览、保存和生成记录按实际步骤展示。项目和记录删除明确影响范围。参数取值说明可用鼠标悬停或键盘查阅。报告补充信息有可访问名称，确认按钮写明后续动作。

## 本地验证

Windows x64、Python 3.12.14、PySide6 6.11.2，以下为应用程序驱动的检查。

- `python -m unittest tests.test_standard_library_pilot` 中两个新增测试通过，核对全目录 51 个测试标记、炭素入口、配套通则、Excel 入口和石膏固定配置。目录跳转专项一项通过，`python -m unittest tests.test_remaining_enterprise_desktop` 三项通过。
- `python -m unittest tests.test_ui_copy_presentation` 五项通过，包括帮助按钮鼠标、键盘与 Esc 恢复焦点。首页和炭素核算另有六项交互专项通过，核对 960×600、1180×720、1366×768 下页头操作的可见性。
- `python scripts/uir04_manual_gui_acceptance.py` 五个程序驱动场景通过，覆盖合法输入生成记录和资料缺失时阻断。上述 UI 专项在与前序清理合并前执行。全量测试与独立成品打包由 Windows CI 在 PR 上另行验证。
- 本轮没有进行真人读屏、人工中文输入法或多显示器验收。产品正式发行及各版次正式支持沿用各自验收出口。
