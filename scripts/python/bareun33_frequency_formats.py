"""Frequency table scalar-preserving encodings, separate from frozen B1 code."""
import csv
import gzip
import itertools
import json
import pyarrow as pa
import pyarrow.parquet as pq
import bareun33_common_source as c
INTS = {"frequency"}
BOOLS = set()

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
