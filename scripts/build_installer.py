"""Stage and optionally compile the current-user Windows test installer."""

from __future__ import annotations

import argparse
from hashlib import file_digest
import json
from pathlib import Path
import shutil
import subprocess
import sys
from zipfile import ZIP_DEFLATED, ZipFile


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from apps.carbon_accounting_desktop.release_info import (
    APP_NAME,
    BETA_NUMBER,
    CORE_VERSION,
    EXECUTABLE_NAME,
    INSTALLATION_SUBDIRECTORY,
    INSTALLER_BASENAME,
    INSTALLER_DISPLAY_NAME,
    RELEASE_DISPLAY_VERSION,
    RELEASE_VERSION,
)
from scripts.build_environment import RUNTIME_DISTRIBUTIONS
from scripts.inspect_release import MANIFEST_NAME, inspect_release
from scripts.release_documents import (
    COMPONENT_GUIDE_NAME,
    DOCUMENT_NAMES,
    GUIDE_NAME,
    INSTALLER_NAME,
    ISSUES_URL,
    REPOSITORY_URL,
    SUPPORT_NAME,
    component_guide_text,
    guide_text,
    repository_documents,
)


DOC_MANIFEST = "doc-manifest.json"
RELEASE_KIT_NAME = f"GHGTOOL-{RELEASE_VERSION}-release-kit.zip"
ENGINEERING_NOTE = "发布工程记录（维护者用）.md"


def _read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _write_json(path: Path, value) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def _setup_script() -> str:
    install_dir = "\\".join(INSTALLATION_SUBDIRECTORY)
    program = rf"{{app}}\program\{EXECUTABLE_NAME}.exe"
    version_info = f"{CORE_VERSION}.{BETA_NUMBER}"
    return rf'''[Setup]
AppId=Qingzhou.GHGTOOL.Beta
AppName={INSTALLER_DISPLAY_NAME}
AppVersion={RELEASE_VERSION}
AppVerName={APP_NAME} {RELEASE_DISPLAY_VERSION}
AppPublisher=青舟
AppSupportURL={ISSUES_URL}
AppUpdatesURL={REPOSITORY_URL}/releases
DefaultDirName={{localappdata}}\{install_dir}
DefaultGroupName={INSTALLER_DISPLAY_NAME}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
Compression=lzma2/normal
SolidCompression=yes
WizardStyle=modern
OutputDir=..\release
OutputBaseFilename={INSTALLER_BASENAME}
VersionInfoVersion={version_info}
VersionInfoProductName={APP_NAME}
VersionInfoProductVersion={version_info}
VersionInfoProductTextVersion={RELEASE_VERSION}
UninstallDisplayIcon={program}
CloseApplications=yes
InfoBeforeFile=docs\{GUIDE_NAME}

[Languages]
Name: "zh"; MessagesFile: "ChineseSimplified.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[Files]
Source: "payload\*"; DestDir: "{{app}}\program"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "docs\*"; DestDir: "{{app}}\docs"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{{group}}\{INSTALLER_DISPLAY_NAME}"; Filename: "{program}"; WorkingDir: "{{app}}\program"
Name: "{{group}}\{Path(GUIDE_NAME).stem}"; Filename: "{{app}}\docs\{GUIDE_NAME}"

[Run]
Filename: "{program}"; Description: "启动{APP_NAME}"; WorkingDir: "{{app}}\program"; Flags: nowait postinstall skipifsilent unchecked
'''


def _document_manifest(spec: dict, docs: Path) -> dict:
    return {
        "release_version": spec["release_version"],
        "source_commit": spec["source_commit"],
        "files": {
            path.relative_to(docs).as_posix(): _sha256(path)
            for path in sorted(docs.rglob("*"))
            if path.is_file() and path != docs / DOC_MANIFEST
        },
    }


def verify_installer_documents(stage: Path, build_manifest: dict) -> None:
    """Check the exact user files and the manifest over all installer documents."""

    docs = stage / "docs"
    top_level = {path.name for path in docs.iterdir()}
    expected = {*DOCUMENT_NAMES, "components.json", "third-party", DOC_MANIFEST}
    if top_level != expected:
        raise ValueError(f"安装包文档清单不符，缺少 {expected - top_level}，多出 {top_level - expected}")
    if any(not (docs / name).is_file() for name in DOCUMENT_NAMES):
        raise ValueError("用户文档不存在")
    if len({_sha256(docs / name) for name in DOCUMENT_NAMES}) != len(DOCUMENT_NAMES):
        raise ValueError("安装包包含不同文件名的相同用户说明")
    if _read_json(docs / DOC_MANIFEST) != _document_manifest(build_manifest, docs):
        raise ValueError("安装包文档内容与摘要清单不符")
    if (stage / "setup.iss").read_text(encoding="utf-8-sig") != _setup_script():
        raise ValueError("安装脚本与当前发布配置不符")


def _validate_materials(materials: Path, manifest: dict) -> None:
    docs = materials / "docs"
    components = _read_json(docs / "components.json")
    if not isinstance(components, list) or any(
        not isinstance(entry, dict)
        or any(not isinstance(entry.get(key), str) or not entry[key].strip()
               for key in ("package", "version", "upstream"))
        for entry in components
    ):
        raise ValueError("批准的组件清单缺少组件、版本或来源")
    versions = {entry["package"]: entry["version"] for entry in components}
    if (
        len(versions) != len(components)
        or set(versions) != set(RUNTIME_DISTRIBUTIONS)
        or versions != manifest.get("runtime_components")
    ):
        raise ValueError("批准的组件清单与实际打包版本不符")
    python_version = manifest["build_environment"]["Python"]
    license_dir = docs / "third-party"
    for name in (
        f"CPython-{python_version}-LICENSE.txt", f"CPython-Windows-{python_version}-LICENSE.txt",
        "GPL-3.0.txt", "LGPL-3.0.txt",
    ):
        path = license_dir / name
        if not path.is_file() or not path.stat().st_size:
            raise ValueError(f"缺少随包许可材料 {name}")
    if not (materials / "ChineseSimplified.isl").is_file():
        raise ValueError("缺少 Inno Setup 中文语言文件 ChineseSimplified.isl")
    if any(path.is_symlink() for path in license_dir.rglob("*")):
        raise ValueError("随包许可材料不得包含符号链接")


def _engineering_record(manifest: dict) -> str:
    return (
        "# 发布工程记录（维护者用）\n\n"
        f"{APP_NAME} {RELEASE_DISPLAY_VERSION}，Windows x64，全行业配置。\n\n"
        f"- 程序源提交 {manifest['source_commit']}\n"
        f"- 目录数据版本 {manifest['catalog_data_version']}\n"
        "- 数据库迁移版本 "
        + "、".join(f"{name} {version}" for name, version in sorted(manifest["database_schema_versions"].items()))
        + f"\n\n按[构建、发布与验收说明]({REPOSITORY_URL}/blob/{manifest['source_commit']}"
        "/docs/engineering/WINDOWS_RELEASE.md)取得、审核程序成品并复建。"
        "程序逐文件摘要见 payload/build-manifest.json，随包文档摘要见 docs/doc-manifest.json。"
        "发布产物的摘要见外部发布资产 SHA256SUMS.txt。\n"
    )


def _stage(artifact: Path, materials: Path, stage: Path, manifest: dict) -> None:
    docs = stage / "docs"
    docs.mkdir(parents=True)
    shutil.copytree(materials / "docs/third-party", docs / "third-party")
    shutil.copyfile(materials / "docs/components.json", docs / "components.json")
    shutil.copyfile(materials / "ChineseSimplified.isl", stage / "ChineseSimplified.isl")
    shutil.copyfile(PROJECT_ROOT / "docs" / SUPPORT_NAME, docs / SUPPORT_NAME)
    (docs / GUIDE_NAME).write_text(
        guide_text(manifest["source_commit"]), encoding="utf-8-sig", newline="\r\n"
    )
    (docs / COMPONENT_GUIDE_NAME).write_text(
        component_guide_text(manifest), encoding="utf-8-sig", newline="\r\n"
    )
    _write_json(docs / DOC_MANIFEST, _document_manifest(manifest, docs))
    (stage / "setup.iss").write_text(_setup_script(), encoding="utf-8-sig", newline="\r\n")
    (stage / ENGINEERING_NOTE).write_text(_engineering_record(manifest), encoding="utf-8")
    verify_installer_documents(stage, manifest)

    payload = stage / "payload"
    payload.mkdir()
    for name in [MANIFEST_NAME, *(entry["path"] for entry in manifest["files"])]:
        target = payload / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(artifact / name, target)
    if issues := inspect_release(payload):
        raise ValueError("复制后的安装包程序审核失败\n" + "\n".join(issues))


def _compile(stage: Path, release_dir: Path, compiler: Path, manifest: dict) -> None:
    verify_installer_documents(stage, manifest)
    release_dir.mkdir()
    subprocess.run([str(compiler.resolve(strict=True)), "setup.iss"], cwd=stage, check=True)
    installer = release_dir / INSTALLER_NAME
    if not installer.is_file() or not installer.stat().st_size:
        raise ValueError(f"Inno Setup 未生成预期文件 {INSTALLER_NAME}")
    verify_installer_documents(stage, manifest)
    kit = release_dir / RELEASE_KIT_NAME
    with ZipFile(kit, "w", ZIP_DEFLATED) as archive:
        for path in sorted((stage / "docs").rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(stage).as_posix())
        for name in ("setup.iss", "ChineseSimplified.isl", ENGINEERING_NOTE):
            archive.write(stage / name, name)
    with ZipFile(kit) as archive:
        for path in [DOC_MANIFEST, *_read_json(stage / "docs" / DOC_MANIFEST)["files"]]:
            if archive.read("docs/" + path) != (stage / "docs" / path).read_bytes():
                raise ValueError(f"复建工具包中的文档与安装输入不同 {path}")
    (release_dir / "SHA256SUMS.txt").write_text(
        "".join(f"{_sha256(path)}  {path.name}\n" for path in (installer, kit)),
        encoding="utf-8",
    )


def build_installer(artifact: Path, materials: Path, output: Path, *, compiler: Path | None = None) -> None:
    if stale := repository_documents():
        raise ValueError(f"仓库发布文档需要重新生成 {stale}")
    if issues := inspect_release(artifact):
        raise ValueError("程序目录审核失败\n" + "\n".join(issues))
    manifest = _read_json(artifact / MANIFEST_NAME)
    if manifest.get("standard_profile") != "full" or manifest.get("release_version") != RELEASE_VERSION:
        raise ValueError("安装包需要当前发行版本的全行业配置成品")
    _validate_materials(materials, manifest)
    output.mkdir(parents=True, exist_ok=False)
    stage = output / "build"
    _stage(artifact, materials, stage, manifest)
    if compiler is not None:
        _compile(stage, output / "release", compiler, manifest)


def main() -> int:
    parser = argparse.ArgumentParser(description="准备并核对 Windows 测试版安装包")
    parser.add_argument("artifact", type=Path)
    parser.add_argument("--materials", type=Path, required=True, help="批准许可与语言文件所在目录")
    parser.add_argument("--output", type=Path, required=True, help="新的输出目录")
    parser.add_argument("--iscc", type=Path, help="Inno Setup 6 ISCC.exe 的位置")
    args = parser.parse_args()
    try:
        build_installer(args.artifact, args.materials, args.output, compiler=args.iscc)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
