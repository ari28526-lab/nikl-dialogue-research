"""Bounded implementation checks; no real annotations or outcomes are generated."""
from datetime import datetime, timezone, timedelta
import json
import os
from pathlib import Path
import py_compile
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'outputs/reviews/variation_research_foundation_revised_20261111'
def main():
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, default=OUT)
    args=parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=True)
    if (args.output/'code_verification.json').exists():
        raise FileExistsError('Choose a fresh validation output directory')
    node = Path(os.environ['USERPROFILE']) / '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node.exe'
    for name in ['variation_foundation.py','verify_variation_foundation.py']:
        py_compile.compile(str(ROOT/'scripts/python'/name), doraise=True)
    checks=[]
    for command in [[sys.executable,'-m','unittest','discover','-s','tests','-p','test_variation_foundation.py'],
                 [sys.executable,'-O','-m','unittest','discover','-s','tests','-p','test_variation_foundation.py'],
                 [str(node),'tests/test_variation_foundation.cjs']]:
        p=subprocess.run(command,cwd=ROOT,capture_output=True,encoding='utf8',errors='replace')
        checks.append(dict(command=command[1:],exit_code=p.returncode,stdout=p.stdout,stderr=p.stderr))
    result=dict(status='passed' if all(c['exit_code']==0 for c in checks) else 'failed',
                recorded_at=datetime.now(timezone(timedelta(hours=9))).isoformat(),python_compile='passed',checks=checks,
                synthetic_review_events_only=True,realization_inference=False,original_judgments_modified=False)
    (args.output/'code_verification.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),'utf8')
    print(result['status'])
    if result['status']!='passed':raise SystemExit(1)
if __name__=='__main__':main()
