import sqlite3
from pathlib import Path
import sys
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts/python'))
from three_corpus_occurrences import dialect_reference, frequency_rows, paired_links


class DialectOccurrenceTests(unittest.TestCase):
    def test_standard_reference_and_direct_span(self):
        self.assertEqual(dialect_reference('‘마을’의 방언'), '마을')
        self.assertEqual(dialect_reference('말과의 포유류.'), '')
        hit = dict(form='말', begin=3, end=4, text='우리 말에 가요.', standard='우리 마을에 가요.', region='강원')
        village = dict(lookup='말', counterpart='마을', group='305077', regions=('강원',))
        garlic = dict(lookup='말', counterpart='마늘', group='305079', regions=('경남',))
        self.assertEqual(paired_links(hit, [village, garlic]), [village])
        self.assertEqual(paired_links(dict(hit, region='전라'), [village]), [])
        self.assertEqual(paired_links(dict(hit, standard='우리 말에 가요. 마을을 지나요.'), [village]), [])

    def test_frequency_uses_only_the_selected_spelling_and_keeps_region_separate(self):
        with sqlite3.connect(':memory:') as db:
            db.execute('CREATE TABLE entries(corpus,unit,form,pos,frequency)')
            db.executemany('INSERT INTO entries VALUES(?,?,?,?,?)', [
                ('aihub', 'morpheme', '말', 'NNG', 50), ('aihub', 'morpheme', '마을', 'NNG', 24),
                ('modu', 'morpheme', '말', 'NNG', 17), ('aihub', 'morpheme', '말', 'VV', 6),
                ('aihub', 'word', '말', 'NNG', 40),
            ])
            counts = frequency_rows(db, {'말'}, 'NNG', ('aihub', 'modu'), {('말', 'NNG'): 9})
        self.assertEqual(list(counts), [('말', 'NNG')])
        self.assertEqual(counts['말', 'NNG'], {'aihub': 50, 'modu': 17, 'regional': 9})


if __name__ == '__main__':
    unittest.main()
