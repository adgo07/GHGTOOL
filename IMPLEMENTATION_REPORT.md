# 会话改动梳理 · Windows 成品诊断

业务基线 6587d626，中央锁定 ee5feb0cc34dbd99790500fadd0c4c932e202a20。本任务不涉及中央公共 Contract。无相关 Standard Issue，未改变软件解释。上一阶段试用报告见 [PR #82 对应版本](https://github.com/adgo07/GHGTOOL/blob/6587d626/IMPLEMENTATION_REPORT.md)。

恢复 PR #79 的无人值守探针异常退出和错误原因传递。普通桌面启动维持原异常处理。CI 历史记录仅描述原审计期间。

本地 Windows、Python 3.12 执行以下命令，2 项通过，0 项失败。该轮仅覆盖故障入口，未在本地重建 EXE。远端全量和成品检查以本次 PR 的 Actions 记录为准。

```powershell
python -m unittest tests.test_g08_delivery.G08DeliveryTests.test_windowed_diagnostic_exits_on_error_and_smoke_surfaces_the_cause tests.test_g08_delivery.G08DeliveryTests.test_diagnostic_does_not_catch_desktop_startup_failure
```
