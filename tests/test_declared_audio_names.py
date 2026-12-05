import sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parents[1]/'scripts/python'))
import audit_declared_audio_directory_names as a
class Test(unittest.TestCase):
 def test_names_only(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);(p/'doc.1.pcm').write_bytes(b'');(p/'doc.2.pcm').mkdir();(p/'other.txt').write_text('')
   r=a.inventory(p,'doc');self.assertEqual(r['names_seen'],3);self.assertEqual(r['pcm_name_ids'],['doc.1','doc.2']);self.assertFalse(r['child_stat_performed']);self.assertFalse(r['source_absence_established'])
if __name__=='__main__':unittest.main()
