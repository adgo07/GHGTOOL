# 仓库工具入口

`scripts/` 是仓库构建与验证工具，不纳入产品安装包的 package discovery。支持以文件路径直接执行的脚本，必须在导入 `scripts.*` 或本仓 `packages.*` 前，按自身 `__file__` 将仓库根加入 `sys.path`，不能依赖调用目录、editable 安装或外部 `PYTHONPATH`。对应测试应在无 `PYTHONPATH`、非仓库工作目录下执行真实子进程，并同时检查合法输入成功、非法输入正常审计失败。

## 历史成品复验

B-HEAT 和 B-EXTERNAL 的脚本依赖当时的 Windows 候选包、配套历史记录和回执。对应结果保存在 [CI 证据目录](../docs/ci)。需要复查旧候选包时，请使用固定版本的 [B-HEAT 成品复验脚本](https://github.com/adgo07/GHGTOOL/blob/74424fc7c29b4be2e2fb175d99c0a3f4e455a605/docs/ci/B_HEAT_PACKAGE_VERIFIER.py) 和 [B-EXTERNAL 成品复验脚本](https://github.com/adgo07/GHGTOOL/blob/74424fc7c29b4be2e2fb175d99c0a3f4e455a605/docs/ci/B_EXTERNAL_PACKAGE_VERIFIER.py)。当前成品使用 [smoke_standalone.py](smoke_standalone.py) 复核。
