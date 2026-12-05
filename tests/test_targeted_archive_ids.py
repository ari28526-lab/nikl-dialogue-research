import sys,json,zipfile,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parents[1]/'scripts/python'))
import audit_targeted_audio_archive_ids as a
class Tests(unittest.TestCase):
 def test_identity_is_not_source_absence(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'archive.zip'
   with zipfile.ZipFile(p,'w') as z:z.writestr('version/doc.json',json.dumps(dict(document=[dict(utterance=[dict(id='doc.1')])])));z.writestr('huge.pcm',b'not read')
   r=a.audit(p,{'doc':['doc.1','doc.2'],'other':['other.1']})
   self.assertEqual(r['rows'][0]['present_ids'],['doc.1']);self.assertEqual(r['rows'][0]['absent_ids'],['doc.2']);self.assertFalse(r['source_absence_established']);self.assertEqual(r['rows'][1]['status'],'not_in_archive_json_names')
if __name__=='__main__':unittest.main()
