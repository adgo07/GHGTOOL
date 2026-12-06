"""Read-only render helpers for the same business tables consumed by Word."""


def cell_text(cell):
    value=cell.value
    if cell.unit:value=f"{value} {cell.unit}".strip()
    if cell.source:value=f"{value}（{cell.source}）" if value else cell.source
    return value


def report_text(model):
    output=list(model.notices)
    for section in model.sections:
        if section.section_id=="basic":continue
        output.append(section.title)
        for table in section.tables:
            if table.context_label:output.append(table.context_label)
            output.append(table.title)
            headers=table.header_rows
            output.append(" | ".join(next((row.cells[i].value for row in reversed(headers) if row.cells[i].value),table.columns[i]) for i in range(len(table.columns))))
            covered={(r,c) for top,left,bottom,right in table.body_merges for r in range(top,bottom+1) for c in range(left,right+1) if (r,c)!=(top,left)}
            for r,row in enumerate(table.rows):output.append(" | ".join("" if (r,c) in covered else cell_text(cell) for c,cell in enumerate(row.cells)))
            output.extend((*table.footnotes, *(row.note for row in table.rows if row.note)))
        output.extend(section.notes)
        output.append("")
    return "\n".join(output)
