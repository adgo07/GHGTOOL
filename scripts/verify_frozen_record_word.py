"""用实际历史SQLite与已导出Word复核保存的报告业务表；复制数据库，不改原证据。"""
from __future__ import annotations
import argparse
from contextlib import closing
from decimal import Decimal, InvalidOperation
from hashlib import file_digest, sha256
from io import BytesIO
import json
import sys
from pathlib import Path
import sqlite3
import tempfile

from docx import Document
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from packages.application.reporting.service import build_saved_record_report
from packages.core.parameter_resolution import ParameterResolver
from packages.infrastructure.reporting import render_report_docx
from packages.persistence import SQLiteRecordRepository
from packages.standards.carbon_material import CarbonMaterialCalculator


def appendix_table_values(document_bytes: bytes) -> tuple:
    # The historical fixture puts the editable basic-information table first.
    document = Document(BytesIO(document_bytes))
    def normalized(text: str) -> str:
        lines = text.splitlines()
        if lines:
            try:
                number = Decimal(lines[0].replace(",", ""))
            except InvalidOperation:
                pass
            else:
                if number.is_finite() and "." in lines[0] and "E" not in lines[0]:
                    lines[0] = lines[0].replace(",", "").rstrip("0").rstrip(".")
                elif number.is_finite():
                    lines[0] = lines[0].replace(",", "")
        return (" ".join(" ".join(lines).split())
                .replace("焙烧(炭化) 产生", "焙烧/炭化产生")
                .replace("对应的产生的", "对应的")
                .replace("历史未记录", "当时未记录"))

    return tuple(tuple(tuple(normalized(cell.text) for cell in row.cells) for row in table.rows)
                 for table in document.tables[1:])


def verify(records: Path, record_id: str, expected_docx: Path, *, exact_body: bool = False) -> dict:
    with records.open("rb") as stream:
        original_sha = file_digest(stream, "sha256").hexdigest()
    with tempfile.TemporaryDirectory() as directory:
        copy = Path(directory) / "records.sqlite"
        with closing(sqlite3.connect(records.resolve().as_uri() + "?mode=ro", uri=True)) as source, closing(sqlite3.connect(copy)) as target:
            source.backup(target)
        repository = SQLiteRecordRepository(copy)
        count = len(repository.list_summaries())
        with patch.object(CarbonMaterialCalculator, "calculate", side_effect=AssertionError("历史禁止重算")), \
             patch.object(ParameterResolver, "resolve", side_effect=AssertionError("历史禁止回查Resolver")):
            record = repository.get(record_id)
            if record is None:
                raise ValueError(f"找不到核算记录：{record_id}")
            model = build_saved_record_report(repository, record)
            document = render_report_docx(model)
            historical = expected_docx.read_bytes()
            with ZipFile(BytesIO(document)) as archive:
                actual = archive.read("word/document.xml")
            with ZipFile(BytesIO(historical)) as archive:
                expected = archive.read("word/document.xml")
            tables_unchanged = appendix_table_values(document) == appendix_table_values(historical)
            if not tables_unchanged or (exact_body and actual != expected):
                raise ValueError("历史 Word 的附录 B 或指定正文与预期不一致。")
            if len(repository.list_summaries()) != count:
                raise ValueError("复核期间记录数量发生变化。")
    with records.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != original_sha:
            raise ValueError("复核期间原数据库文件发生变化。")
    return {"record_id": record_id, "algorithm_version": record.algorithm_version,
            "records": count, "original_database_unchanged": True,
            "model_sha256": sha256(repr(model).encode()).hexdigest(),
            "document_xml_sha256": sha256(actual).hexdigest(),
            "appendix_table_values_unchanged": tables_unchanged,
            "word_body_bytes_unchanged": actual == expected}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--records", type=Path, required=True)
    parser.add_argument("--record-id", required=True)
    parser.add_argument("--expected-docx", type=Path, required=True)
    parser.add_argument("--exact-body", action="store_true", help="同时要求正文 XML 每个字节一致")
    args = parser.parse_args()
    print(json.dumps(verify(args.records, args.record_id, args.expected_docx, exact_body=args.exact_body), ensure_ascii=False))
