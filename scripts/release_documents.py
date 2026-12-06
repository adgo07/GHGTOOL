"""Render and check the shared Windows release instructions."""

from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from apps.carbon_accounting_desktop.release_info import (
    APP_NAME,
    DATA_SUBDIRECTORY,
    EXECUTABLE_NAME,
    INSTALLATION_SUBDIRECTORY,
    INSTALLER_BASENAME,
    INSTALLER_DISPLAY_NAME,
    LOG_SUBDIRECTORY,
    RELEASE_DISPLAY_VERSION,
    RELEASE_VERSION,
)

from packages.user_copy import (
    CREATE_RECORD,
    DRAFT_REPORT,
    IMPORT_ANNUAL_TEMPLATE,
    GENERAL_SUPPORT_QUALIFICATION,
    PREVIEW_WORKBOOK,
    RECORD_CREATED_EACH_TIME,
    SUPPORT_STATUS_HELP,
)


REPOSITORY_URL = "https://github.com/adgo07/GHGTOOL"
GUIDE_NAME = "测试版使用说明.txt"
SUPPORT_NAME = "USER_STANDARD_SUPPORT.md"
COMPONENT_GUIDE_NAME = "组件与来源.txt"
DOCUMENT_NAMES = (GUIDE_NAME, SUPPORT_NAME, COMPONENT_GUIDE_NAME)
INSTALLER_NAME = f"{INSTALLER_BASENAME}.exe"
PUBLISHED_RELEASE_URL = f"{REPOSITORY_URL}/releases/tag/v{RELEASE_VERSION}"
ISSUES_URL = f"{REPOSITORY_URL}/issues"

DATA_PATH = "%LOCALAPPDATA%\\" + "\\".join(DATA_SUBDIRECTORY)
LOG_PATH = "%LOCALAPPDATA%\\" + "\\".join(LOG_SUBDIRECTORY)
INSTALLED_PROGRAM = "%LOCALAPPDATA%\\" + "\\".join(
    (*INSTALLATION_SUBDIRECTORY, "program", EXECUTABLE_NAME + ".exe")
)
CHECKSUM_COMMAND = f"Get-FileHash .\\{INSTALLER_NAME} -Algorithm SHA256"
INSTALL = (
    f"双击 {INSTALLER_NAME}，按 Inno Setup 安装向导完成安装。"
    "程序按当前 Windows 用户安装，无需管理员权限或另装 Python。"
    f"从开始菜单打开「{INSTALLER_DISPLAY_NAME}」。"
    f"也可在默认安装位置运行 {INSTALLED_PROGRAM}。"
    f"安装程序显示 {RELEASE_DISPLAY_VERSION}，Windows「已安装的应用」显示 {RELEASE_VERSION}。"
)
BACKUP = (
    f"测试版与此前使用同一数据位置的「{APP_NAME}」版本共享当前 Windows 用户的数据目录。"
    "试用前请退出所有程序实例，完整备份数据目录及其中的 SQLite 附属文件。"
    "其中包括项目（projects.sqlite）、核算记录（records.sqlite）和已有的设置库（user.sqlite）。"
    "回退前请另存当前数据，再使用与完整备份相匹配的软件版本恢复。"
    "新版已迁移的数据应由相应版本打开。"
)
UNINSTALL = (
    "从 Windows「设置 → 应用 → 已安装的应用」卸载。"
    "卸载会移除安装文件和快捷方式，项目、核算记录、设置和日志留在用户目录。"
)
ACCOUNTING_STEPS = (
    f"炭素手工录入：从「新建核算」进入炭素材料专用流程，填写核算期间和各核算单元，点击「{CREATE_RECORD}」。需要保留草稿时使用「保存项目」。",
    f"其他行业手工录入：选择行业及适用版次，填写核算年度和活动明细，点击「保存项目」，再点击「{CREATE_RECORD}」。",
    f"炭素附录 B 导入：在「表格导入」中选择工作簿，点击「{PREVIEW_WORKBOOK}」，核对提示后点击「保存有效核算单元为项目」。选择核算单元后，点击「{CREATE_RECORD}」。",
    f"其他行业表格导入：进入该行业的年度核算页，点击「{IMPORT_ANNUAL_TEMPLATE}」。核对预览结果后点击「保存项目」，再点击「{CREATE_RECORD}」。",
)
ACCOUNTING_RESULT = (
    f"{RECORD_CREATED_EACH_TIME}记录可供查看和导出 {DRAFT_REPORT}。"
    "正式提交前请补齐所需附表并完成签署。"
)
FEEDBACK = (
    "反馈时请提供 Windows 版本、软件版本、行业和标准版本、操作步骤及实际结果。"
    "提交前请移除企业名称、台账原文及其他敏感内容。"
)


def _markdown_install() -> str:
    return INSTALL.replace(INSTALLER_NAME, f"`{INSTALLER_NAME}`").replace(
        INSTALLED_PROGRAM, f"`{INSTALLED_PROGRAM}`"
    )


def _markdown_paths() -> str:
    return f"数据目录为 `{DATA_PATH}`。日志目录为 `{LOG_PATH}`。"


def _render_blocks(path: Path, blocks: dict[str, str]) -> str:
    text = path.read_text(encoding="utf-8")
    for key, value in blocks.items():
        start = f"<!-- release-{key}:start -->"
        end = f"<!-- release-{key}:end -->"
        pattern = re.escape(start) + r".*?" + re.escape(end)
        text, count = re.subn(pattern, lambda _: f"{start}\n{value}\n{end}", text, flags=re.S)
        if count != 1:
            raise ValueError(f"{path}: release-{key} 段落应有且只有一处")
    return text


def repository_documents(*, write: bool = False) -> tuple[Path, ...]:
    summary = (
        f"当前发行系列为 Windows x64 {RELEASE_DISPLAY_VERSION} 全行业测试版，"
        f"可从[发行页]({PUBLISHED_RELEASE_URL})下载安装包。安装后从开始菜单启动。"
    )
    status_table = "\n".join((
        "| 状态 | 在软件中可以做什么 |",
        "| --- | --- |",
        *(f"| {state} | {description} |" for state, description in SUPPORT_STATUS_HELP.items()),
        "",
        GENERAL_SUPPORT_QUALIFICATION,
    ))
    sources = {
        f"docs/{SUPPORT_NAME}": {"status": status_table},
        "README.md": {"summary": summary, "paths": _markdown_paths()},
        "docs/DELIVERY.md": {
            "summary": summary,
            "install": _markdown_install(),
            "accounting": "\n".join(f"- {step}" for step in ACCOUNTING_STEPS) + f"\n\n{ACCOUNTING_RESULT}",
            "data": f"{_markdown_paths()}\n\n{BACKUP}\n\n{UNINSTALL}",
            "checksum": f"```powershell\n{CHECKSUM_COMMAND}\n```",
        },
    }
    changed = []
    for name, blocks in sources.items():
        path = PROJECT_ROOT / name
        updated = _render_blocks(path, blocks)
        if path.read_text(encoding="utf-8") != updated:
            changed.append(Path(name))
            if write:
                path.write_text(updated, encoding="utf-8", newline="\n")
    return tuple(changed)


def guide_text(source_commit: str) -> str:
    return (
        f"{APP_NAME} {RELEASE_DISPLAY_VERSION}\nWindows x64 · 全行业测试版\n\n"
        f"安装与启动\n{INSTALL}\n\n"
        f"核算与报告\n" + "\n".join(ACCOUNTING_STEPS) + f"\n{ACCOUNTING_RESULT}\n"
        f"各版次的试用工况、所需资料及限制见同目录 {SUPPORT_NAME}。\n"
        f"{REPOSITORY_URL}/blob/{source_commit}/docs/{SUPPORT_NAME}\n\n"
        f"数据、备份与卸载\n数据目录：{DATA_PATH}\n日志目录：{LOG_PATH}\n{BACKUP}\n{UNINSTALL}\n\n"
        "安装包校验\n测试安装包未经 Authenticode 签名。请在 PowerShell 中计算安装包摘要，与发行页的 SHA256SUMS.txt 核对。\n"
        f"{CHECKSUM_COMMAND}\n{REPOSITORY_URL}/releases\n\n"
        f"反馈\n{FEEDBACK}\n{ISSUES_URL}\n"
    )


def component_guide_text(manifest: dict) -> str:
    environment = manifest["build_environment"]
    qt_version = environment["Qt"]
    qt_series = ".".join(qt_version.split(".")[:2])
    return (
        f"运行时组件与来源\n\n程序来源 {REPOSITORY_URL}/tree/{manifest['source_commit']}\n"
        "同级 components.json 列出随包组件、版本和公开来源。安装目录下 program/build-manifest.json 记录构建来源和程序文件摘要。\n"
        f"本包使用 CPython {environment['Python']}、Qt {qt_version}、PySide6 {environment['PySide6']}，"
        f"由 PyInstaller {environment['PyInstaller']} 生成程序目录。\n\n"
        "Qt 和 PySide 以独立动态库提供，位于 program/PySide6 和 program/shiboken6。"
        "备份后可使用接口兼容的构建替换，并自行调试所替换的库。\n"
        f"Qt 上游源码 https://download.qt.io/archive/qt/{qt_series}/{qt_version}/submodules/\n"
        f"PySide 上游源码 https://code.qt.io/cgit/pyside/pyside-setup.git/ ，使用标签 v{environment['PySide6']}。\n\n"
        "随附许可与通知位于 third-party，物性组件的原包通知位于 program/resources/licenses/steam_if97。"
        "CPython 的 Windows 通知列出了随解释器分发的第三方库。\n"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="生成或检查仓库的 Windows 发布说明段落")
    operation = parser.add_mutually_exclusive_group(required=True)
    operation.add_argument("--check", action="store_true")
    operation.add_argument("--write", action="store_true")
    args = parser.parse_args()
    changed = repository_documents(write=args.write)
    if changed:
        print("已更新" if args.write else "请重新生成", ", ".join(str(path) for path in changed))
    return int(args.check and bool(changed))


if __name__ == "__main__":
    raise SystemExit(main())
