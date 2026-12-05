"""Read-only, audit-gated adapters for common 3.3 occurrence/context tables.

This is a data representation, not a new annotation or frequency policy.
Native morphology is retained verbatim as JSON. Evidence stays in its audited
parent store and is addressed by the exact source path and result ordinal.
"""
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path

from seoul_frequency_semantics_v2 import select as seoul_machine_selection
from frequency_units_v1 import pos as comparative_pos

VERSION = "bareun33_common_occurrences_v1"
SUPPLEMENTS = {
    "seoul": ("supplements/seoul/production_01",
              "AUDIT_bareun33_seoul_supplements_20261020.json",
              "passed_complete_seoul_supplements", "final_sha256", "receipts"),
    "modu": ("supplements/modu_v1/production_02",
             "AUDIT_bareun33_supplements_20261017.json",
             "passed_complete_offline_supplements", "supplement_final_sha256",
             "source_receipts"),
}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path):
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8-sig") as stream:
        return json.load(stream)


def child(root, rel):
    root = Path(root).resolve()
    result = (root / rel).resolve()
    require(result != root and result.is_relative_to(root), "path_outside_parent")
    return result


def unique(items, key, reason):
    result = {}
    for item in items:
        k = key(item)
        require(k not in result, reason)
        result[k] = item
    return result


def gate(root, reports):
    """Verify small parent receipts, not repeat the completed full audits."""
    root, reports = Path(root), Path(reports)
    baseline = read(root / "CONTRACT.json")
    baseline_sha = digest(baseline)
    final = read(root / "FULL_FINAL.json")
    audit_path = reports / "AUDIT_bareun33_full_20261014.json"
    audit = read(audit_path)
    require(final["status"] == "complete_with_explicit_coverage_reviews" and
            audit["status"] == "passed_complete_baseline", "baseline_not_audited")
    require(final["contract_sha256"] == audit["contract_sha256"] == baseline_sha
            and audit["full_final_sha256"] == sha(root / "FULL_FINAL.json"),
            "baseline_audit_binding")
    base_sources = unique(audit["sources"],
                          lambda x: (x["corpus"], x["source_file"]),
                          "duplicate_baseline_source")
    entries, parents = [], {
        "baseline_contract_sha256": baseline_sha,
        "baseline_final_sha256": sha(root / "FULL_FINAL.json"),
        "baseline_audit_sha256": sha(audit_path),
    }
    for corpus, (rel, report, status, final_key, receipt_key) in SUPPLEMENTS.items():
        folder = child(root, rel)
        c, f, a = read(folder / "CONTRACT.json"), read(folder / "FINAL.json"), read(reports / report)
        require(a["status"] == status, "supplement_audit_required")
        require(f["contract_sha256"] == a["contract_sha256"] == digest(c)
                and a[final_key] == sha(folder / "FINAL.json")
                and a["counts"] == f["counts"], "supplement_audit_binding")
        parent_base = (c["adapter_contract"]["analysis_contract_sha256"]
                       if corpus == "seoul" else c["baseline_contract_sha256"])
        require(parent_base == baseline_sha, "supplement_wrong_baseline")
        fs = unique(f["receipts"], lambda x: x["source_file"], "duplicate_final_source")
        ars = unique(a[receipt_key], lambda x: x["source_file"], "duplicate_audit_source")
        expected = {source for corp, source in base_sources if corp == corpus}
        require(set(fs) == set(ars) == expected, "supplement_source_cohort")
        require(len(fs) == f["counts"]["sources"] == final["counts"][corpus + "_sources"]
                and f["counts"]["morphemes"] == final["counts"][corpus + "_morphemes"],
                "supplement_cohort_counts")
        require(a.get("new_api_calls") == 0 and a.get("baseline_modified") is False,
                "unexpected_audit_scope")
        for source in fs:
            fr = fs[source]
            require(fr["receipt_sha256"] == ars[source]["receipt_sha256"],
                    "audited_source_receipt_binding")
            rp = Path(source) / "RECEIPT.json" if corpus == "seoul" else Path(fr["receipt_relative"])
            entries.append(dict(corpus=corpus, source_file=source,
                                baseline_relative=(Path("full") / corpus / rp.parent).as_posix(),
                                supplement_relative=(Path(rel) / rp.parent).as_posix(),
                                baseline_receipt_sha256=base_sources[(corpus, source)]["receipt_sha256"],
                                supplement_receipt_sha256=fr["receipt_sha256"]))
        parents[corpus] = dict(contract_sha256=digest(c),
                              final_sha256=sha(folder / "FINAL.json"),
                              audit_sha256=sha(reports / report),
                              counts=f["counts"])
    require(len(entries) == len(base_sources), "unhandled_baseline_corpus")
    return parents, entries


def native_key(corpus, row):
    keys = (("utt_id", "request_id", "sentence_index", "token_index", "morph_index")
            if corpus == "seoul" else ("utt_id", "token_index", "morph_index"))
    return tuple(row[k] for k in keys)


def adapt(corpus, source, base, supplement, discourse, supplement_ref):
    """One source in memory. Never multiply occurrences by candidates/evidence."""
    native = base["morphology" if corpus == "seoul" else "morphemes"]
    require(base["source_file"] == supplement["source_file"] == source, "source_identity")
    require(supplement.get("human_verified") is False, "unexpected_human_layer")
    records = unique(enumerate(supplement["results"]),
                     lambda pair: native_key(corpus, pair[1]["bareun"] if corpus == "seoul"
                                             else pair[1]["current_anchor"]),
                     "duplicate_supplement_anchor")
    require(len(records) == len(native), "missing_supplement_rows")
    documents = [discourse] if corpus == "seoul" else discourse
    doc_ids, contexts, context_map, metadata = set(), [], {}, []
    for doc in documents:
        did = doc["discourse_id"]
        require(did not in doc_ids and doc["corpus"] == corpus, "duplicate_or_wrong_document")
        doc_ids.add(did)
        metadata.append(dict(corpus=corpus, source_file=source, document_id=did,
                             metadata_json=canonical({k: v for k, v in doc.items()
                                                      if k != "utterances"})))
        turns = doc["utterances"]
        require([u["turn_order"] for u in turns] == list(range(1, len(turns) + 1)),
                "turn_order")
        for u in turns:
            uid = u["utterance_id"]
            require(uid not in context_map, "duplicate_context")
            original, analysis = u["original"], u["analysis"]
            raw = original.get("text", "") if corpus == "seoul" else original.get("form")
            require(raw is None or isinstance(raw, str), "invalid_original_text")
            # Native analysis metadata records overrides, stripped input and gaps.
            # No guessed surface text or cross-version transcription is introduced.
            context = dict(version=VERSION, corpus=corpus, source_file=source,
                           document_id=did, utterance_id=uid, turn_order=u["turn_order"],
                           raw_text=raw, analysis_status=analysis["status"],
                           original_json=canonical(original),
                           analysis_metadata_json=canonical({k: v for k, v in analysis.items()
                                                             if k not in {"morphemes", "wsd"}}))
            context_map[uid] = (context, analysis.get("morphemes", []))
            contexts.append(context)
    observed = unique(native, lambda m: native_key(corpus, m), "duplicate_baseline_anchor")
    discourse_rows = [m for _, rows in context_map.values() for m in rows]
    linked = unique(discourse_rows, lambda m: native_key(corpus, m), "duplicate_discourse_morph")
    require(observed == linked, "discourse_morphology_mismatch")
    occurrences, seen = [], set()
    for ordinal, m in enumerate(native):
        key = native_key(corpus, m)
        require(key in records and m["utt_id"] in context_map, "missing_anchor_or_context")
        supplement_ordinal, annotation = records.pop(key)
        require(annotation.get("human_verified", False) is False and
                m.get("human_verified", False) is False, "human_status_changed")
        if corpus == "seoul":
            require(annotation["bareun"] == m, "seoul_native_morphology_changed")
            require(annotation["comparison"]["human_verified"] is False and
                    annotation["comparison"]["final_selected_group"] is None,
                    "seoul_human_adoption")
            group, basis = seoul_machine_selection(annotation)
            lemma, token_key = m["morph"], [m[k] for k in ("request_id", "sentence_index", "token_index")]
            begin, end = m["token_begin_in_utterance"], m["token_end_in_utterance"]
            scope = "native_utterance_analysis_coordinates"
            year = None
        else:
            group, basis = annotation["selected_group"], annotation["status"]
            lemma, token_key = m["morph_surface"], [m["token_index"]]
            begin = m["token_begin_utf32"]
            end = begin + m["token_length_utf32"]
            scope = "native_response_coordinates"
            year = str(m["year"])
        require(group is None or (isinstance(group, str) and group.isdigit() and int(group) > 0),
                "invalid_machine_group")
        context = context_map[m["utt_id"]][0]
        occurrence_id = digest([VERSION, corpus, source, list(key)])
        require(occurrence_id not in seen, "duplicate_occurrence")
        seen.add(occurrence_id)
        occurrences.append(dict(version=VERSION, corpus=corpus, source_file=source, year=year,
                                occurrence_id=occurrence_id, document_id=context["document_id"],
                                utterance_id=m["utt_id"], turn_order=context["turn_order"],
                                analysis_row_ordinal=ordinal, token_key_json=canonical(token_key),
                                morph_index=m["morph_index"], lemma=lemma, pos_raw=m["pos"],
                                pos_compare=comparative_pos(m["pos"]), machine_group=group,
                                semantic_basis=basis, human_verified=False,
                                token_begin_native=begin, token_end_native=end,
                                coordinate_scope=scope, native_morphology_json=canonical(m),
                                supplement_reference=supplement_ref,
                                supplement_row_ordinal=supplement_ordinal))
    require(not records, "unused_supplement_rows")
    counts = dict(morphemes=len(occurrences), contexts=len(contexts), documents=len(metadata),
                  machine_selected=sum(x["machine_group"] is not None for x in occurrences),
                  unselected=sum(x["machine_group"] is None for x in occurrences),
                  contexts_without_morphology=sum(not rows for _, rows in context_map.values()))
    return dict(occurrences=occurrences, contexts=contexts, metadata=metadata), counts


def load_source(root, entry):
    root = Path(root)
    baseline = child(root, entry["baseline_relative"])
    supp = child(root, entry["supplement_relative"])
    require(sha(baseline / "RECEIPT.json") == entry["baseline_receipt_sha256"] and
            sha(supp / "RECEIPT.json") == entry["supplement_receipt_sha256"], "source_receipt_changed")
    br, sr = read(baseline / "RECEIPT.json"), read(supp / "RECEIPT.json")
    name = "supplement.json.gz" if entry["corpus"] == "seoul" else "SUPPLEMENT.json.gz"
    selected = [(baseline, br, n) for n in ("analysis.json.gz", "discourse.json.gz")]
    selected.append((supp, sr, name))
    bindings = []
    for folder, receipt, filename in selected:
        path, expected = child(folder, filename), receipt["outputs"][filename]
        require(path.stat().st_size == expected["bytes"] and sha(path) == expected["sha256"],
                "source_output_changed")
        bindings.append(dict(path=path.relative_to(root).as_posix(), **expected))
    tables, counts = adapt(entry["corpus"], entry["source_file"],
                           read(baseline / "analysis.json.gz"), read(supp / name),
                           read(baseline / "discourse.json.gz"),
                           (Path(entry["supplement_relative"]) / name).as_posix())
    require(counts["morphemes"] == sr["counts"]["morphemes"] ==
            br["counts"][entry["corpus"] + "_morphemes"], "source_accounting")
    return tables, counts, bindings
