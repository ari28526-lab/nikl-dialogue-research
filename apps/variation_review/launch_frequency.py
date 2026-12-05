"""Open the local full-frequency review; reuse only the expected service."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time
from urllib.request import urlopen
import webbrowser

APP=Path(__file__).resolve().parent
ROOT=APP.parents[1]
URL='http://127.0.0.1:8774'

def healthy():
    try:
        with urlopen(URL+'/api/health',timeout=1) as response:
            data=json.load(response)
            return data.get('app')=='frequency-review' and data.get('version')=='bareun340_20261105'
    except OSError:return False

def launch(no_browser):
    if not healthy():
        path=ROOT/'logs/variation_review/frequency.log';path.parent.mkdir(parents=True,exist_ok=True)
        with path.open('ab') as log:
            proc=subprocess.Popen([sys.executable,str(APP/'frequency_web.py')],cwd=ROOT,
                                  stdout=log,stderr=log,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        for _ in range(180):
            if healthy():break
            if proc.poll() is not None:raise SystemExit('실행 로그를 확인하세요: '+str(path))
            time.sleep(.3)
        else:raise SystemExit('서버가 준비되지 않았습니다: '+str(path))
    if not no_browser:webbrowser.open(URL)
    print(URL)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--no-browser',action='store_true');launch(p.parse_args().no_browser)
