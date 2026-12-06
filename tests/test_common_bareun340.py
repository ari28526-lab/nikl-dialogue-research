from collections import Counter
from pathlib import Path
import sys
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts/python'))
from build_common_bareun340 import count, project


class CommonBareun340Tests(unittest.TestCase):
    def test_seoul_native_override_and_machine_group_are_preserved(self):
        native = dict(original_label='가@@', text='가', reason='recorded_source_rule', source_word_spans=[])
        utterance = dict(utterance_id='synthetic', turn_order=1, original={'text':'가@@'}, analysis={
            'text_override':native, 'status':'response_saved', 'morphemes':[
                {'morph':'가','pos':'VV','request_id':'req','sentence_index':0,'token_index':0,
                 'token_text':'가','token_begin_in_utterance':0,'token_end_in_utterance':1,
                 'morph_begin_utf32':0,'morph_length_utf32':1,'morph_index':0,
                 'urimal_target_id':57,'sense_no':1},
            ]})
        record=project('seoul',utterance,{('가','VV'):1},{'57':'99'})
        self.assertEqual(record['original']['text'],'가@@')
        self.assertEqual(record['input'],'가')
        self.assertEqual(record['text_override'], native)
        main, groups = Counter(), Counter()
        count(record, main, groups)
        self.assertEqual(main['surface_eojeol','가','',False],1)
        self.assertEqual(groups['morpheme','가','VV','99'],1)
        self.assertEqual(groups['word','가다','VV','99'],1)

    def test_missing_analysis_still_has_original_without_analysis_eojeol(self):
        utterance=dict(utterance_id='synthetic',turn_order=1,original={'form':'여기'},
                       analysis={'status':'no_analysis_record','morphemes':[]})
        record=project('modu',utterance,{}, {})
        self.assertEqual(record['original']['form'],'여기')
        main, groups = Counter(), Counter()
        count(record,main,groups)
        self.assertFalse(main or groups)


if __name__ == '__main__':
    unittest.main()
