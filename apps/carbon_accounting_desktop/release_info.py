"""Product identity and Windows paths shared by the desktop host and release tools."""

from __future__ import annotations

import os
from pathlib import Path

from packages.product_version import CORE_VERSION


APP_NAME = "青舟温室气体排放核算软件"
BETA_NUMBER = 1
RELEASE_VERSION = f"{CORE_VERSION}-beta.{BETA_NUMBER}"
RELEASE_DISPLAY_VERSION = f"{CORE_VERSION} Beta {BETA_NUMBER}"
INSTALLER_DISPLAY_NAME = f"{APP_NAME}（测试版）"
EXECUTABLE_NAME = "QingzhouCarbonAccounting"
INSTALLER_BASENAME = f"GHGTOOL-{RELEASE_VERSION}-windows-x64-setup"
INSTALLATION_SUBDIRECTORY = ("Programs", "Qingzhou", "GHGTOOL-Beta")
DATA_SUBDIRECTORY = ("QingzhouEnergySuite", "carbon_accounting", "data")
LOG_SUBDIRECTORY = (*DATA_SUBDIRECTORY[:-1], "logs")


def local_app_data() -> Path:
    value = os.environ.get("LOCALAPPDATA")
    return Path(value) if value else Path.home() / "AppData" / "Local"
