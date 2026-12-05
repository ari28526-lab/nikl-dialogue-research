from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts/python'))
from observe_bareun32_copy_rate import estimate


class RateTests(unittest.TestCase):
    def test_window_rate_and_remaining_scope(self):
        result=estimate(dict(time=100,copied=10),dict(time=1900,copied=9010),18010)
        self.assertEqual(result['files_per_second'],5)
        self.assertEqual(result['remaining_files'],9000)
        self.assertTrue(result['projection_assumes_unchanged_file_size_and_metadata_mix'])

    def test_stale_or_reset_counter_does_not_invent_speed(self):
        self.assertIsNone(estimate(dict(time=10,copied=100),dict(time=10,copied=100),500))
        self.assertIsNone(estimate(dict(time=10,copied=100),dict(time=20,copied=90),500))


if __name__=='__main__':unittest.main()
