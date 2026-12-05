"""Isolate the speed pilot and always relaunch the unchanged supervisor afterward."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / 'outputs/reports/aihub_speed_20261120'
PYTHON = ROOT / 'work/baropy/.venv/Scripts/python.exe'
POWERSHELL = 'powershell.exe'
CHECK = r'''
$ErrorActionPreference='Stop'
$targets = @(Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -in @(22792,18836,22796,29280,25820) })
if ($targets.Count -ne 5) { throw 'Observed process set changed; inspect before stopping' }
foreach ($p in $targets) {
  if ($p.ProcessId -in @(22792,18836) -and ($p.Name -ne 'python.exe' -or $p.CommandLine -notmatch 'watch_aihub_local_full.py')) { throw 'Supervisor identity changed' }
  if ($p.ProcessId -in @(22796,29280) -and ($p.Name -ne 'python.exe' -or $p.CommandLine -notmatch 'run_aihub_local_full.py')) { throw 'Worker identity changed' }
  if ($p.ProcessId -eq 25820 -and ($p.Name -ne 'bareun.exe' -or $p.ParentProcessId -ne 29280)) { throw 'Engine ownership changed' }
}
'''

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    REPORT.mkdir(parents=True, exist_ok=True)
    subprocess.run([POWERSHELL, '-NoProfile', '-Command', CHECK], check=True)
    if args.dry_run:
        print('Process identities verified; no processes stopped')
        return
    record = dict(started_at=datetime.now().isoformat(), status='pilot_starting', production_code_changed=False)
    status = REPORT / 'control.json'
    status.write_text(json.dumps(record, indent=2), encoding='utf8')
    try:
        stop = CHECK + '\nforeach ($taskPid in @(18836,22792,29280,22796,25820)) { Stop-Process -Id $taskPid -ErrorAction SilentlyContinue }'
        subprocess.run([POWERSHELL, '-NoProfile', '-Command', stop], check=True)
        subprocess.run([str(PYTHON), '-X', 'utf8', str(ROOT / 'scripts/python/check_aihub_boundary_20261120.py'), 'before'], check=True)
        with (ROOT / 'logs/aihub_concurrency_pilot_20261120.out.log').open('w', encoding='utf8') as out, (ROOT / 'logs/aihub_concurrency_pilot_20261120.err.log').open('w', encoding='utf8') as err:
            child = subprocess.Popen([str(PYTHON), '-u', '-X', 'utf8', str(ROOT / 'scripts/python/benchmark_aihub_concurrency_20261120.py')], cwd=ROOT, stdout=out, stderr=err, creationflags=subprocess.CREATE_NO_WINDOW)
            record['pilot_pid'] = child.pid
            record['status'] = 'isolated_pilot_running'
            status.write_text(json.dumps(record, indent=2), encoding='utf8')
            try:
                record['pilot_exit_code'] = child.wait(timeout=1800)
            except subprocess.TimeoutExpired:
                subprocess.run(['taskkill', '/PID', str(child.pid), '/T', '/F'], check=False, capture_output=True)
                record['pilot_exit_code'] = 'timeout'
    finally:
        with (ROOT / 'logs/aihub_concurrency_resume_20261120.out.log').open('a', encoding='utf8') as out, (ROOT / 'logs/aihub_concurrency_resume_20261120.err.log').open('a', encoding='utf8') as err:
            resumed = subprocess.Popen([str(PYTHON), '-u', '-X', 'utf8', str(ROOT / 'scripts/python/watch_aihub_local_full.py')], cwd=ROOT, stdout=out, stderr=err, creationflags=subprocess.CREATE_NO_WINDOW)
        record.update(status='unchanged_supervisor_relaunched', resumed_supervisor_pid=resumed.pid, resumed_at=datetime.now().isoformat())
        status.write_text(json.dumps(record, indent=2), encoding='utf8')
        print(json.dumps(record), flush=True)

if __name__ == '__main__':
    main()
