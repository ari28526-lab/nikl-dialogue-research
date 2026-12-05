import importlib.util,tempfile,unittest,zipfile
from pathlib import Path
spec=importlib.util.spec_from_file_location('archives',Path(__file__).parents[1]/'scripts/python/read_bounded_archive_documents.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class ZipTests(unittest.TestCase):
 def test_small_directory_pdf_only(self):
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp);archive=p/'source.zip'
   with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED) as z:
    z.writestr('한글/ReadMe.pdf',b'%PDF-synthetic');z.writestr('(ENG)ReadMe.pdf',b'%PDF-other');z.writestr('speech.pcm',b'raw')
   result=m.probe(str(archive),p/'out')
   self.assertEqual(len(result['documents']),1);self.assertFalse(result['archive_full_sha_performed'])
   self.assertEqual(Path(result['documents'][0]['local_pdf']).read_bytes(),b'%PDF-synthetic')
 def test_large_directory_header_bound(self):
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp);archive=p/'source.zip'
   with zipfile.ZipFile(archive,'w') as z:
    z.writestr('ReadMe.pdf',b'%PDF-synthetic')
    for i in range(10001):z.writestr(str(i)+'.pcm',b'raw')
   result=m.probe(str(archive),p/'out');self.assertEqual(result['method'],'first_eight_local_headers');self.assertEqual(len(result['observed_names']),8);self.assertEqual(len(result['documents']),1)
if __name__=='__main__':unittest.main()
