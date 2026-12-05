"""Offline preparation primitives. No audio/model loading and no executable batch entry."""
import hashlib
import json
import math
from pathlib import Path
import shutil
import sqlite3
import time

NASAL_CODA = {'p': 'M', 't': 'N', 'k': 'NG'}

def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()

def logsum(values):
    values = list(values)
    top = max(values, default=-math.inf)
    return top if top == -math.inf else top + math.log(sum(math.exp(v-top) for v in values))

def ctc_log_probability(frames, tokens, blank):
    """Exact CTC forward sum; probabilities supplied by caller, never inferred here."""
    if not frames or not tokens or blank in tokens: raise ValueError('empty input or blank target')
    width = len(frames[0])
    if not 0 <= blank < width or any(not 0 <= t < width for t in tokens): raise ValueError('token outside vocabulary')
    for row in frames:
        if len(row) != width or any(not math.isfinite(p) or not 0 <= p <= 1 for p in row) or abs(sum(row)-1) > 1e-6:
            raise ValueError('invalid probability frame')
    sequence = [blank]
    for t in tokens: sequence.extend([t, blank])
    previous = [-math.inf] * len(sequence)
    previous[0] = 0.
    for row in frames:
        current = []
        for i, token in enumerate(sequence):
            paths = [previous[i]]
            if i: paths.append(previous[i-1])
            if i > 1 and token != blank and token != sequence[i-2]: paths.append(previous[i-2])
            current.append(logsum(paths) + (math.log(row[token]) if row[token] else -math.inf))
        previous = current
    return logsum(previous[-2:])

def variant_support(frames, classes, blank):
    """Equal class priors; equal within-class variant priors. Not calibrated accuracy."""
    scores = {}
    for name, variants in classes.items():
        unique = sorted(set(tuple(v) for v in variants))
        if not unique: raise ValueError('empty class')
        lp = logsum(ctc_log_probability(frames, v, blank) for v in unique) - math.log(len(unique))
        # Same region/frame count for ALL classes; length bias must be checked empirically.
        scores[name] = math.exp(lp/len(frames))
    return dict(scores=scores, calibrated_probability=False, outcome=None,
                rule='exp(log(mean_variant_CTC_probability)/frame_count)')

def anchor_location(locations):
    """Rank locations by outside-target anchors ONLY; never by winning target label."""
    if not locations: return dict(region=None, support_score=0., location_margin=0., unique=False)
    ranked = []
    for loc in locations:
        values = loc['outside_anchor_support']
        lo, hi = loc['region']
        if len(values) != 2 or not 0 <= lo < hi or any(not math.isfinite(v) or not 0 <= v <= 1 for v in values):
            raise ValueError('invalid two-sided anchor')
        ranked.append((math.sqrt(values[0]*values[1]), (lo, hi)))
    if len({r for _, r in ranked}) != len(ranked): raise ValueError('duplicate location')
    ranked.sort(reverse=True)
    best, region = ranked[0]
    # Singleton search is not evidence of an exhaustive alternative-location search.
    gap = best-ranked[1][0] if len(ranked) > 1 else 0.
    return dict(region=list(region), support_score=best, location_margin=gap,
                unique=len(ranked) > 1 and gap > 0, calibrated_probability=False)

def prepared_decision_support(location, class_scores, threshold=.6, class_margin=.05):
    """Pure computational rule; used only on synthetic data during preparation."""
    scores = list(class_scores.values())
    if len(scores) < 2 or any(not math.isfinite(s) or not 0 <= s <= 1 for s in scores):
        raise ValueError('at least two valid class scores required')
    ranked = sorted(class_scores.items(), key=lambda kv: kv[1], reverse=True)
    support = min(location['support_score'], ranked[0][1])
    difference = ranked[0][1]-ranked[1][1]
    winner = ranked[0][0]
    usable = (not winner.startswith('unresolved_') and location['unique']
              and location['location_margin'] >= .1 and support >= threshold and difference >= class_margin)
    return dict(support_score=support,class_margin=difference,top_surface_path=winner,
                synthetic_candidate=ranked[0][0] if usable else None, usable=usable)

def surface_variants(kind, left, right, vowel_tail=(), *, resyllabified_onset=None):
    """Instantiate phone templates from already validated model-vocabulary tokens."""
    if kind == 'tense':
        tense={'G':'GG','D':'DD','B':'BB','S':'SS','J':'JJ'}
        if right not in tense:raise ValueError('not a plain tense-pair onset')
        return {'tense':[(left,tense[right])], 'plain':[(left,right)]}
    if kind in ('obs_n','obs_m','obs_l'):
        if left not in NASAL_CODA:raise ValueError('unknown coda place')
        coda_nasal = NASAL_CODA[left]
        if kind=='obs_l':
            if right not in ('L', 'R'):
                raise ValueError('onset mismatches obstruent-liquid environment')
            variants = {'nasal_N':[(coda_nasal,'N')], 'nasal_liquid':[(coda_nasal,'L'),(coda_nasal,'R')], 'stop_N':[(left,'N')], 'baseline':[(left,'L'),(left,'R')]}
            if coda_nasal == 'N':
                variants['unresolved_single_nasal'] = [('N',)]
            return variants
        expected='N' if kind=='obs_n' else 'M'
        if right!=expected:raise ValueError('onset mismatches environment')
        variants = {'nasal':[(coda_nasal,right)],'baseline':[(left,right)]}
        if coda_nasal == right:
            variants['unresolved_single_nasal'] = [(right,)]
        return variants
    if kind in ('n_l','l_n'):
        expected_pair = (left == 'N' and right in ('L', 'R') if kind == 'n_l'
                         else left in ('L', 'R') and right == 'N')
        if not expected_pair:
            raise ValueError('underlying consonant order mismatches environment')
        variants = {'LL':[('L',),('L','L')],'NN':[('N',),('N','N')],
                'baseline':[('N','L'),('N','R')] if kind=='n_l' else [('L','N'),('R','N')]}
        if kind == 'n_l':
            variants['surface_LN'] = [('L','N'),('R','N')]
        return variants
    if kind in ('ni_i','ni_j'):
        if not vowel_tail:raise ValueError('insertion needs retained vowel/glide context')
        tail=tuple(vowel_tail)
        result={'direct_N':[(left,'N')+tail], 'zero_onset':[(left,)+tail]}
        if left in NASAL_CODA:
            result['direct_N'].append((NASAL_CODA[left], 'N') + tail)
        if resyllabified_onset is not None:
            # Only use an onset independently licensed by the lexical/morphological context.
            plain_onset = {'p': 'B', 't': 'D', 'k': 'G'}
            if resyllabified_onset != plain_onset.get(left):
                raise ValueError('unsupported plain resyllabified stop')
            result['zero_onset'].append((resyllabified_onset,) + tail)
        if left == 't':
            result['unresolved_single_nasal'] = [('N',) + tail]
        if left == 'N':
            result['unresolved_single_nasal'] = result.pop('zero_onset')
        result['surface_liquid'] = [(left, liquid) + tail for liquid in ('L', 'R')]
        if left in ('L', 'R'):
            # A single liquid cannot distinguish resyllabification from a merged sequence.
            del result['zero_onset']
            result['unresolved_single_liquid'] = [(liquid,) + tail for liquid in ('L', 'R')]
        return result
    raise ValueError('unknown phenomenon')

def exception_reasons(flags):
    """Unknown acoustic flags are not silently treated as clean."""
    required = ('silence', 'overlap', 'noise', 'truncated', 'channel_problem')
    reasons = [k if flags.get(k) is True else k+'_unchecked' for k in required if flags.get(k) is not False]
    if flags.get('repeated_context') and not flags.get('unique_outside_anchors'): reasons.append('repeated_context_unresolved')
    if flags.get('recovered_audio') and not flags.get('recovery_provenance_verified'): reasons.append('recovery_unverified')
    if flags.get('merged_segment'): reasons.append('region_only_no_forced_point')
    return reasons

def synthetic_missingness_bounds(candidate, eligible, assessed, target):
    """Only synthetic tests call this until execution is authorized. Not confidence intervals."""
    if not 0 <= target <= assessed <= eligible <= candidate: raise ValueError('invalid partition')
    candidate_coverage = assessed / candidate if candidate else None
    eligible_coverage = assessed / eligible if eligible else None
    return dict(coverage=candidate_coverage, assessed_per_candidate=candidate_coverage,
                assessed_per_eligible=eligible_coverage,
                assessed_rate=target/assessed if assessed else None,
                eligible_lower=target/eligible if eligible else None,
                eligible_upper=(target+eligible-assessed)/eligible if eligible else None,
                interpretation='unresolved eligible cases all non-target / all target; not a confidence interval')

class PreparedStore:
    """Transactional offline harness; immutable machine records and append-only human events."""
    def __init__(self, path):
        self.owned=set()
        self.db = sqlite3.connect(path, timeout=2)
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.executescript('''
          CREATE TABLE IF NOT EXISTS jobs(k TEXT PRIMARY KEY, state TEXT, result TEXT, error TEXT);
          CREATE TABLE IF NOT EXISTS human_events(id INTEGER PRIMARY KEY, case_id TEXT, payload TEXT);
          CREATE TRIGGER IF NOT EXISTS no_human_update BEFORE UPDATE ON human_events BEGIN SELECT RAISE(ABORT,'immutable human event'); END;
          CREATE TRIGGER IF NOT EXISTS no_human_delete BEFORE DELETE ON human_events BEGIN SELECT RAISE(ABORT,'immutable human event'); END;
        ''')
    def claim(self, key):
        with self.db:
            cur = self.db.execute("INSERT OR IGNORE INTO jobs VALUES(?,'running',NULL,NULL)", (key,))
        if cur.rowcount==1:self.owned.add(key)
        return cur.rowcount == 1
    def complete(self, key, payload, simulate_failure=False):
        if key not in self.owned:raise RuntimeError('not owned by this store')
        encoded = json.dumps(payload, ensure_ascii=False, allow_nan=False)
        with self.db:
            cur = self.db.execute("UPDATE jobs SET state='complete',result=?,error=NULL WHERE k=? AND state='running'", (encoded,key))
            if cur.rowcount != 1: raise RuntimeError('not owned/running')
            if simulate_failure: raise RuntimeError('synthetic failure before commit')
    def fail(self, key, code):
        if key not in self.owned:raise RuntimeError('not owned by this store')
        with self.db:
            self.db.execute("UPDATE jobs SET state='failed',error=? WHERE k=? AND state='running'", (code,key))
    def recover(self, key, owner_confirmed_stopped=False):
        if not owner_confirmed_stopped: raise RuntimeError('verify stopped owner first')
        with self.db:
            cur = self.db.execute("UPDATE jobs SET state='running',error=NULL WHERE k=? AND state IN ('running','failed')", (key,))
        if cur.rowcount==1:self.owned.add(key)
        return cur.rowcount == 1
    def human(self, case_id, payload):
        with self.db: self.db.execute('INSERT INTO human_events(case_id,payload) VALUES(?,?)', (case_id,json.dumps(payload,ensure_ascii=False)))
    def close(self): self.db.close()

def cache_key(input_sha, audio_sha, model_sha, rules_sha, coordinates, environment):
    return fingerprint(dict(input=input_sha,audio=audio_sha,model=model_sha,rules=rules_sha,
                            coordinates=coordinates,environment=environment))

def check_space(path, floor_bytes, required_bytes=0):
    if shutil.disk_usage(Path(path)).free-required_bytes < floor_bytes:
        raise RuntimeError('insufficient space; do not delete source or checkpoints')
