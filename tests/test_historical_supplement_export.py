import importlib.util
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
import zlib

spec = importlib.util.spec_from_file_location('exporter', Path(__file__).resolve().parents[1] / 'scripts/python/export_historical_supplement_databases.py')
exporter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(exporter)


class LosslessExport(unittest.TestCase):
    def test_storage_null_blob_shards_resume_and_tamper(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); db = root / 'source.sqlite'; out = root / 'out'
            out.mkdir()
            conn = sqlite3.connect(db)
            conn.execute('CREATE TABLE data (id INTEGER, text TEXT, value REAL, payload BLOB)')
            conn.execute('CREATE TABLE empty (x TEXT)')
            conn.executemany('INSERT INTO data(rowid,id,text,value,payload) VALUES (?,?,?,?,?)', [
                (2, 1, '', 0.0, b'\x00\xff'),
                (8, 2, None, None, None),
                (19, 3, '한글\n"쉼표,', 1.25, zlib.compress(json.dumps({'group': '001', 'hold': True}).encode()))])
            conn.commit(); conn.close()
            source_sha = exporter.sha(db)
            params = ('fixture', (str(db), source_sha, {'data', 'empty'}), out, 10, 2)
            first = exporter.export_database(*params)
            self.assertEqual(first['counts'], {'data': 3, 'empty': 0})
            self.assertEqual(exporter.sha(db), source_sha)
            second = exporter.export_database(*params)
            self.assertEqual(first['counts'], second['counts'])
            shard = out / 'fixture/data.000001.csv.gz'
            with shard.open('ab') as f:
                f.write(b'corruption')
            with self.assertRaisesRegex(AssertionError, 'Resume output SHA differs'):
                exporter.export_database(*params)


if __name__ == '__main__':
    unittest.main()
