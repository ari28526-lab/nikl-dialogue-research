"""Build and resume a local, bounded occurrence-review queue."""

from argparse import ArgumentParser
from collections import Counter, defaultdict, deque
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
import json


DECISIONS = {'prior_confirmed', 'context_supported', 'proposed_change',
             'hold_context', 'hold_form', 'hold_figurative'}
ASSIGNED = {'prior_confirmed', 'context_supported', 'proposed_change'}


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def encode(value):
    return json.dumps(value, ensure_ascii=False, indent=2) + '\n'


def save(path, value):
    with path.open('x', encoding='utf-8') as stream:
        stream.write(encode(value))


def identity(case):
    source = case['source']
    if case['corpus'] == 'aihub':
        key = (case['corpus'], source['shard'], source['row'], case['utterance_begin'], case['form'])
    else:
        key = (case['corpus'], source['utterance'], case['utterance_begin'], case['form'])
    return sha256(json.dumps(key, ensure_ascii=False).encode()).hexdigest()


def priority(case):
    prior = case['prior']
    context = case['native_context']
    if any(card.get('existing_judgment_id') and card.get('selected_group') for card in prior.get('cards', [])):
        return 0, 'check_prior_human'
    old_group, context_group = prior.get('group_id'), context.get('selected_group')
    earlier = prior.get('earlier_context') or {}
    if (old_group and context_group and old_group != context_group) or context['status'] == 'context_conflict':
        return 1, 'review_conflict'
    if context_group or prior.get('paired_standard_candidates'):
        return 2, 'review_existing_evidence'
    if earlier.get('status') or context.get('proposed_groups'):
        return 3, 'review_ambiguity'
    return 4, 'review_remaining'


def ordered_cases(pools, seen, seen_pool):
    by_priority = defaultdict(lambda: defaultdict(deque))
    for path in pools:
        for case in read(path):
            key = identity(case)
            if key in seen or case['pool_id'] in seen_pool:
                continue
            seen.add(key)
            tier, reason = priority(case)
            by_priority[tier][case['corpus']].append(dict(id=case['pool_id'], occurrence_id=key,
                                                         tier=tier, reason=reason, case=case))
    ordered = []
    for tier in sorted(by_priority):
        lanes = by_priority[tier]
        while any(lanes.values()):
            for corpus in ('seoul', 'modu', 'aihub'):
                if lanes[corpus]:
                    ordered.append(lanes[corpus].popleft())
    return ordered


def init(folder, pools, ledger, hours):
    if hours <= 0:
        raise ValueError('Queue duration must be positive')
    base = read(ledger)
    seen = {row['occurrence_id'] for row in base['cases']}
    seen_pool = {json.loads(row['evidence']).get('case_id') for row in base['cases']}
    ordered = ordered_cases(pools, seen, seen_pool)
    folder.mkdir(parents=True, exist_ok=False)
    (folder/'decisions').mkdir()
    save(folder/'baseline_ledger.json', base)
    now = datetime.now(timezone.utc)
    manifest = dict(started_utc=now.isoformat(), deadline_utc=(now+timedelta(hours=hours)).isoformat(),
                    hours=hours, initial_reviewed=len(base['cases']), eligible_pool_size=len(ordered),
                    corpus_counts=dict(Counter(entry['case']['corpus'] for entry in ordered)))
    save(folder/'queue.json', ordered)
    save(folder/'manifest.json', manifest)
    return manifest


def load_queue(folder):
    queue = read(folder/'queue.json')
    for path in sorted((folder/'extensions').glob('*.json')):
        queue.extend(read(path))
    return queue


def state(folder):
    queue = load_queue(folder)
    manifest = read(folder/'manifest.json')
    receipts = sorted((folder/'decisions').glob('*.json'))
    records = [read(p) for p in receipts]
    finished = {r['id'] for r in records}
    pending = [e for e in queue if e['id'] not in finished]
    expired = datetime.now(timezone.utc) >= datetime.fromisoformat(manifest['deadline_utc'])
    return manifest, pending, records, expired


def extend(folder, pools):
    _, pending, _, expired = state(folder)
    if expired or pending:
        raise ValueError('Refill is allowed only after the queue empties and before the deadline')
    queue = load_queue(folder)
    base = read(folder/'baseline_ledger.json')['cases']
    seen = {e['occurrence_id'] for e in queue} | {e['occurrence_id'] for e in base}
    extra = ordered_cases(pools, seen, set())
    if not extra:
        return dict(added=0, corpus_counts={})
    extensions = folder/'extensions'
    extensions.mkdir(exist_ok=True)
    sequence = len(list(extensions.glob('*.json'))) + 1
    for ordinal, item in enumerate(extra, 1):
        item['id'] = f'R{sequence:03d}{ordinal:04d}'
    path = extensions/f'{sequence:03d}.json'
    temporary = path.with_suffix('.tmp')
    if temporary.exists():
        if read(temporary) != extra:
            raise ValueError('An incomplete refill differs from these candidates')
    else:
        save(temporary, extra)
    temporary.rename(path)
    return dict(added=len(extra), corpus_counts=dict(Counter(e['case']['corpus'] for e in extra)))


def record_window(folder, path):
    _, pending, _, expired = state(folder)
    rows = read(path)
    if not 1 <= len(rows) <= 36 or expired:
        raise ValueError('Review entries are empty, exceed the window, or arrived after the deadline')
    if [r['id'] for r in rows] != [c['id'] for c in pending[:len(rows)]]:
        raise ValueError('Decisions must follow the next queue positions')
    validated = []
    for row, entry in zip(rows, pending, strict=False):
        case = entry['case']
        status, group = row['status'], row.get('group')
        if (status not in DECISIONS or (status in ASSIGNED) != bool(group) or not row.get('reason')
                or (group and group not in case['eligible_dictionary_groups'])):
            raise ValueError(f"Invalid review status or Group ID for {entry['id']}")
        if status == 'prior_confirmed' and not any(c.get('existing_judgment_id') and c.get('selected_group') == group
                                                   for c in case['prior'].get('cards', [])):
            raise ValueError('Prior confirmation is absent on the same occurrence')
        source = case['source']
        evidence = dict(case_id=entry['id'], source=source, reason=row['reason'],
                        earlier_evidence=case['prior'], native_context=case['native_context'],
                        local_response=row.get('local_response'))
        validated.append(dict(id=entry['id'], corpus=case['corpus'], form=case['form'], pos='NNG',
                              occurrence_id=entry['occurrence_id'], region=source.get('region'),
                              dataset=source.get('shard','').split('_',1)[0] or None, status=status,
                              research_group=group, model_group=row.get('model_group'),
                              previous_group=case['prior'].get('group_id'), evidence=encode(evidence),
                              split_candidate=encode(row['split']) if row.get('split') else None))
    for row in validated:
        path=folder/'decisions'/(row['id']+'.json')
        temporary=path.with_suffix('.tmp')
        if temporary.exists():
            if read(temporary) != row:
                raise ValueError('An incomplete receipt differs from this decision')
        else:
            save(temporary,row)
        temporary.rename(path)
    return len(validated)


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument('folder', type=Path)
    subs = cli.add_subparsers(dest='action', required=True)
    seed = subs.add_parser('init')
    seed.add_argument('ledger', type=Path)
    seed.add_argument('pools', type=Path, nargs='+')
    seed.add_argument('--hours', type=float, default=48)
    refill = subs.add_parser('extend')
    refill.add_argument('pools', type=Path, nargs='+')
    nxt = subs.add_parser('next')
    nxt.add_argument('--limit', type=int, choices=range(1,37), default=12)
    nxt.add_argument('--output', type=Path)
    add = subs.add_parser('record')
    add.add_argument('records', type=Path)
    export = subs.add_parser('export')
    export.add_argument('output', type=Path)
    subs.add_parser('status')
    args = cli.parse_args()
    folder = args.folder
    if args.action == 'init':
        print(encode(init(folder,args.pools,args.ledger,args.hours)))
    elif args.action == 'extend':
        print(encode(extend(folder,args.pools)))
    elif args.action == 'record':
        print(record_window(folder,args.records))
    else:
        manifest,pending,records,expired = state(folder)
        if args.action == 'next':
            selected = [] if expired else pending[:args.limit]
            if args.output:
                save(args.output,selected)
            print(encode([{k:entry[k] for k in ('id','tier','reason')} | {k:entry['case'][k] for k in ('corpus','form')}
                          for entry in selected]))
        elif args.action == 'export':
            base = read(folder/'baseline_ledger.json')['cases']
            save(args.output,dict(cases=base+records))
        else:
            print(encode(dict(manifest=manifest,expired=expired,pending=len(pending),new_reviewed=len(records),
                              total_queued=len(pending)+len(records),
                              decisions=dict(Counter(r['status'] for r in records)))))


if __name__ == '__main__':
    main()
