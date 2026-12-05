import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/python"))
import bareun33_common_source as c


def fixture(corpus="seoul"):
    m = dict(utt_id="u1", token_index=0, morph_index=0, pos="NNG")
    if corpus == "seoul":
        m.update(request_id="r1", sentence_index=0, morph="연구",
                 token_begin_in_utterance=0, token_end_in_utterance=2,
                 human_verified=False)
        annotation = dict(bareun=copy.deepcopy(m), source_gap_in_utterance=False,
                          dictionary=dict(selected_group="1"),
                          comparison=dict(status="same_homonym_group", bareun_group="1",
                                          dictionary_group="1", human_verified=False,
                                          final_selected_group=None), evidence_refs=["a", "b"])
    else:
        m.update(morph_surface="연구", token_begin_utf32=10,
                 token_length_utf32=2, year="2020")
        annotation = dict(current_anchor={k: m[k] for k in ("utt_id", "token_index", "morph_index")},
                          selected_group="1", status="machine_link", human_verified=False,
                          candidate_groups=["1", "2"])
    base = dict(source_file="synthetic", **{"morphology" if corpus == "seoul" else "morphemes": [m]})
    supp = dict(source_file="synthetic", human_verified=False, results=[annotation])
    doc = dict(corpus=corpus, discourse_id="d1", utterances=[
        dict(utterance_id="u1", turn_order=1, original={"text" if corpus == "seoul" else "form": "연구"},
             analysis=dict(status="response_saved", morphemes=[copy.deepcopy(m)])),
        dict(utterance_id="u2", turn_order=2, original={"text" if corpus == "seoul" else "form": ""},
             analysis=dict(status="no_analysis_record", morphemes=[]))])
    return base, supp, doc if corpus == "seoul" else [doc]


class AdapterTests(unittest.TestCase):
    def run_fixture(self, corpus="seoul", data=None):
        return c.adapt(corpus, "synthetic", *(data or fixture(corpus)), "audited/supplement.json.gz")

    def test_many_evidence_and_candidates_do_not_duplicate_occurrence(self):
        for corpus in ("seoul", "modu"):
            tables, counts = self.run_fixture(corpus)
            self.assertEqual(counts["morphemes"], 1)
            self.assertEqual(counts["contexts_without_morphology"], 1)
            self.assertFalse(tables["occurrences"][0]["human_verified"])

    def test_seoul_conflict_is_held(self):
        b, s, d = fixture()
        s["results"][0]["comparison"].update(status="group_conflict", dictionary_group="2")
        tables, _ = self.run_fixture(data=(b, s, d))
        self.assertIsNone(tables["occurrences"][0]["machine_group"])

    def test_seoul_gap_is_held(self):
        b, s, d = fixture()
        s["results"][0]["source_gap_in_utterance"] = True
        tables, _ = self.run_fixture(data=(b, s, d))
        self.assertIsNone(tables["occurrences"][0]["machine_group"])

    def test_missing_annotation_rejected(self):
        b, s, d = fixture()
        s["results"].clear()
        with self.assertRaisesRegex(ValueError, "missing_supplement"):
            self.run_fixture(data=(b, s, d))

    def test_duplicate_annotation_rejected(self):
        b, s, d = fixture()
        s["results"] *= 2
        with self.assertRaisesRegex(ValueError, "duplicate_supplement"):
            self.run_fixture(data=(b, s, d))

    def test_original_morphology_change_rejected(self):
        b, s, d = fixture()
        s["results"][0]["bareun"]["morph"] = "changed"
        with self.assertRaisesRegex(ValueError, "native_morphology_changed"):
            self.run_fixture(data=(b, s, d))

    def test_discourse_join_change_rejected(self):
        b, s, d = fixture()
        d["utterances"][0]["analysis"]["morphemes"][0]["morph"] = "changed"
        with self.assertRaisesRegex(ValueError, "discourse_morphology"):
            self.run_fixture(data=(b, s, d))

    def test_human_promotion_rejected(self):
        b, s, d = fixture()
        s["results"][0]["comparison"]["final_selected_group"] = "1"
        with self.assertRaisesRegex(ValueError, "human_adoption"):
            self.run_fixture(data=(b, s, d))

    def test_modu_coordinates_remain_native(self):
        tables, _ = self.run_fixture("modu")
        row = tables["occurrences"][0]
        self.assertEqual((row["token_begin_native"], row["token_end_native"]), (10, 12))
        self.assertEqual(row["coordinate_scope"], "native_response_coordinates")

    def test_negative_group_rejected(self):
        b, s, d = fixture("modu")
        s["results"][0]["selected_group"] = "-1"
        with self.assertRaisesRegex(ValueError, "invalid_machine"):
            self.run_fixture("modu", (b, s, d))

    def test_same_native_key_in_different_corpora_has_distinct_id(self):
        first, _ = self.run_fixture()
        second, _ = self.run_fixture("modu")
        self.assertNotEqual(first["occurrences"][0]["occurrence_id"],
                            second["occurrences"][0]["occurrence_id"])

    def test_missing_parent_audit_rejected(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(FileNotFoundError):
                c.gate(Path(folder), Path(folder))

    def test_formats_preserve_large_metadata_null_and_identifier(self):
        import tempfile
        from pilot_bareun33_common_source import encode_tables
        with tempfile.TemporaryDirectory() as folder:
            rows = [dict(utterance_id="001", raw_text="", year=None,
                         human_verified=False, turn_order=1,
                         metadata_json=c.canonical({"tiers": "가" * 150000}))]
            files = encode_tables(Path(folder), {"probe": rows})
            self.assertEqual(len(files), 3)
            self.assertTrue(all(x["rows"] == 1 for x in files))


if __name__ == "__main__":
    unittest.main()
