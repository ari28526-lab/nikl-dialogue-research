"""Audit-only recovery; retain the validated B1 auditor and all stored artifacts.

The wrapper changes only progress publication: bounded retries for Windows
sharing/access errors and at most one routine state replacement per 10 seconds.
No conversion, API request, receipt or data rewrite is performed.
"""
import argparse
import json
import os
from pathlib import Path
import time
import uuid

ROOT = Path(__file__).resolve().parents[2]
VALIDATION = ROOT / 'outputs/reports/VALIDATION_bareun33_audit_recovery_20261021.json'


def save_retry(path, value, *, replace=os.replace, sleep=time.sleep,
               delays=(0.1, 0.2, 0.5, 1, 2, 4, 8, 8, 8, 8, 8, 8)):
    """Keep old destination intact until atomic replace; retain temp on failure."""
    path = Path(path)
    temp = path.with_name(path.name + '.recovery-' + uuid.uuid4().hex + '.partial')
    with temp.open('x', encoding='utf-8', newline='\n') as handle:
        json.dump(value, handle, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
        handle.write('\n')
        handle.flush()
        os.fsync(handle.fileno())
    for attempt in range(len(delays) + 1):
        try:
            replace(temp, path)
            return attempt
        except OSError as exc:
            if getattr(exc, 'winerror', None) not in (5, 32, 33) or attempt == len(delays):
                raise
            sleep(delays[attempt])


class ProgressWriter:
    def __init__(self, save=save_retry, monotonic=time.monotonic):
        self.save = save
        self.monotonic = monotonic
        self.last = float('-inf')
        self.last_status = None
        self.retries = 0

    def __call__(self, output, status, counts, **extra):
        import run_bareun33_common_source as runner
        current = self.monotonic()
        if status == self.last_status and current - self.last < 10:
            return
        self.retries += self.save(Path(output) / 'STATE.json', dict(
            status=status, counts=counts, updated_at=runner.now(), pid=os.getpid(),
            api_calls=0, recovery_mode='audit_only_retry_state_v1', **extra))
        self.last, self.last_status = current, status


def preflight():
    import run_bareun33_common_source as runner
    c = runner.c
    root = Path(c.read(ROOT / 'config/bareun33_analysis_20261014.json')['output_root'])
    output = root / 'research_common/production_01'
    validated = c.read(runner.RUN_VALIDATION)
    c.require(runner.code_hashes() == validated['code_sha256'], 'frozen_auditor_changed')
    contract = runner.build_contract(root)
    c.require(c.digest(contract) == validated['contract_sha256'], 'recovery_contract_changed')
    c.require(c.read(output / 'CONTRACT.json') == contract, 'stored_contract_changed')
    final = c.read(output / 'FINAL.json')
    report = c.read(ROOT / 'outputs/reports/STATUS_bareun33_common_stored_audit_running_20261021.json')
    c.require(c.sha(output / 'FINAL.json') == report['final_sha256'], 'stored_final_changed')
    c.require(final['contract_sha256'] == c.digest(contract)
              and len(final['receipts']) == 17396
              and final['counts'] == report['counts'], 'stored_cohort_changed')
    c.require(not (output / 'STOP').exists(), 'stop_preserved')
    import shutil
    c.require(shutil.disk_usage(output).free / 2**30 >= 35, 'space_floor')
    return runner, root, output, contract, final


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute', action='store_true')
    args = parser.parse_args()
    runner, root, output, contract, final = preflight()
    c = runner.c
    if not args.execute:
        with runner.exclusive(output):
            pass
        print(json.dumps(dict(status='passed_audit_only_preflight', sources=17396,
                              contract_sha256=c.digest(contract))))
        return
    validation = c.read(VALIDATION)
    c.require(validation['status'] == 'passed' and validation['wrapper_sha256'] == c.sha(Path(__file__)),
              'recovery_wrapper_validation_required')
    with runner.exclusive(output):
        ap = output / 'AUDIT.json'
        if ap.exists():
            result = c.read(ap)
            c.require(result['status'] == 'passed_common_representation'
                      and result['final_sha256'] == c.sha(output / 'FINAL.json')
                      and result['contract_sha256'] == c.digest(contract), 'existing_audit_binding')
        else:
            progress = ProgressWriter()
            original_state = runner.state
            runner.state = progress
            try:
                progress(output, 'running_common_independent_audit', {}, audited_sources=0,
                         total_sources=len(contract['sources']))
                result = runner.audit(output, root, contract)
                result['recovery_wrapper_sha256'] = c.sha(Path(__file__))
                result['recovery_mode'] = 'same_auditor_full_recheck_retry_state_v1'
                result['state_replace_retries'] = progress.retries
                save_retry(ap, result)
            except Exception as exc:
                save_retry(output / 'STATE.json', dict(status='audit_failed_preserved',
                    counts=final['counts'], error_type=type(exc).__name__, updated_at=runner.now(),
                    pid=os.getpid(), api_calls=0, recovery_mode='audit_only_retry_state_v1'))
                raise
            finally:
                runner.state = original_state
        save_retry(output / 'STATE.json', dict(status='common_representation_complete_frequency_pending',
            counts=result['counts'], updated_at=runner.now(), pid=os.getpid(), api_calls=0,
            audit_sha256=c.sha(ap), stage_B_complete=False, recovery_mode='audit_only_retry_state_v1'))


if __name__ == '__main__':
    main()
