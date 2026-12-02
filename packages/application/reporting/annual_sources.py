"""Show the source saved for each adopted annual parameter."""

from decimal import Decimal, InvalidOperation


_POSITIONAL_FROZEN_EDITIONS = {"gbt_32151_1_2015", "gbt_32151_8_2023"}


def _same_frozen_input(left, right):
    if str(left) == str(right):
        return True
    try:
        return Decimal(str(left)) == Decimal(str(right))
    except InvalidOperation:
        return False


def _matching_submission(adopted, submissions, generated_prefix=None):
    identified = [(number, row) for number, row in submissions if row.get("id") == adopted.get("id")]
    if identified:
        return identified
    if generated_prefix:
        return [(number, row) for number, row in submissions
                if not row.get("id") and any(value not in (None, "") for value in row.values())
                and adopted["id"] == f"{generated_prefix}-{number}"]
    candidates = []
    for number, row in submissions:
        if row.get("id"):
            continue
        fields = {key: value for key, value in row.items()
                  if key not in {"id", "label", "source_note"} and value not in (None, "")
                  and not key.endswith(("_factor_basis", "_region"))}
        if fields and all(key in adopted and _same_frozen_input(value, adopted[key]) for key, value in fields.items()):
            if not row.get("label") or row["label"] == adopted.get("label"):
                candidates.append((number, row))
    return candidates


def parameter_rows(raw, trace, provenance, *, standard_id=None):
    activity_sources = {}
    line_labels = {}
    for line in trace.get("lines", ()):
        if line.get("activity_id"):
            activity_sources[line["activity_id"]] = line.get("source")
        if line.get("id"):
            label = line_labels.setdefault(line["id"], [])
            direction = {
                "bought_power": "购入电力", "sold_power": "输出电力",
                "power_in": "购入电力", "power_out": "输出电力",
                "bought_heat": "购入热力", "sold_heat": "输出热力",
                "heat_in": "购入热力", "heat_out": "输出热力",
            }.get(line.get("source_key"))
            name = f"{direction} · {line['label']}" if direction and direction not in line["label"] else line["label"]
            if name not in label:
                label.append(name)

    original = raw.get("tables", {})
    activity_notes = {row["source_note"] for rows in original.values() for row in rows if row.get("source_note")}
    contexts = {}
    adopted_input = raw.get("adopted_input", {})
    adopted_tables = adopted_input.get("tables", {})
    if standard_id == "gbt_32151_1_2015":
        adopted_tables = {key: adopted_input.get(key, ()) for key in ("desulfurization", "purchased_power")}
        for row in adopted_input.get("fuel", ()):
            method = row.get("method")
            if method in ("annual_solid", "annual_gas", "measured_coal"):
                adopted_tables.setdefault(method, []).append(row)
    positional = standard_id in _POSITIONAL_FROZEN_EDITIONS
    for key, rows in adopted_tables.items():
        submissions = tuple(enumerate(original.get(key, ()), 1))
        for adopted in rows:
            if adopted.get("id"):
                candidates = _matching_submission(adopted, submissions, key if positional else None)
                contexts.setdefault(adopted["id"], []).extend((key, index, submitted) for index, submitted in candidates)
    parameters = provenance.get("parameters", ())
    scoped = {(item["role"], item.get("row_number")): item for item in parameters if item.get("role")}
    rows, missing = [], {}
    for item in parameters:
        key = item["key"]
        label = item["label"]
        basis = item.get("source_note") or item.get("reference")
        source = item.get("source")
        line_id = item.get("line_id")
        candidates = contexts.get(line_id, ())
        if len(candidates) == 1:
            table, row_number, submitted = candidates[0]
            submitted_label = submitted.get("label")
            if submitted_label and submitted_label not in label:
                label = f"{submitted_label} · {label}"
            matched = scoped.get((f"{table}.{key}", row_number))
            if matched and not item.get("role") and item.get("method") == "录入" and (
                matched["unit"] == item["unit"] and _same_frozen_input(matched["value"], item["value"])
            ):
                continue
            basis = basis or submitted.get(f"{key}_factor_basis")
            if source == submitted.get("source_note"):
                source = None
        elif source in activity_notes and not item.get("role"):
            source = None
        if item.get("activity_id"):
            activity = item["activity_id"]
            if source == activity_sources.get(activity):
                source = None
            label = f"{activity} · {label}"
        elif line_id in line_labels:
            label = f"{'、'.join(line_labels[line_id])} · {label}"
        actual_source = basis or source
        factor_evidence = item.get("factor_evidence")
        if not actual_source and not factor_evidence and item.get("method") == "计算":
            actual_source = "由本次核算输入计算"
        if not actual_source and not factor_evidence and not item.get("verification_id"):
            missing[label] = None
        location = item.get("location") or item.get("clause") or item.get("formula_clause")
        year, publication = item.get("factor_year"), item.get("publication_date")
        references = dict.fromkeys(str(value) for value in (
            actual_source or ("来源未记录" if not factor_evidence and not item.get("verification_id") else ""),
            location,
            factor_evidence,
            f"因子数据年 {year}" if year else None,
            f"公告发布日期 {publication}" if publication else None,
            item.get("publication_source_url"),
            item.get("official_url") if item.get("verification_id") else None,
        ) if value)
        rows.append((label, item["value"], item["unit"], "；".join(references)))
    return rows, tuple(missing)
