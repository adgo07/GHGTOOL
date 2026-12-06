"""Inputs shared by calcination scenarios in the desktop acceptance probes."""

from __future__ import annotations

from typing import TYPE_CHECKING

from packages.standards.carbon_material_normalization import MaterialRole

if TYPE_CHECKING:
    from packages.ui.carbon_material_page import CarbonMaterialAccountingPage


def fill_calcination_fixture(page: CarbonMaterialAccountingPage):
    process = page._process_rows["calcination"][0]
    feed = next(
        row for row in process["materials"]
        if row["role"].currentData() == MaterialRole.CALCINATION_FEED
    )
    feed["role"].setCurrentIndex(feed["role"].findData(MaterialRole.CALCINATION_FEED))
    feed["name"].setText("煅烧原料")
    feed["mass"].setText("100")
    feed["fixed_carbon"].setText("50")
    feed["volatile_matter"].setText("10")
    product = page._add_material_line(process)
    product["role"].setCurrentIndex(product["role"].findData(MaterialRole.CALCINED_PRODUCT))
    product["name"].setText("煅后料")
    product["mass"].setText("70")
    product["fixed_carbon"].setText("25")
    product["volatile_matter"].setText("2")
    return feed
