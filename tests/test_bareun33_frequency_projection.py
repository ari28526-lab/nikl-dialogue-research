import json
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts/python'))
import bareun33_frequency_projection as p


def case(corpus='modu',raw='  연구  '):
    metadata={'input_and_response':{'form':raw.strip(),'response_begin_utf32':10}} if corpus=='modu' else {}
    ctx=dict(corpus=corpus,source_file='synthetic',utterance_id='u',raw_text=raw,
             analysis_metadata_json=json.dumps(metadata))
    row=dict(corpus=corpus,source_file='synthetic',utterance_id='u',token_key_json='[0]',
             native_morphology_json=json.dumps({'token_surface':'연구','token_text':'연구'}),
             token_begin_native=0,token_end_native=2,
             lemma='연구',pos_raw='NNG',machine_group='1',morph_index=0)
    return ctx,[row]


class ProjectionTests(unittest.TestCase):
    def test_response_offset_and_original_edges(self):
        ctx,rows=case();v=p.project(ctx,rows);t=v['tokens'][0]
        self.assertEqual((t['start'],t['end'],t['original_start'],t['original_end']),(0,2,2,4))
    def test_no_guess_when_unconverted_response_offset(self):
        ctx,rows=case();rows[0]['token_begin_native']=10;rows[0]['token_end_native']=12
        self.assertEqual(p.project(ctx,rows)['coordinate_holds'],1)
    def test_mask_preserves_laugh_speech_coordinates(self):
        ctx,rows=case('seoul','<LAUGH-연구>');rows[0].update(token_begin_native=7,token_end_native=9)
        v=p.project(ctx,rows);self.assertEqual(v['form'],'       연구 ')
        self.assertEqual(v['tokens'][0]['original_start'],7)
    def test_override_does_not_invent_original_span(self):
        ctx,rows=case('seoul','<UNKNOWN>')
        ctx['analysis_metadata_json']=json.dumps({'text_override':{'text':'연구','original_label':'<UNKNOWN>'}})
        v=p.project(ctx,rows);self.assertEqual(v['coordinate_holds'],0);self.assertEqual(v['original_span_holds'],1)
    def test_text_change_rejected(self):
        ctx,rows=case();ctx['raw_text']='바뀜'
        with self.assertRaisesRegex(ValueError,'analysis_text_changed'):p.project(ctx,rows)
    def test_duplicate_morph_rejected(self):
        ctx,rows=case()
        with self.assertRaisesRegex(ValueError,'duplicate_morph_index'):p.project(ctx,rows*2)
    def test_three_units_and_unknown_split_reconcile(self):
        ctx,rows=case();rows[0]['machine_group']=None
        freq,counts=p.summarize([ctx],rows)
        self.assertEqual([counts[x+':events'] for x in ('morpheme','word','eojeol')],[1,1,1])
        self.assertEqual(sum(n for k,n in freq.items() if k[0]=='morpheme' and k[3]=='?'),1)
    def test_unaligned_token_is_counted_but_eojeol_held(self):
        ctx,rows=case();rows[0]['token_end_native']=99
        freq,counts=p.summarize([ctx],rows)
        self.assertEqual(counts['morphemes'],1)
        self.assertEqual(sum(n for k,n in freq.items() if k[0]=='eojeol' and k[1]=='collapsed' and k[4]=='analysis_join_hold'),1)


if __name__=='__main__':unittest.main()
