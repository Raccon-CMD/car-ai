#!/usr/bin/env python3
import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import openpyxl


FIELD_MAP = {
    "un_number": "unNumber",
    "evacuation_isolation": "evacuationIsolation",
    "person_emergency_measures": "personEmergencyMeasures",
    "leakage_emergency_measures": "leakageEmergencyMeasures",
    "fire_emergency_measures": "fireEmergencyMeasures",
}


def main() -> None:
    parser = argparse.ArgumentParser(description="Build local disposal card JSON index from xlsx.")
    parser.add_argument("source", help="Path to 系统小卡 xlsx")
    parser.add_argument(
        "--output",
        default=str(Path(__file__).resolve().parents[1] / "data" / "disposal_cards.json"),
        help="Output JSON index path",
    )
    parser.add_argument("--sheet", default="Result 1", help="Worksheet name to read")
    args = parser.parse_args()

    source = Path(args.source)
    output = Path(args.output)
    workbook = openpyxl.load_workbook(source, read_only=True, data_only=True)
    worksheet = workbook[args.sheet]
    rows = worksheet.iter_rows(values_only=True)
    headers = [str(value).strip() if value is not None else "" for value in next(rows)]

    records = []
    seen_un_numbers = set()
    for row in rows:
        if not any(_clean(value) for value in row):
            continue
        source_record = dict(zip(headers, row))
        record = {}
        for source_key, target_key in FIELD_MAP.items():
            value = _clean(source_record.get(source_key))
            if value:
                record[target_key] = value
        un_number = record.get("unNumber", "")
        if not un_number or un_number in seen_un_numbers:
            continue
        seen_un_numbers.add(un_number)
        records.append(record)

    generated_at = datetime.now(timezone.utc).isoformat()
    source_sha256 = _sha256(source)
    metadata = {
        "source_file": source.name,
        "source_path": str(source),
        "source_sheet": args.sheet,
        "generated_at": generated_at,
        "record_count": len(records),
        "source_sha256": source_sha256,
    }
    payload = {
        "version": 2,
        "metadata": metadata,
        "sourceFile": metadata["source_file"],
        "sourceSheet": metadata["source_sheet"],
        "generatedAt": metadata["generated_at"],
        "count": metadata["record_count"],
        "sourceSha256": metadata["source_sha256"],
        "records": records,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"wrote {len(records)} records to {output}")


def _clean(value) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


if __name__ == "__main__":
    main()
