"""Bounded stage-B source adapter validation; never a bulk-completion receipt."""
import argparse
import csv
import gzip
import itertools
import json
from pathlib import Path
import platform
import time
from datetime import datetime

import pyarrow as pa
import pyarrow.parquet as pq

import bareun33_common_source as c

ROOT = Path(__file__).resolve().parents[2]
DEPENDENCIES = [
    "bareun33_common_source.py", "pilot_bareun33_common_source.py",
    "seoul_frequency_semantics_v2.py", "frequency_sources_v1.py",
    "frequency_units_v1.py",
]
INTS = {"turn_order", "analysis_row_ordinal", "morph_index",
        "token_begin_native", "token_end_native", "supplement_row_ordinal"}
BOOLS = {"human_verified"}


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".partial")
    tmp.write_text(c.canonical(value) + "\n", encoding="utf-8")
    tmp.replace(path)


def code_hashes():
    return {name: c.sha(Path(__file__).with_name(name)) for name in DEPENDENCIES}


def encode_tables(output, tables):
    # Recording metadata includes the unchanged tier structure in one JSON cell.
    csv.field_size_limit(32 * 1024 * 1024)
    files = []
    for name, rows in tables.items():
        c.require(rows, "empty_pilot_table")
        fields = list(rows[0])
        c.require(all(set(row) == set(fields) for row in rows), "table_field_drift")
        schema = pa.schema([(field, pa.int64() if field in INTS else
                             pa.bool_() if field in BOOLS else pa.large_string())
                            for field in fields])
        table = pa.Table.from_pylist(rows, schema=schema)
        jp, cp, pp = [output / (name + ext) for ext in (".jsonl.gz", ".csv.gz", ".parquet")]
        with gzip.open(jp, "wt", encoding="utf-8", newline="\n") as stream:
            for row in rows:
                stream.write(c.canonical(row) + "\n")
        # All CSV cells are JSON-encoded scalar values. This preserves null,
        # empty string, numeric-looking IDs and literal backslashes distinctly.
        with gzip.open(cp, "wt", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fields)
            writer.writeheader()
            writer.writerows({k: c.canonical(row[k]) for k in fields} for row in rows)
        pq.write_table(table, pp, compression="zstd", row_group_size=5000)
        with gzip.open(jp, "rt", encoding="utf-8") as js, gzip.open(
                cp, "rt", encoding="utf-8-sig", newline="") as cs:
            saved_json = (json.loads(line) for line in js)
            saved_csv = ({k: json.loads(v) for k, v in row.items()} for row in csv.DictReader(cs))
            saved_parquet = (row for batch in pq.ParquetFile(pp).iter_batches(batch_size=5000)
                             for row in batch.to_pylist())
            checked = 0
            for original, j, csv_row, arrow in itertools.zip_longest(
                    rows, saved_json, saved_csv, saved_parquet):
                c.require(original is not None and
                          c.canonical(original) == c.canonical(j) ==
                          c.canonical(csv_row) == c.canonical(arrow), "format_roundtrip")
                checked += 1
            c.require(checked == len(rows), "roundtrip_count")
        files.extend(dict(path=p.name, sha256=c.sha(p), bytes=p.stat().st_size,
                          rows=len(rows)) for p in (jp, cp, pp))
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--root", type=Path)
    parser.add_argument("--output", type=Path,
                        default=ROOT / "work/bareun33_common_source_pilot_20261020")
    args = parser.parse_args()
    root = args.root or Path(c.read(ROOT / "config/bareun33_analysis_20261014.json")["output_root"])
    parents, entries = c.gate(root, ROOT / "outputs/reports")
    chosen = []
    for corpus in ("seoul", "modu"):
        cohort = [x for x in entries if x["corpus"] == corpus]
        chosen.extend(cohort[i] for i in sorted({0, len(cohort) // 2, len(cohort) - 1}))
    contract = dict(schema="bareun33_common_source_pilot.v1", parents=parents,
                    sources=chosen, code_sha256=code_hashes(), mode="six_complete_sources",
                    python=platform.python_version(), pyarrow=pa.__version__,
                    csv_encoding="Each cell is a JSON-encoded scalar; decode after csv.DictReader.",
                    semantic_policy="Existing Seoul machine draft v2; current audited Modu selected_group.",
                    stage_B_complete=False, api_calls=0)
    if not args.execute:
        print(json.dumps(dict(status="parent_audit_gate_passed", pilot_sources=len(chosen),
                              contract_sha256=c.digest(contract))))
        return
    output = args.output.resolve()
    c.require(output.is_relative_to((ROOT / "work").resolve()) and output != ROOT / "work",
              "pilot_output_must_be_workspace_work_child")
    # Preserve previous attempts; explicit new directory required for changed code.
    if (output / "RESULT.json").exists():
        result = c.read(output / "RESULT.json")
        c.require(c.read(output / "CONTRACT.json") == contract, "pilot_contract_changed")
        for source in result["sources"]:
            for item in source["outputs"]:
                c.require(c.sha(output / source["relative"] / item["path"]) == item["sha256"],
                          "pilot_saved_output_changed")
        print(json.dumps(dict(status="existing_pilot_verified", counts=result["counts"])))
        return
    c.require(not output.exists() or not any(output.iterdir()), "preserve_incomplete_pilot")
    output.mkdir(parents=True, exist_ok=True)
    save(output / "CONTRACT.json", contract)
    started = time.monotonic()
    sources, totals = [], {}
    for entry in chosen:
        tables, counts, bindings = c.load_source(root, entry)
        relative = Path(entry["corpus"]) / entry["source_file"]
        dest = c.child(output, relative)
        dest.mkdir(parents=True)
        files = encode_tables(dest, tables)
        for binding in bindings:
            c.require(c.sha(c.child(root, binding["path"])) == binding["sha256"],
                      "source_changed_during_pilot")
        sources.append(dict(relative=relative.as_posix(), entry=entry,
                            counts=counts, inputs=bindings, outputs=files))
        corp = totals.setdefault(entry["corpus"], {})
        for k, v in dict(sources=1, **counts).items():
            corp[k] = corp.get(k, 0) + v
    final_parents, _ = c.gate(root, ROOT / "outputs/reports")
    c.require(final_parents == parents and code_hashes() == contract["code_sha256"],
              "parent_or_code_changed_during_pilot")
    result = dict(status="passed_six_source_adapter_and_format_pilot", recorded_at=datetime.now().astimezone().isoformat(),
                  contract_sha256=c.digest(contract), sources=sources, counts=totals,
                  elapsed_seconds=time.monotonic() - started, stage_B_complete=False,
                  frequencies_built=False, api_calls=0, baseline_modified=False,
                  limitations=["Six-source pilot only; no full common-data or frequency completion.",
                               "Coordinates are preserved in native scope, not silently realigned.",
                               "Machine selections remain non-human annotations.",
                               "Python format agreement verified; R query agreement remains pending."])
    save(output / "RESULT.json", result)
    print(json.dumps({k: result[k] for k in ("status", "counts", "elapsed_seconds", "stage_B_complete")}))


if __name__ == "__main__":
    main()
