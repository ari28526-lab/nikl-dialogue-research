"""Classify audited eligible residuals without changing any semantic layer."""


def classify(target, row):
    if target['current_anchor'] != row['current_anchor']:
        raise ValueError('target_anchor_mismatch')
    if row.get('selected_group') is not None:
        raise ValueError('eligible_target_already_selected')
    if not target.get('eligible') or len(target['candidate_groups']) < 2:
        raise ValueError('eligible_multiple_groups_required')
    local = row.get('local_dictionary_reapplication', {})
    decision = local.get('decision', {})
    sejong = row.get('sejong_reapplication', {})
    prior = row.get('prior_decision') or {}
    extra = row.get('additional_evidence', {}).get('sejong_decision', {})
    statuses = [row.get('status',''), decision.get('status',''),
                sejong.get('status',''), prior.get('status',''), prior.get('state','')]
    if row.get('conflicting_groups') or any('conflict' in s or 'disagreement' in s for s in statuses):
        return 'deferred_conflicting_evidence'
    choices = [row.get('selected_before_reapplication'), row.get('selected_before_context_reapplication'),
               prior.get('selected_group'), extra.get('selected_group'),
               sejong.get('selected_group'), decision.get('selected_group')]
    if any(g is not None for g in choices):
        return 'deferred_existing_choice_evidence'
    if decision.get('status') not in {'context_hold', 'dialogue_function_proposal'}:
        return 'deferred_structure_metadata_or_unclassified'
    return 'candidate_only_first'


def source_selection(targets, rows, jobs):
    # The caller supplies only rows aligned to eligible targets, in the same order.
    if len(targets) != len(rows):
        raise ValueError('target_row_count')
    classes = {t['target_id']: classify(t,r) for t,r in zip(targets,rows,strict=True)}
    owners=[tid for j in jobs for tid in j['target_ids']]
    if len(classes)!=len(targets) or len(set(owners))!=len(owners) or set(owners)!=set(classes):
        raise ValueError('target_ownership')
    chosen=[]
    for j in jobs:
        ids=[tid for tid in j['target_ids'] if classes[tid]=='candidate_only_first']
        if ids:
            chosen.append(dict(request_id=j['request_id'],target_ids=ids,input_eojeol=j['input_eojeol']))
    return classes,chosen
