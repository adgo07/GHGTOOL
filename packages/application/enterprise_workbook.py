"""Compatibility import for the enterprise workbook adapter."""

import sys

import packages.excel.enterprise_workbook as enterprise_workbook

sys.modules[__name__] = enterprise_workbook
