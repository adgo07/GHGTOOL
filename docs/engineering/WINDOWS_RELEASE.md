# Windows 构建、发布与验收

## 源码运行与测试

在 Windows x64 上使用 Python 3.12 x64。在仓库根目录运行以下命令。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\.venv\Scripts\python.exe -m pip install --no-build-isolation -c requirements-build.txt -e ".[build]"
.\.venv\Scripts\python.exe -m apps.carbon_accounting_desktop
```

源代码默认使用全行业配置。验证炭素或建筑石膏的独立配置时，可在启动命令末尾加 `--standard-profile carbon-material` 或 `--standard-profile building-gypsum`。

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe -m unittest discover -s tests -t . -v
.\.venv\Scripts\python.exe -m compileall -q apps packages resources scripts tests
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe scripts\validate_canonical.py
.\.venv\Scripts\python.exe scripts\release_documents.py --check
```

CoolProp 与 NumPy 由 `requirements-build.txt` 固定版本。全量测试的模块加载错误需作为失败排查。CI 和本地验证分别记录命令与结果。

## 构建并校验程序目录

```powershell
.\.venv\Scripts\python.exe scripts\build_standalone.py --clean
.\.venv\Scripts\python.exe scripts\inspect_release.py dist\QingzhouCarbonAccounting
.\.venv\Scripts\python.exe scripts\verify_release_archive.py dist\QingzhouCarbonAccounting
.\.venv\Scripts\python.exe scripts\smoke_standalone.py dist\QingzhouCarbonAccounting
```

独立配置加 `--standard-profile`，其结果位于 `dist/<配置>/QingzhouCarbonAccounting`。`build-manifest.json` 记录源提交、工具链、目录数据版本、数据库迁移版本和逐文件摘要。发布包的数据库只允许随附目录数据库，不能含标准全文、用户参考文件、测试数据、开发文件或密钥。

## 整理并编译安装包

使用通过审核的全行业独立目录成品。把批准的组件材料解压到独立目录，保留 `ChineseSimplified.isl`、`docs/components.json` 和 `docs/third-party/`。组件清单应与该次程序实际打包的依赖版本一致，许可通知应包含与实际解释器同版本的 CPython 和 Windows 原包许可文件。旧包材料可在版本全部吻合时复用。安装脚本保留原测试版的安装标识与当前用户安装方式。

```powershell
.\.venv\Scripts\python.exe scripts\build_installer.py dist\QingzhouCarbonAccounting --materials approved-materials --output dist\installer --iscc "C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
```

省略 `--iscc` 时只生成并校验构建目录里的安装输入，便于独立检查。安装包与复建工具包输出到构建目录旁的 `release` 子目录，`SHA256SUMS.txt` 由成品字节生成。复建工具包包括同一份用户说明、组件材料、安装脚本和工程记录。复建时将对应的已审核程序目录放在 `setup.iss` 同级的 `payload` 目录内，再用 Inno Setup 6 编译。复建后重新计算产物摘要。

编辑 README 或安装文档时，保留自动生成段落的注释边界，运行 `python scripts/release_documents.py --write` 更新。生成的文档清单包含发行版本、源提交及随包文档的 SHA-256。测试版说明只随安装包和复建工具包提供，使用同一文件名。

## 正式发布待验收

| 项目 | 验收证据 |
| --- | --- |
| 适用工况与报告 | 行业负责人逐项确认工况、边界及附表，并用脱敏企业样例串通从安装到报告的全过程。 |
| 干净 Windows 与受管设备 | 验证当前用户安装与卸载、应用控制、SmartScreen 及防病毒策略。 |
| 旧数据与恢复 | 用旧版数据库副本验证备份、迁移和回退，检查项目与历史记录。 |
| 本机交互与报告环境 | 验证鼠标、中文输入法、不同 DPI、原生 Office/WPS 和打印。 |
| 许可与正式发行 | 按实际成品复核组件、素材和数据的交付权利及源码提供方式，确认签名、时间戳、授权及支持渠道。 |
| 产物与出处 | 保存安装包、工具包摘要、CI 或本地验证回执、签收记录、不可变发行标签及恢复说明。 |

逐行业验收记录见[验证矩阵](../governance/GHG_53_INTEGRATION_VERIFICATION_MATRIX.md)。

## 已发布测试版与历史材料

2026-12-04 的 Beta 1 安装包、复建工具包及摘要见[已发布资产](https://github.com/adgo07/GHGTOOL/releases/tag/v1.1.0-beta.1)。上游程序为 [Actions 47256612680 的全行业成品](https://github.com/adgo07/GHGTOOL/actions/runs/47256612680)，artifact 15807865369，源提交 `cccd653eceb845d4cf1649aa75bb32734ecd9b50`。已发布安装包 SHA-256 为 `5755187cf00d669100a4f6807ca51037757e39020412f968562c7df2ad48a46a`，复建工具包 SHA-256 为 `6bc178447c7b9bee4f3e02fb67d2067341274fc0d94740ee13364fa19c9c7f3a`。

2026 年 10 月便携工程候选的证据保存在[当时的交付文档](https://github.com/adgo07/GHGTOOL/blob/cccd653eceb845d4cf1649aa75bb32734ecd9b50/docs/DELIVERY.md)。
