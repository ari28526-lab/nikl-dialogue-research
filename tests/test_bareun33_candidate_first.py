import copy,sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts/python'))
from bareun33_candidate_first import classify,source_selection

class CandidateFirst(unittest.TestCase):
    def setUp(self):
        self.t=dict(target_id='t',current_anchor={'synthetic':1},eligible=True,candidate_groups=['a','b'])
        self.r=dict(current_anchor={'synthetic':1},selected_group=None,status='candidate_evidence_only_context_hold',
                    local_dictionary_reapplication={'decision':{'status':'context_hold','selected_group':None}})
    def test_candidate_rank_is_not_choice(self):
        self.r['additional_evidence']={'candidate_five':{'candidates':[{'group_id':'a'}]}}
        self.assertEqual(classify(self.t,self.r),'candidate_only_first')
    def test_conflicts_deferred(self):
        for status in ['fresh_local_context_conflict_hold','local_machine_decision_conflict_hold','reapplication_machine_disagreement_hold']:
            self.r['status']=status
            self.assertEqual(classify(self.t,self.r),'deferred_conflicting_evidence')
    def test_prior_choice_not_mistaken_for_candidate_only(self):
        self.r['prior_decision']={'selected_group':'a'}
        self.assertEqual(classify(self.t,self.r),'deferred_existing_choice_evidence')
    def test_inapplicable_fresh_proposal_still_evidence(self):
        self.r['local_dictionary_reapplication']['decision']['selected_group']='b'
        self.assertEqual(classify(self.t,self.r),'deferred_existing_choice_evidence')
    def test_metadata_or_unknown_hold_is_separate(self):
        self.r['local_dictionary_reapplication']['decision']['status']='dictionary_metadata_hold'
        self.assertEqual(classify(self.t,self.r),'deferred_structure_metadata_or_unclassified')
    def test_anchor_and_selected_rejected(self):
        self.r['current_anchor']={}
        with self.assertRaises(ValueError):classify(self.t,self.r)
        self.r['current_anchor']=self.t['current_anchor'];self.r['selected_group']='a'
        with self.assertRaises(ValueError):classify(self.t,self.r)
    def test_mixed_context_selection_preserves_inputs(self):
        t2=copy.deepcopy(self.t);t2['target_id']='u'
        r2=copy.deepcopy(self.r);r2['status']='fresh_local_context_conflict_hold'
        jobs=[dict(request_id='j',target_ids=['t','u'],input_eojeol=25,text='fixture')]
        before=copy.deepcopy(jobs)
        classes,chosen=source_selection([self.t,t2],[self.r,r2],jobs)
        self.assertEqual(chosen,[dict(request_id='j',target_ids=['t'],input_eojeol=25)])
        self.assertEqual(before,jobs)
    def test_duplicate_owner_rejected(self):
        with self.assertRaisesRegex(ValueError,'ownership'):
            source_selection([self.t],[self.r],[dict(request_id='j',target_ids=['t','t'])])

if __name__=='__main__':unittest.main()
