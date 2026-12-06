"""Lazy adapters for callers using the original Application composition API."""

def carbon_excel_type():
    from packages.excel.carbon_material_adapter import CarbonMaterialExcel

    return CarbonMaterialExcel


def create_enterprise_excel(standard_id, implementation, catalog, preview):
    from packages.excel.enterprise_workbook import EnterpriseWorkbookAdapter

    return EnterpriseWorkbookAdapter(standard_id, preview, implementation=implementation)
