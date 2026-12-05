import gzip
from html.parser import HTMLParser
import json
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts/python'))
from prepare_automatic_realization_additional import groups
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'outputs/reviews/automatic_realization_preparation_20261110'

class PackageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with gzip.open(OUT/'준비입력.jsonl.gz','rt',encoding='utf-8') as f:cls.rows=[json.loads(s) for s in f]
    def read(self,name):return json.loads((OUT/name).read_text('utf-8'))
    def test_all_artifacts_cover_same_808_without_outcomes(self):
        ids={r['annotation_id'] for r in self.rows}
        for name,field in [('validation_partition.json','annotation_id'),('validation_scope_manifest.json','annotation_id'),('acoustic_exception_checklist.json','annotation_id'),('blind_review_inputs.json','case_id')]:
            data=self.read(name)['records']
            self.assertEqual(len(data),808);self.assertEqual({r[field] for r in data},ids)
        self.assertTrue(all(r['automatic_realization'] is None and r['researcher_realization'] is None for r in self.rows))
    def test_split_disjoint_and_no_hidden_predictions(self):
        records=self.read('validation_partition.json')['records'];assign={r['annotation_id']:r['partition'] for r in records}
        for component in groups(self.rows):self.assertEqual(len({assign[self.rows[i]['annotation_id']] for i in component}),1)
        audit=self.read('validation_partition_audit.json')
        for key in ('source','recording','speaker'):self.assertEqual(audit['primary_overlap_counts'][key],0)
        self.assertEqual({r['partition'] for r in records},{'calibration','evaluation'})
        self.assertTrue(all(r['prediction'] is None and r['reference_label'] is None for r in records))
    def test_blind_inputs_no_prediction_factors_or_split(self):
        for r in self.read('blind_review_inputs.json')['records']:
            for hidden in ('prediction','support_score','factors','partition'):self.assertNotIn(hidden,r)
            self.assertFalse(r['entry_enabled']);self.assertEqual(r['judgments'],[])
            self.assertFalse(r['window_is_exact_contact'])
    def test_unmeasured_flags_not_declared_clean(self):
        for r in self.read('acoustic_exception_checklist.json')['records']:
            for k in ('silence','noise','overlap','truncated','channel_problem'):self.assertIsNone(r[k])
    def test_html_escaping_and_real_input_lock(self):
        text=(OUT/'눈가림_검토준비.html').read_text('utf-8')
        self.assertIn('<fieldset disabled>',text);self.assertIn('DEMO_ONLY',text)
        self.assertEqual(text.count('</script>'),1)
        self.assertIn('preload="none"',text)
        self.assertNotIn('innerHTML',text)
    def test_templates_cover_frozen_kinds_and_policy_blocked(self):
        contract=json.loads((ROOT/'config/automatic_realization_offline_contract.v1.json').read_text('utf-8'))
        self.assertEqual(set(contract['surface_templates']),{r['kind'] for r in self.rows})
        self.assertFalse(json.loads((ROOT/'config/automatic_realization_execution_policy.json').read_text('utf-8'))['execution_allowed'])

if __name__=='__main__':unittest.main()
