"""Pure ordering policy; never changes contexts, eligibility or semantic labels."""
from collections import Counter
from fractions import Fraction

CONFLICTS = {'fresh_local_context_conflict_hold','fresh_local_machine_disagreement_hold'}


def frequency_band(counts, coverage=Fraction(4,5)):
    """Include all frequency ties at the cumulative-coverage boundary."""
    if not 0 < coverage <= 1:
        raise ValueError('coverage_out_of_range')
    if not counts:
        return set()
    if any(not isinstance(n,int) or n <= 0 for n in counts.values()):
        raise ValueError('invalid_frequency')
    total=sum(counts.values()); cumulative=0; threshold=0
    for count in sorted(counts.values(),reverse=True):
        cumulative+=count;threshold=count
        if cumulative >= total*coverage:
            break
    return {key for key,count in counts.items() if count >= threshold}


def rank_jobs(jobs,targets,statuses,coverage=Fraction(4,5)):
    """Small-scope reference implementation; full census must use bounded storage.

    Frequency denominator is eligible primary target occurrences, grouped by
    lemma and POS. 80% coverage is an ordering band, not a scope exclusion.
    Mixed contexts retain every target and inherit their highest priority.
    """
    byid={t['target_id']:t for t in targets}
    if len(byid) != len(targets) or len({j['request_id'] for j in jobs}) != len(jobs):
        raise ValueError('duplicate_identity')
    owners=[tid for job in jobs for tid in job['target_ids']]
    if len(owners) != len(set(owners)) or set(owners) != set(byid):
        raise ValueError('target_ownership_or_scope')
    if set(statuses) != set(byid):
        raise ValueError('missing_status')
    counts=Counter((t['lemma'],t['pos']) for t in targets if t['priority']=='primary')
    high=frequency_band(counts,coverage)
    def key(target):
        lexeme=(target['lemma'],target['pos'])
        if target['priority'] == 'dialect_later':
            tier=3
        elif target['priority'] != 'primary':
            raise ValueError('unknown_target_priority')
        elif lexeme in high:
            tier=0 if statuses[target['target_id']] in CONFLICTS else 1
        else:
            tier=2
        return tier,-counts.get(lexeme,0),0 if statuses[target['target_id']] in CONFLICTS else 1
    ranked=[]
    for job in jobs:
        if not job['target_ids']:
            raise ValueError('empty_job')
        best=min(key(byid[tid]) for tid in job['target_ids'])
        ranked.append(dict(request_id=job['request_id'],sort_key=[*best,job['request_id']],tier=best[0]))
    ranked.sort(key=lambda item:item['sort_key'])
    return dict(order=ranked,target_count=len(targets),job_count=len(jobs),
        frequency_denominator=sum(counts.values()),high_frequency_types=len(high),
        coverage_threshold=str(coverage),scope_changed=False,contexts_changed=False,
        semantic_labels_changed=False)
