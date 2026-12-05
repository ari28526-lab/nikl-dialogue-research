"""Start the local workbench once and open it. No external access is enabled."""
import json
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

APP=Path(__file__).resolve().parent
ROOT=APP.parents[1]
URL='http://127.0.0.1:8765'

def healthy():
    try:
        with urllib.request.urlopen(URL+'/api/health',timeout=2) as r:
            data=json.load(r)
            return data.get('app')=='variation-review' and not data.get('demo')
    except Exception:return False

def main():
    if not healthy():
        logs=ROOT/'logs/variation_review';logs.mkdir(parents=True,exist_ok=True)
        # Optional host is a hostname only; all commands remain argument arrays.
        cfg=APP/'local_access.json'
        options=json.loads(cfg.read_text(encoding='utf-8')) if cfg.exists() else {}
        args=[sys.executable,str(APP/'server.py')]
        for host in options.get('allowed_hosts',[]):
            if not isinstance(host,str) or any(c in host for c in '/\\\r\n '):raise ValueError('Invalid allowed host')
            args+=['--allowed-host',host]
        with (logs/'server.log').open('ab') as out:
            proc=subprocess.Popen(args,cwd=ROOT,stdout=out,stderr=out,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        for _ in range(30):
            if healthy():break
            if proc.poll() is not None:raise RuntimeError('서버 시작 실패. logs/variation_review/server.log를 확인하세요.')
            time.sleep(.2)
        else:raise RuntimeError('서버 응답을 확인하지 못했습니다. 중복 실행하지 말고 로그를 확인하세요.')
        (logs/'launch.json').write_text(json.dumps(dict(pid=proc.pid,url=URL,executable=sys.executable),ensure_ascii=False,indent=2),encoding='utf-8')
    if '--no-browser' not in sys.argv: webbrowser.open(URL)
    print(URL)

if __name__=='__main__':main()
