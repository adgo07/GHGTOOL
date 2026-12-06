"""Controlled Appendix B input templates and report source provenance."""
from dataclasses import dataclass
from types import MappingProxyType


APPROVED_SOURCE_TEMPLATE_SHA256 = "c805e446994e0863221063109f2b425a545d0c7db88544ba5583102219c1d9e4"
CURRENT_TEMPLATE_VERSION = "2.9.0"


@dataclass(frozen=True, slots=True)
class TemplateIdentity:
    resource_path: str
    sha256: str
    marker: str
    added_capability: str | None = None


# The registered workbook versions are ordered from oldest to newest.
TEMPLATE_IDENTITIES = MappingProxyType({
    "2.0.0": TemplateIdentity(
        "excel_templates/gb_t_32151_34_2024_appendix_b_v2.xlsx",
        "58b38c15d487bdc173f573a50e5b8f3446b5bb4df4693dd696a83742da5235b4",
        "name_types", 'structured_processes',
    ),
    "2.1.0": TemplateIdentity(
        "excel_templates/gb_t_32151_34_2024_appendix_b_v3.xlsx",
        "f303ad02ca03e0464f736dafc39967abd06366a902f1b502dd17470656eb1718",
        "explicit_sources", 'explicit_fuel_sources',
    ),
    "2.2.0": TemplateIdentity(
        "excel_templates/gb_t_32151_34_2024_appendix_b_v4.xlsx",
        "e9b83462eabd97d5c7bd9aae1b4fa97a27d80006a205907c6671e626e8e57f6f",
        "source_policy", 'fuel_source_policy',
    ),
    "2.3.0": TemplateIdentity(
        "excel_templates/gb_t_32151_34_2024_appendix_b_v5.xlsx",
        "7438082b59e6ba294bb953ccc44db0c7a3a16eacbf4f8ddd83f063ce492bb890",
        "direct_calculation", 'direct_calculated_fuel',
    ),
    "2.4.0": TemplateIdentity(
        "excel_templates/gb_t_32151_34_2024_appendix_b_v6.xlsx",
        "ca61cf3133c2663c78ca7409d23f7dd20726e43a8c79adca2aa78faecb3c031a",
        "material_basis", 'material_basis',
    ),
    "2.5.0": TemplateIdentity(
        "excel_templates/gb_t_32151_34_2024_appendix_b_v7.xlsx",
        "e4203f0d5bf9133df5b6abde3bfede8b82905d11d795cd29ba590ea60f7ebb5a",
        "material_notes",
    ),
    "2.6.0": TemplateIdentity(
        "excel_templates/gb_t_32151_34_2024_appendix_b_v8.xlsx",
        "a8ee7272ee4ac3665997f7ce93f78e8fd78c58cb4215ee477c01b76b6f87dff4",
        "fgd_sources", 'explicit_fgd_ratios',
    ),
    "2.7.0": TemplateIdentity(
        "excel_templates/gb_t_32151_34_2024_appendix_b_v9.xlsx",
        "0fa20cbc126fadd2807fe02bea9b26b4a8855285e6b90fc171985557a895fae9",
        "fume_segments", 'segmented_fume',
    ),
    "2.8.0": TemplateIdentity(
        "excel_templates/gb_t_32151_34_2024_appendix_b_v10.xlsx",
        "705a9326f6910bceaad34ce955975a6150731fa8ed2b50ddfe8c2c5188deb729",
        "heat_sources", 'heat_sources',
    ),
    "2.9.0": TemplateIdentity(
        "excel_templates/gb_t_32151_34_2024_appendix_b_v11.xlsx",
        "b1e843a1eb8980c5a9bf4ee11d5b2369abcb89ebf4ca5b8659d8cccaefd166c4",
        "supplement", 'external_supplement',
    ),
})
