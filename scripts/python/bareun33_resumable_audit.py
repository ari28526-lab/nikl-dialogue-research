"""Durable source audit checkpoints; original B1 artifacts remain immutable.

Every resume hashes the receipt and its input/output files before trusting a
checkpoint. Only the expensive row validation is reused. This is a local crash
recovery format, not a signature against a malicious writer.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import time

import pyarrow.parquet as pq
import run_bareun33_common_source as runner
from run_bareun33_common_audit_recovery import save_retry

c = runner.c
VERSION = "common_source_audit_resume_v2"


def code_binding():
    return dict(runner.code_hashes(), **{
        Path(__file__).name: c.sha(Path(__file__)),
        "run_bareun33_common_audit_recovery.py": c.sha(
            Path(__file__).with_name("run_bareun33_common_audit_recovery.py")),
    })


def verify_files(root, rp, receipt, expected_sha):
    c.require(c.sha(rp) == expected_sha, "audit_receipt_changed")
    for item in receipt["inputs"]:
        c.require(c.sha(c.child(root, item["path"])) == item["sha256"],
                  "audit_input_changed")
    for item in receipt["outputs"]:
        path = c.child(rp.parent, item["path"])
        c.require(path.stat().st_size == item["bytes"] and
                  c.sha(path) == item["sha256"], "audit_artifact_changed")


class Progress:
    """Progress is advisory; durable source receipts survive display failures."""
    def __init__(self, folder, save=save_retry):
        self.folder, self.save = folder, save
        self.last = float('-inf')
        self.errors = 0

    def write(self, status, counts, completed, reused, force=False):
        if not force and time.monotonic() - self.last < 10:
            return
        self.last = time.monotonic()
        try:
            self.save(self.folder / 'PROGRESS.json', dict(
                status=status, counts=counts, completed_sources=completed,
                reused_sources=reused, updated_at=runner.now(), pid=os.getpid()))
        except OSError:
            # save_retry retains its unique partial as diagnostic evidence.
            self.errors += 1


def audit(output, root, contract, checkpoint_root=None, *, max_new_sources=0,
          gate=None, validator=None, progress_factory=Progress):
    """Resume row checks under the original output guard and a cache guard.

    gate/validator hooks support bounded fixtures; the CLI always uses the real
    parent gate and source validator. Existing AUDIT.json is never overwritten.
    """
    output, root = Path(output), Path(root)
    c.require(max_new_sources >= 0, 'invalid_source_limit')
    cache = Path(checkpoint_root or output / '_audit_resume_v2')
    gate = gate or (lambda: c.gate(root, runner.ROOT / 'outputs/reports'))
    validator = validator or validate_source
    with runner.exclusive(output):
        final_path = output / 'FINAL.json'
        final = c.read(final_path)
        final_sha = c.sha(final_path)
        contract_sha = c.digest(contract)
        c.require(c.read(output / 'CONTRACT.json') == contract, 'stored_contract_changed')
        c.require(final['contract_sha256'] == contract_sha, 'audit_contract')
        c.require(runner.code_hashes() == contract['code_sha256'], 'frozen_code_changed')
        by_entry = {(x['corpus'], x['source_file']): x for x in contract['sources']}
        c.require(len(by_entry) == len(contract['sources']), 'audit_duplicate_source')
        expected_paths = {(runner.source_relative(x) / 'RECEIPT.json').as_posix()
                          for x in contract['sources']}
        paths = [x['relative'] for x in final['receipts']]
        c.require(len(paths) == len(set(paths)) == len(by_entry) and
                  set(paths) == expected_paths, 'audit_receipt_cohort')

        def parent_check():
            parents, entries = gate()
            c.require(parents == contract['parents'] and entries == contract['sources'],
                      'audit_parent_changed')

        parent_check()
        existing = output / 'AUDIT.json'
        if existing.exists():
            old = c.read(existing)
            c.require(old['status'] == 'passed_common_representation' and
                      old['contract_sha256'] == contract_sha and
                      old['final_sha256'] == final_sha and old['counts'] == final['counts']
                      and old['checked_receipts'] == final['receipts'], 'existing_audit_binding')
            return dict(status='already_passed_preserved', audit_sha256=c.sha(existing))
        binding = dict(version=VERSION, contract_sha256=contract_sha,
                       final_sha256=final_sha, code_sha256=code_binding())
        with runner.exclusive(cache):
            manifest = cache / 'BINDING.json'
            if manifest.exists():
                c.require(c.read(manifest) == binding, 'checkpoint_binding_changed')
            else:
                c.require(not list(cache.glob('source-*.json')), 'unbound_checkpoints')
                save_retry(manifest, binding)
            progress = progress_factory(cache)
            counts, checked, identities = {}, [], set()
            reused = new = 0
            for fr in final['receipts']:
                if (output / 'STOP').exists():
                    progress.write('paused_by_stop_marker', counts, len(checked), reused, True)
                    return dict(status='paused_by_stop_marker', new_sources=new, reused_sources=reused)
                c.require(shutil.disk_usage(cache).free >= contract['minimum_free_gib'] * 2**30,
                          'audit_checkpoint_space_floor')
                rp = c.child(output, fr['relative'])
                rec = c.read(rp)
                entry = rec['entry']
                identity = (entry['corpus'], entry['source_file'])
                c.require(identity not in identities and by_entry.get(identity) == entry and
                          rec['contract_sha256'] == contract_sha and
                          rec['status'] == 'source_formats_verified', 'audit_source_identity')
                identities.add(identity)
                verify_files(root, rp, rec, fr['sha256'])
                body = dict(binding_sha256=c.digest(binding), entry=entry, receipt=fr,
                            inputs=rec['inputs'], outputs=rec['outputs'], counts=rec['counts'],
                            status='source_audit_passed')
                cp = cache / ('source-' + c.digest(list(identity)) + '.json')
                if cp.exists():
                    saved = c.read(cp)
                    c.require(saved.get('body') == body and
                              saved.get('sha256') == c.digest(body), 'checkpoint_corrupt_or_changed')
                    reused += 1
                else:
                    validator(root, rp, rec)
                    # Bind completed row checks to the exact still-present bytes.
                    verify_files(root, rp, rec, fr['sha256'])
                    save_retry(cp, dict(body=body, sha256=c.digest(body)))
                    new += 1
                runner.add_counts(counts, entry['corpus'], rec['counts'])
                checked.append(fr)
                progress.write('running_resumable_audit', counts, len(checked), reused)
                if max_new_sources and new >= max_new_sources:
                    return dict(status='paused_at_source_limit', new_sources=new, reused_sources=reused)
            c.require(identities == set(by_entry) and counts == final['counts'], 'audit_full_cohort')
            parent_check()
            c.require(c.sha(final_path) == final_sha and
                      c.read(output / 'CONTRACT.json') == contract and
                      code_binding() == binding['code_sha256'], 'audit_binding_changed_during_run')
            result = dict(status='passed_common_representation', audited_at=runner.now(),
                          counts=counts, checked_receipts=checked, contract_sha256=contract_sha,
                          final_sha256=final_sha, auditor_sha256=c.sha(Path(__file__)),
                          version=VERSION, new_sources=new, reused_sources=reused,
                          progress_write_errors=progress.errors, stage_B_complete=False,
                          frequencies_built=False, api_calls=0)
            # Output is separate; adoption must explicitly verify these bindings.
            save_retry(cache / 'AUDIT.json', result)
            progress.write('audit_complete', counts, len(checked), reused, True)
            return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--root', required=True, type=Path)
    parser.add_argument('--checkpoint-root', type=Path)
    parser.add_argument('--execute', action='store_true')
    args = parser.parse_args()
    contract = c.read(args.output / 'CONTRACT.json')
    if not args.execute:
        c.require(runner.build_contract(args.root) == contract, 'preflight_contract_changed')
        print(json.dumps(dict(status='preflight_passed', sources=len(contract['sources']))))
        return
    result = audit(args.output, args.root, contract, args.checkpoint_root)
    print(json.dumps({k: result[k] for k in ('status', 'new_sources', 'reused_sources') if k in result}))


# validate_source below is extracted verbatim from the original auditor's row
# checks, then kept in this separate version. Original production code is frozen.


def validate_source(root, rp, rec):
    entry = rec["entry"]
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


if __name__ == "__main__":
    main()
