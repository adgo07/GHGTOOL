# 青舟温室气体排放核算软件

面向 Windows x64 的离线桌面应用，采用 Python 3.12、PySide6/Qt Widgets 与 SQLite。

| 项目 | 当前状态 |
|---|---|
| 当前 Reference Standard | `GB/T 32151.34—2024`（炭素材料生产企业），通用规则层 `GB/T 32150—2025` |
| 当前标准范围 | 1 项配套通则，全部 52 个行业版次均纳入产品支持范围。炭素使用专用入口，其余 51 个使用年度测试入口。填报与适用边界见[标准核算范围与填报清单](docs/USER_STANDARD_SUPPORT.md)，验证证据见[验收矩阵](docs/governance/GHG_53_INTEGRATION_VERIFICATION_MATRIX.md) |
| 正式支持状态 | **尚未达到正式支持（`SUPPORTED`）状态**；当前按全行业产品路线逐版次验收，路线见 `REFERENCE_STANDARD_ROADMAP.md` |
| Windows 交付 | 已具备 PyInstaller onedir 便携式交付基线与发布审计（尚无 MSI / 安装向导 / 代码签名 / 自动升级） |
| Excel | 炭素使用附录 B 模板，其他行业按标准版次提供年度模板。预览、保存项目与正式核算分步操作，Word 使用冻结记录 |
| 当前工作与实施状态 | 见 [TASK_STATE.md](TASK_STATE.md)；未合并候选不等于已发布能力 |

## 查询参数与因子

新核算需要缺省排放因子时，默认来源为国家温室气体排放因子数据库，须与本次标准版次、活动、气体、单位、期间、地域和方向相符。国家库无匹配值时按该版允许的途径补证，缺必需依据则保存草稿。取用企业实测或供方数据、使用标准规定的全球变暖潜势或有凭据的零因子时，先核对页面列出的适用条件、依据和所需资料。

从「参数与因子库」进入「国家排放因子」，可以离线查询国家库原值、单位、发布版次及出处。按条目编号可定位同名资料中的具体一条。选择「按核算工况查询」可核对标准版次、核算年度及活动条件，查看适用值、缺项原因或所需凭据。「标准参数与取值要求」用于查标准规定的参数及实测条件。

在已保存的正式记录中，使用该次记录的采用依据核查历史取值。国家库当前发布资料与当次快照分别展示。逐版匹配情况见[53 版核查清单](docs/governance/NCSC_FINAL_MATCHING_CATALOG.md)。

## 环境要求

- Windows x64
- Python 3.12 x64
- PySide6（由 `pyproject.toml` 管理）

## 源码安装与启动

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m apps.carbon_accounting_desktop
```

如果系统中存在多个 Python，请确认创建虚拟环境的解释器为 Python 3.12 x64。源码模式下 Catalog 由 `build\databases\catalog.sqlite` 提供；用户记录与日志写入 `%LOCALAPPDATA%\QingzhouEnergySuite\carbon_accounting`。

默认启动全目录配置。验证单标准 Windows 装配时，使用以下启动参数。两种配置都按保存的标准及版次读取本地项目和记录。

```powershell
.\.venv\Scripts\python.exe -m apps.carbon_accounting_desktop --standard-profile carbon-material
.\.venv\Scripts\python.exe -m apps.carbon_accounting_desktop --standard-profile building-gypsum
```

## Windows 便携式交付

构建依赖、启动、数据目录、卸载保留、限制与排障说明见 [docs/DELIVERY.md](docs/DELIVERY.md)。

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\.venv\Scripts\python.exe -m pip install --no-build-isolation -c requirements-build.txt -e ".[build]"
.\.venv\Scripts\python.exe scripts\build_standalone.py --clean
.\.venv\Scripts\python.exe scripts\inspect_release.py dist\QingzhouCarbonAccounting
```

发布包不得包含标准全文、`计算表/`、测试数据库、开发文件或密钥。

`scripts/build_standalone.py` 可用 `--standard-profile carbon-material` 或 `--standard-profile building-gypsum` 构建固定标准的 Windows 包。指定 `--output-root dist` 后，单标准应用位于 `dist/<配置>/QingzhouCarbonAccounting`。用 `python scripts/smoke_standalone.py dist/<配置>/QingzhouCarbonAccounting` 按各自成品清单复核。

## 测试与校验

全量热力测试及构建须在同一Python 3.12 x64环境安装固定CoolProp 8.0.0、NumPy 2.3.3（约束见requirements-build.txt）。普通源码安装也声明这两项；复建环境先执行下列安装/检查，不依赖其他电脑的既有venv。缺库时标准unittest discover会产生_FailedTest/ImportError并以FAILED和非零退出码结束；22个真实用例可能折为1个加载错误而少计21，不能只看测试数量或称为静默跳过。

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\.venv\Scripts\python.exe -c "import CoolProp, numpy; assert CoolProp.__version__ == '8.0.0'; assert numpy.__version__ == '2.3.3'"
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe -m unittest discover -s tests -t . -v
.\.venv\Scripts\python.exe -m compileall apps packages scripts tests
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe scripts\validate_canonical.py
```

Windows CI 会安装构建依赖、执行全量测试、校验 Canonical、构建便携式目录并执行发布审计。正式验证证据可来自本地或 GitHub Actions（Windows / Python 3.12）；报告须如实区分来源。

## 范围边界

- 项目保存与 `.qzproj` 是两个不同概念：当前仍不提供 `.qzproj` 可移植项目文件；已支持基于独立 `projects.sqlite` 的本地项目保存、打开和未完成输入恢复。项目/工作区可变状态不写入记录库。
- 炭素 Excel 按批准的附录 B 模板输入，保留受控模板字节和旧 R2 项目及记录的读取能力。年度行业工作簿按注册标准及版次导入。正式核算成功后追加不可变记录，Word 报告读取该记录的冻结快照。
- 其他行业活动须依适用标准，不猜算或套算；R8批准的软件外部CO₂补充与本标准ES/EI/ET分列，正式产品接入状态见TASK_STATE。
- 不修改、删除或覆盖 `计算表/` 中的用户参考文件。

## 仓库治理

| 文件 | 作用 |
|---|---|
| [AGENTS.md](AGENTS.md) | 本仓长期硬规则与中央治理入口 |
| [REFERENCE_STANDARD_ROADMAP.md](REFERENCE_STANDARD_ROADMAP.md) | 唯一当前产品路线（`GHG-RS01`～`GHG-RS06+`） |
| [HANDOFF.md](HANDOFF.md) | 当前阶段实施交接 |
| [TASK_STATE.md](TASK_STATE.md) | 当前执行状态 |
| [IMPLEMENTATION_REPORT.md](IMPLEMENTATION_REPORT.md) | 当前/最近一个工作包的实施报告 |
| [STANDARD_ISSUES_REGISTER.md](STANDARD_ISSUES_REGISTER.md) | 标准问题与解释台账 |
| [PLATFORM_BASELINE.md](PLATFORM_BASELINE.md) / [platform-lock.json](platform-lock.json) | 锁定的中央 Frozen 基线 |
