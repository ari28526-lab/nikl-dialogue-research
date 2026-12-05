"""Synthetic schema/retention regressions. No corpus search or audio inference."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('inventory', ROOT/'scripts/python/build_korean_environment_inventory.py')
inventory = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inventory)


class InventoryTests(unittest.TestCase):
    def build(self, rows):
        tmp = tempfile.TemporaryDirectory(dir=ROOT/'work')
        self.addCleanup(tmp.cleanup)
        p=Path(tmp.name)
        source=p/'links.json'
        source.write_text(json.dumps(rows),encoding='utf-8')
        before=source.read_bytes()
        with contextlib.redirect_stdout(io.StringIO()):
            inventory.build(p/'output', source)
        self.assertEqual(before,source.read_bytes())
        return p/'output'

    def read(self,p,name):
        return json.loads((p/name).read_text(encoding='utf-8'))

    def test_missing_null_and_malformed_are_retained(self):
        p=self.build([{}, {'pos':None},{'pos':''},{'pos':['NNG']},{'pos':'NNG'}])
        holds=self.read(p,'tag_holds.json')
        self.assertEqual(len(holds),4)
        self.assertFalse(holds[0]['pos_key_present'])
        self.assertTrue(holds[1]['pos_key_present'])
        self.assertEqual(holds[3]['raw_pos'],['NNG'])
        self.assertTrue(all(x['retain'] for x in holds))

    def test_unregistered_tag_expands_without_collapsing(self):
        p=self.build([{'pos':'NEW_TAG'},{'pos':'NNG'}])
        pairs=self.read(p,'tag_pair_universe.json')
        self.assertEqual(len(pairs),49**2)
        self.assertIn(('NEW_TAG','NNG'),[(x['left_tag'],x['right_tag']) for x in pairs])
        self.assertEqual(self.read(p,'tag_holds.json')[0]['raw_pos'],'NEW_TAG')

    def test_functional_and_missing_pairs_not_excluded(self):
        p=self.build([{'pos':'NNG'}])
        pairs=self.read(p,'tag_pair_universe.json')
        by={(x['left_tag'],x['right_tag']):x for x in pairs}
        for pair in [('NNG','JKS'),('VV','EC'),('NNG','VCP'),('ETM','NNB'),('NA',None),(None,None)]:
            self.assertTrue(by[pair]['retain'])
            self.assertEqual(by[pair]['status'],'unreviewed')

    def test_anchor_is_distinct_from_missing_tag(self):
        p=self.build([])
        data=self.read(p,'inventory.json')
        self.assertIn('utterance_start',data['anchors']['types'])
        self.assertIn('utterance_end',data['anchors']['types'])
        self.assertIn('never boundary',data['anchors']['tag_null_meaning'])
        self.assertIn('intervening_morphemes',data['context_dimensions']['adjacency'])

    def test_added_paths_remain_separate_and_nonexclusive(self):
        p=self.build([])
        data=self.read(p,'inventory.json')
        rows={x['id']:x for x in data['phenomena']}
        self.assertEqual(len(rows),len(data['phenomena']))
        for key in ['I04','I05','M13','C01','C03','C04','C06']:
            self.assertEqual(rows[key]['fallback_tag_template'],'ALL')
            self.assertFalse(rows[key]['automatic_exclusion'])
        self.assertIn('C/V',rows['C01']['sequence_query'])
        self.assertIn('ㅎ',rows['C06']['sequence_query'])
        self.assertIn('V/C',rows['I04']['sequence_query'])
        self.assertIn('(으)러',rows['I04']['sequence_query'])
        self.assertEqual(data['exclusions'],[])

    def test_attachment_and_alternative_policy(self):
        p=self.build([])
        data=self.read(p,'inventory.json')
        particle=next(x for x in data['tag_templates'] if x['id']=='PARTICLE')
        self.assertTrue({'EC','EF','MAG'} <= set(particle['left_tags']))
        self.assertIn('analysis_alternative_id',data['assessment_policy']['unit'])
        self.assertIn('conflicts remain on hold',data['assessment_policy']['aggregate'])

    def test_existing_output_is_not_overwritten(self):
        p=self.build([])
        before=(p/'inventory.json').read_bytes()
        with self.assertRaises(FileExistsError):
            inventory.build(p,p.parent/'links.json')
        self.assertEqual(before,(p/'inventory.json').read_bytes())


if __name__ == '__main__':
    unittest.main()
