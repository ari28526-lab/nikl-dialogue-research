"""Stage B1 full common representation; B2 frequencies remain a separate gate."""
import argparse
from collections import Counter
from contextlib import contextmanager
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import time

import pyarrow
import pyarrow.parquet as pq
import bareun33_common_source as c
import pilot_bareun33_common_source as pilot

ROOT = Path(__file__).resolve().parents[2]
GATE = ROOT / "outputs/reports/VALIDATION_bareun33_common_source_20261020.json"
RUN_VALIDATION = ROOT / "outputs/reports/VALIDATION_bareun33_common_runner_20261020.json"


def now():
    return datetime.now().astimezone().isoformat()


@contextmanager
def exclusive(output):
    import msvcrt
    output.mkdir(parents=True, exist_ok=True)
    with (output / "RUN.guard").open("a+b") as guard:
        if guard.tell() == 0:
            guard.write(b"0")
            guard.flush()
        guard.seek(0)
        msvcrt.locking(guard.fileno(), msvcrt.LK_NBLCK, 1)
        try:
            yield
        finally:
            guard.seek(0)
            msvcrt.locking(guard.fileno(), msvcrt.LK_UNLCK, 1)


def code_hashes():
    return dict(pilot.code_hashes(), **{
        Path(__file__).name: c.sha(Path(__file__))})


def build_contract(root):
    parents, entries = c.gate(root, ROOT / "outputs/reports")
    gate = c.read(GATE)
    pp = c.child(ROOT, gate["pilot_result"])
    result = c.read(pp)
    pc = c.read(pp.parent / "CONTRACT.json")
    c.require(gate["status"] == "passed_source_adapter_pilot_and_tests"
              and gate["tests_passed"] is True and gate["pilot_sha256"] == c.sha(pp)
              and gate["code_sha256"] == pc["code_sha256"] == pilot.code_hashes(),
              "validated_adapter_pilot_required")
    c.require(pc["parents"] == parents and result["contract_sha256"] == c.digest(pc)
              and result["status"] == "passed_six_source_adapter_and_format_pilot"
              and all(result["counts"][corp]["sources"] == 3 for corp in ("seoul", "modu")),
              "pilot_parent_or_scope_changed")
    c.require(all(x in entries for x in pc["sources"]), "pilot_sources_not_in_full_cohort")
    for source in result["sources"]:
        for item in source["outputs"]:
            c.require(c.sha(c.child(pp.parent, Path(source["relative"]) / item["path"]))
                      == item["sha256"], "pilot_output_changed")
    return dict(schema="bareun33_common_source_run.v1", parents=parents,
                sources=entries, code_sha256=code_hashes(),
                pilot_gate_sha256=c.sha(GATE), pyarrow=pyarrow.__version__,
                minimum_free_gib=35,
                layer=c.VERSION, human_verified=False, stage_B_complete=False,
                frequency_stage_started=False, api_calls=0,
                format_policy=pc["csv_encoding"],
                coordinate_policy="Preserve native scope; original text and analysis metadata retained separately.",
                partition_policy="One bounded source per partition; no utterance-sized files.")


def state(output, status, counts, **extra):
    pilot.save(output / "STATE.json", dict(status=status, counts=counts,
               updated_at=now(), pid=os.getpid(), api_calls=0, **extra))


def source_relative(entry):
    # Hash directory protects source names containing separators without changing IDs.
    return Path(entry["corpus"]) / c.digest([entry["corpus"], entry["source_file"]])


def process_source(root, output, entry, contract_sha):
    dest = c.child(output, source_relative(entry))
    rp = dest / "RECEIPT.json"
    if rp.exists():
        receipt = c.read(rp)
        c.require(receipt["entry"] == entry and receipt["contract_sha256"] == contract_sha
                  and receipt["status"] == "source_formats_verified",
                  "completed_source_contract_changed")
        # Reuse only completed outputs with their original input identities.
        for item in receipt["inputs"]:
            c.require(c.sha(c.child(root, item["path"])) == item["sha256"],
                      "resume_input_changed")
        for item in receipt["outputs"]:
            c.require(c.sha(c.child(dest, item["path"])) == item["sha256"],
                      "resume_output_changed")
        return receipt, True
    tables, counts, bindings = c.load_source(root, entry)
    dest.mkdir(parents=True, exist_ok=True)
    # Incomplete derived attempts are retained. Never rewrite an old partial.
    attempt = dest / ("attempt_" + datetime.now().strftime("%Y%m%dT%H%M%S%f"))
    attempt.mkdir()
    outputs = pilot.encode_tables(attempt, tables)
    for item in bindings:
        c.require(c.sha(c.child(root, item["path"])) == item["sha256"],
                  "source_changed_during_conversion")
    for item in outputs:
        item["path"] = (Path(attempt.name) / item["path"]).as_posix()
    receipt = dict(status="source_formats_verified", entry=entry,
                   contract_sha256=contract_sha, inputs=bindings, outputs=outputs,
                   counts=counts, completed_at=now(), api_calls=0, human_verified=False)
    pilot.save(rp, receipt)
    return receipt, False


def add_counts(totals, corpus, values):
    counts = totals.setdefault(corpus, {})
    for k, v in dict(sources=1, **values).items():
        counts[k] = counts.get(k, 0) + v


def run(root, output, contract, max_sources=0):
    digest = c.digest(contract)
    with exclusive(output):
        cp = output / "CONTRACT.json"
        if cp.exists():
            c.require(c.read(cp) == contract, "run_contract_changed")
        else:
            c.require(not list(output.glob("*/*/RECEIPT.json")), "unowned_prior_sources")
            pilot.save(cp, contract)
        if (output / "FINAL.json").exists():
            final = c.read(output / "FINAL.json")
            c.require(final["contract_sha256"] == digest, "stored_final_contract_changed")
            return
        totals, receipts = {}, []
        started = time.monotonic()
        try:
            for entry in contract["sources"]:
                if (output / "STOP").exists():
                    state(output, "paused_by_stop_marker", totals)
                    return
                c.require(shutil.disk_usage(output).free >= contract["minimum_free_gib"] * 2**30,
                          "storage_floor")
                c.require(code_hashes() == contract["code_sha256"], "active_code_changed")
                state(output, "running_common_representation", totals)
                rec, reused = process_source(root, output, entry, digest)
                add_counts(totals, entry["corpus"], rec["counts"])
                rp = source_relative(entry) / "RECEIPT.json"
                receipts.append(dict(relative=rp.as_posix(), sha256=c.sha(output / rp)))
                state(output, "running_common_representation", totals,
                      completed_sources=len(receipts), total_sources=len(contract["sources"]),
                      latest_source_reused=reused)
                if max_sources and len(receipts) >= max_sources:
                    state(output, "paused_at_source_limit", totals)
                    return
            parents, entries = c.gate(root, ROOT / "outputs/reports")
            c.require(parents == contract["parents"] and entries == contract["sources"],
                      "parents_changed_during_run")
            for corpus in ("seoul", "modu"):
                c.require(totals[corpus]["sources"] == parents[corpus]["counts"]["sources"] and
                          totals[corpus]["morphemes"] == parents[corpus]["counts"]["morphemes"],
                          "full_cohort_accounting")
            final = dict(status="common_representation_stored_audit_pending",
                         contract_sha256=digest, counts=totals, receipts=receipts,
                         completed_at=now(), this_run_seconds=time.monotonic() - started,
                         stage_B_complete=False, frequencies_built=False, api_calls=0)
            pilot.save(output / "FINAL.json", final)
            state(output, final["status"], totals)
        except Exception as exc:
            state(output, "failed_preserved", totals, error_type=type(exc).__name__)
            raise


def audit(output, root, contract):
    """Read completed receipt hashes and actual Parquet rows independently.

The per-source writer already checked every JSON/CSV/Parquet cell against the
adapter tables. This final pass checks actual artifact hashes, primary-key
uniqueness, native morphology identity and annotation references against inputs.
"""
    final = c.read(output / "FINAL.json")
    contract_sha = c.digest(contract)
    c.require(final["contract_sha256"] == contract_sha, "audit_contract")
    by_entry = {(x["corpus"], x["source_file"]): x for x in contract["sources"]}
    c.require(len(by_entry) == len(contract["sources"]), "audit_duplicate_source")
    checked, totals, seen_sources = [], {}, set()
    for fr in final["receipts"]:
        c.require(not (output / "STOP").exists(), "audit_stop")
        rp = c.child(output, fr["relative"])
        c.require(c.sha(rp) == fr["sha256"], "audit_receipt_changed")
        rec = c.read(rp)
        entry = rec["entry"]
        identity = (entry["corpus"], entry["source_file"])
        c.require(identity not in seen_sources and by_entry.get(identity) == entry
                  and rec["contract_sha256"] == contract_sha, "audit_source_identity")
        seen_sources.add(identity)
        for item in rec["inputs"]:
            c.require(c.sha(c.child(root, item["path"])) == item["sha256"], "audit_input_changed")
        for item in rec["outputs"]:
            path = c.child(rp.parent, item["path"])
            c.require(path.stat().st_size == item["bytes"] and c.sha(path) == item["sha256"],
                      "audit_artifact_changed")
        corpus = entry["corpus"]
        base_path = c.child(root, entry["baseline_relative"])
        base = c.read(base_path / "analysis.json.gz")
        native = base["morphology" if corpus == "seoul" else "morphemes"]
        supp_name = "supplement.json.gz" if corpus == "seoul" else "SUPPLEMENT.json.gz"
        supplement = c.read(c.child(root, entry["supplement_relative"]) / supp_name)
        occurrences = next(x for x in rec["outputs"]
                           if Path(x["path"]).name == "occurrences.parquet")
        seen, rows, selected = set(), 0, 0
        for batch in pq.ParquetFile(c.child(rp.parent, occurrences["path"])).iter_batches(batch_size=5000):
            for row in batch.to_pylist():
                ordinal = row["analysis_row_ordinal"]
                c.require(ordinal == rows and 0 <= ordinal < len(native), "audit_row_order")
                original = native[ordinal]
                key = c.native_key(corpus, original)
                expected_id = c.digest([c.VERSION, corpus, entry["source_file"], list(key)])
                c.require(row["occurrence_id"] == expected_id and expected_id not in seen
                          and row["native_morphology_json"] == c.canonical(original),
                          "audit_native_occurrence")
                seen.add(expected_id)
                annotation = supplement["results"][row["supplement_row_ordinal"]]
                anchor = annotation["bareun"] if corpus == "seoul" else annotation["current_anchor"]
                c.require(c.native_key(corpus, anchor) == key and row["human_verified"] is False,
                          "audit_annotation_join")
                group, basis = (c.seoul_machine_selection(annotation) if corpus == "seoul"
                                else (annotation["selected_group"], annotation["status"]))
                c.require(row["machine_group"] == group and row["semantic_basis"] == basis,
                          "audit_machine_selection")
                rows += 1
                selected += group is not None
        c.require(rows == len(native) == rec["counts"]["morphemes"] and
                  selected == rec["counts"]["machine_selected"], "audit_source_counts")
        for name, expected in (("contexts", "contexts"), ("metadata", "documents")):
            item = next(x for x in rec["outputs"] if Path(x["path"]).name == name + ".parquet")
            c.require(pq.ParquetFile(c.child(rp.parent, item["path"])).metadata.num_rows ==
                      rec["counts"][expected], "audit_context_count")
        add_counts(totals, corpus, rec["counts"])
        checked.append(fr)
        state(output, "running_common_independent_audit", totals,
              audited_sources=len(checked), total_sources=len(contract["sources"]))
    c.require(seen_sources == set(by_entry) and totals == final["counts"], "audit_full_cohort")
    parents, entries = c.gate(root, ROOT / "outputs/reports")
    c.require(parents == contract["parents"] and entries == contract["sources"], "audit_parent_changed")
    return dict(status="passed_common_representation", audited_at=now(), counts=totals,
                final_sha256=c.sha(output / "FINAL.json"), contract_sha256=contract_sha,
                auditor_sha256=c.sha(Path(__file__)), checked_receipts=checked,
                stage_B_complete=False, frequencies_built=False, api_calls=0,
                limits="Representation and joins only. Selection policy shared; no semantic accuracy claim. B2 frequency and final query checks remain.")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--execute", action="store_true")
    p.add_argument("--max-sources", type=int, default=0)
    args = p.parse_args()
    c.require(args.max_sources >= 0, "invalid_source_limit")
    root = Path(c.read(ROOT / "config/bareun33_analysis_20261014.json")["output_root"])
    output = root / "research_common/production_01"
    contract = build_contract(root)
    if not args.execute:
        print(json.dumps(dict(status="preflight_passed", sources=len(contract["sources"]),
                              contract_sha256=c.digest(contract))))
        return
    validation = c.read(RUN_VALIDATION)
    c.require(validation["status"] == "passed_runner_tests"
              and validation["code_sha256"] == code_hashes()
              and validation["contract_sha256"] == c.digest(contract), "runner_validation_required")
    run(root, output, contract, args.max_sources)
    if not (output / "FINAL.json").exists() or (output / "STOP").exists():
        return
    with exclusive(output):
        ap = output / "AUDIT.json"
        if ap.exists():
            result = c.read(ap)
            c.require(result["status"] == "passed_common_representation"
                      and result["final_sha256"] == c.sha(output / "FINAL.json")
                      and result["contract_sha256"] == c.digest(contract), "prior_audit_binding")
        else:
            try:
                result = audit(output, root, contract)
                pilot.save(ap, result)
            except Exception as exc:
                state(output, "audit_failed_preserved", c.read(output / "FINAL.json")["counts"],
                      error_type=type(exc).__name__)
                raise
        state(output, "common_representation_complete_frequency_pending",
              result["counts"], audit_sha256=c.sha(ap), stage_B_complete=False)


if __name__ == "__main__":
    main()
