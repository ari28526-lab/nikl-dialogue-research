import unittest,tempfile,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parents[1]/'scripts/python'))
from check_exact_pcm_plan import run
class Runtime(unittest.TestCase):
    def test_full_small_run_and_resume(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);pcm=root/'one.pcm';pcm.write_bytes(b'abcd');plan=root/'plan.json';out=root/'out'
            plan.write_text(json.dumps(dict(files=[dict(utterance_id='one',path=str(pcm))],candidate_root_scope='synthetic explicit root')),encoding='utf-8')
            run(plan,out);f=json.loads((out/'FINAL.json').read_text());self.assertEqual(f['counts'],{'exact_file_readable':1})
            run(plan,out);self.assertEqual(json.loads((out/'FINAL.json').read_text())['counts'],{'exact_file_readable':1})
