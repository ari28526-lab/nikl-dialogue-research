"""Serve the full release frequency index and selected review pages on loopback."""
import argparse
import json
import html
import os
from pathlib import Path
import re
import secrets
import threading
from http.server import ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from frequency_service import Service,PAGE
from frequency_index import BASE,ROOT
from server import handler,Problem,STATIC
import portable

APP=Path(__file__).resolve().parent
MANUAL=ROOT/'docs/WORKFLOW_frequency_review_web.md'
PROMPT=ROOT/'docs/PROMPT_prosody_seoul_modu.md'
PATTERN=r'/b/(seoul|modu)/(\d+)/(\d+)/'
def key(path):
    m=re.fullmatch(PATTERN,path)
    if not m:raise Problem(400,'검토 범위가 올바르지 않습니다.')
    return int(m[2]),m[1],int(m[3])

def manual_page():
    body=[]
    for line in MANUAL.read_text(encoding='utf8').splitlines():
        if not line:continue
        tag='h1' if line.startswith('# ') else 'h2' if line.startswith('## ') else 'p'
        body.append(f'<{tag}>'+html.escape(line.lstrip('# '))+f'</{tag}>')
    return ('<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>빈도 검토 사용 설명서</title><link rel="stylesheet" href="/frequency.css">'
            '<header><strong>검토 사용 설명서</strong><a href="/">전체 빈도표</a></header><main class="manual">'+''.join(body)+'</main></html>').encode()

def create(service,port):
    session=secrets.token_urlsafe(32)
    local=threading.local()
    class Proxy:
        def __getattr__(self,name):return getattr(local.store,name)
    class Web(handler(Proxy(),[f'127.0.0.1:{port}',f'localhost:{port}'],session)):
        def send_file(self,body,mime,attachment=None):
            self.send_response(200);self.headers_out(mime)
            if attachment:self.send_header('Content-Disposition','attachment; filename="'+attachment+'"')
            self.send_header('Set-Cookie',f'review_session={session}; HttpOnly; SameSite=Strict; Path=/')
            self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
        def error(self,exc):
            return self.reply(dict(error=exc.message if isinstance(exc,Problem) else str(exc)),exc.code if isinstance(exc,Problem) else 400)
        def do_GET(self):
            try:
                self.check()
                u=urlparse(self.path);p=u.path;q={k:v[0] for k,v in parse_qs(u.query).items()}
                if p=='/api/health':return self.reply(dict(app='frequency-review',version=service.version))
                if p=='/api/terms':return self.reply(service.browse(q))
                if p=='/api/tally':
                    term,corpus,_=key(q['page']);return self.reply(service.tally(term,corpus))
                files={'/':(APP/'frequency.html','text/html'),'/frequency.js':(APP/'frequency.js','text/javascript'),
                       '/frequency.css':(APP/'frequency.css','text/css'),'/manual':(MANUAL,'text/plain'),'/prosody':(PROMPT,'text/plain')}
                if p=='/manual':return self.send_file(manual_page(),'text/html; charset=utf-8')
                if p in files:
                    path,mime=files[p];return self.send_file(path.read_bytes(),mime+'; charset=utf-8')
                match=re.match(PATTERN,p)
                if match:
                    prefix=match[0];term,c,start=key(prefix)
                    with service.lock:local.store=service.page(term,c,start)
                    rest=p[len(prefix):]
                    if rest=='portable':
                        with service.lock:
                            packet=portable.make_packet(local.store);pid=packet['packet_id']
                            folder=service.base/'packets';folder.mkdir(exist_ok=True)
                            out=folder/(pid+'.json')
                            if not out.exists():
                                tmp=out.with_suffix('.tmp');tmp.write_text(json.dumps(dict(route=prefix,packet=packet),ensure_ascii=False),encoding='utf8');os.replace(tmp,out)
                        return self.send_file(portable.render(packet).encode(),'text/html; charset=utf-8','review-'+pid[:12]+'.html')
                    if not rest:
                        total=service.positions(term,c)[0][c]
                        html=(STATIC/'index.html').read_text('utf8')
                        bar='<nav class="batch-nav"><a href="/">전체 빈도표</a> · <a href="portable" download>다른 PC용 검토 HTML 저장</a> · <a href="/manual" target="_blank">사용 설명서</a>'
                        if start:bar+=f' · <a href="../{start-PAGE}/">이전 묶음</a>'
                        if start+PAGE<total:bar+=f' · <a href="../{start+PAGE}/">다음 묶음</a>'
                        html=html.replace('<body>','<body>'+bar+'</nav>')
                        return self.send_file(html.encode(),'text/html; charset=utf-8')
                    if not rest.startswith('api/'):raise Problem(404,'페이지가 없습니다.')
                    self.path='/'+rest
                elif p not in ('/app.js','/style.css','/icon.svg','/manifest.webmanifest'):
                    raise Problem(404,'페이지가 없습니다.')
                super().do_GET()
            except (ValueError,KeyError,Problem,OSError) as exc:self.error(exc)
        def do_POST(self):
            try:
                self.check(True)
                if self.path=='/api/import':
                    n=int(self.headers.get('Content-Length',0))
                    if not 0<n<=32*1024*1024:raise Problem(413,'파일 크기 오류')
                    bundle=json.loads(self.rfile.read(n));pid=bundle.get('packet_id','')
                    if not re.fullmatch('[a-f0-9]{64}',pid):raise ValueError('답변 파일의 묶음 번호를 확인하세요.')
                    path=service.base/'packets'/(pid+'.json')
                    if not path.is_file():raise ValueError('이 주 PC에서 발급한 빈도 검토 HTML의 답변이 필요합니다.')
                    saved=json.loads(path.read_text('utf8'));store=service.page(*key(saved['route']))
                    with service.lock:return self.reply(portable.import_responses(store,saved['packet'],bundle))
                m=re.match(PATTERN,self.path)
                if not m:raise Problem(404,'저장 경로가 없습니다.')
                with service.lock:local.store=service.page(*key(m[0]))
                self.path='/'+self.path[m.end():]
                super().do_POST()
            except (Problem,ValueError,KeyError,OSError,TypeError) as exc:self.error(exc)
    return ThreadingHTTPServer(('127.0.0.1',port),Web)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=8774)
    parser.add_argument('--state-dir',type=Path,default=BASE)
    a=parser.parse_args();create(Service(a.state_dir),a.port).serve_forever()
