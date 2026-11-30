"""Standard-specific annual disclosures which do not post to enterprise totals."""

from dataclasses import dataclass

from .industry_formula import Field
from .industry_input_values import _text


@dataclass(frozen=True)
class ReportedItem:
    key: str
    label: str
    unit: str
    clause: str
    detail_label: str = ""
    zero_emissions_method: str = ""

    @property
    def fields(self):
        fields = (("value", self.label, self.unit),) if self.unit else ()
        if self.detail_label:
            fields += (("description", self.detail_label, ""),)
        return fields

    def freeze(self, ctx):
        for row in ctx.tables[self.key]:
            identifier = row["id"]
            location = ctx.row_locations[identifier]
            try:
                value = Field("value", self.label, self.unit).parse(row.get("value")) if self.unit else None
                detail = _text(row.get("description"), self.detail_label, required=bool(self.detail_label and value != 0))
            except ValueError as exc:
                raise ValueError(f"{location}：{exc}") from exc
            name = _text(row.get("label"), "明细名称")
            frozen = {
                "kind": self.key,
                "activity_id": identifier,
                "label": f"{self.label} · {name}" if name else self.label,
                "value": str(value) if value is not None else detail,
                "unit": self.unit,
                "source": _text(row.get("source_note"), "来源说明"),
                "method": detail if self.unit else "",
                "clause": self.clause,
            }
            ctx.separate_information.append(frozen)
            if self.zero_emissions_method:
                ctx.separate_information.append({
                    **frozen, "label": frozen["label"] + "对应排放量", "value": "0", "unit": "tCO₂",
                    "method": self.zero_emissions_method,
                })


def upstream(clause):
    return ReportedItem("disclosure_upstream", "供应链上游排放量", "tCO₂", clause, "核算方法")
