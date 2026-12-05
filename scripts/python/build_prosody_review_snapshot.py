"""Build the private prosody review snapshot and verify it before replacement."""
import hashlib
import os
import posixpath
import subprocess
import sys
import tempfile
import zipfile
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[2]
REVIEW = "outputs/reviews/prosody_review_criteria_20261110"
ARCHIVE = ROOT / REVIEW / "운율탐색_보존본_20261110.zip"
START = "먼저_열기.html"
MANIFEST = "SHA256.txt"
FILES = [
    f"{REVIEW}/{name}" for name in (
        "운율검토_보완기준.html", "탐색기록_다시보기.html", "현상별_운율영역과_경계.html",
        "현상별_첫질문과_파일럿.html", "준비검증.json", "운율검토_부가준비장부.jsonl.gz", "독립검토_결과.md",
    )
] + [
    "reports/주현정 연구 활용 재검토.md", "reports/주현정 연구 활용 재검토.html",
    "work/jun1993_domain_check.pdf", "config/prosody_review_contract.v2.json",
    "config/automatic_realization_execution_policy.json", "config/automatic_realization_factor_contract.draft.json",
    "config/automatic_realization_offline_contract.v1.json", "config/automatic_realization_readiness_protocol.v1.json",
    "scripts/python/automatic_realization_offline.py", "scripts/python/automatic_realization_policy.py",
    "scripts/python/automatic_realization_model_adapter.py", "tests/test_automatic_realization_offline.py",
    "scripts/python/build_prosody_review_snapshot.py",
    "outputs/reviews/automatic_realization_preparation_20261110/review_and_export_schema.json",
]


class LinkIndex(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.anchors = set()

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if values.get("id"):
            self.anchors.add(values["id"])
        if tag == "a" and values.get("href"):
            self.links.append(values["href"])


def missing_links(payloads):
    pages = {}
    for name, data in payloads.items():
        if name.endswith(".html"):
            page = LinkIndex()
            page.feed(data.decode("utf-8-sig"))
            pages[name] = page
    missing = set()
    for name, page in pages.items():
        for href in page.links:
            url = urlsplit(href)
            path = unquote(url.path)
            if url.scheme == "file":
                missing.add((name, posixpath.basename(path), "원 작업 PC의 문헌 파일"))
                continue
            if url.scheme or url.netloc:
                continue
            target = posixpath.normpath(posixpath.join(posixpath.dirname(name), path)) if path else name
            if target not in payloads:
                reason = "연구자 소장 문헌" if target.lower().endswith(".pdf") else "원 프로젝트 자료"
                missing.add((name, target, reason))
            elif url.fragment and target in pages and unquote(url.fragment) not in pages[target].anchors:
                raise ValueError(f"Missing section in included page: {name} -> {href}")
    return sorted(missing)


def start_page(omissions):
    rows = "".join(
        f"<tr><td>{escape(posixpath.basename(page))}</td><td>{escape(target)}</td><td>{escape(reason)}</td></tr>"
        for page, target, reason in omissions
    )
    return f"""<!doctype html><html lang="ko"><meta charset="utf-8"><title>운율 연구 독립 검토</title>
<style>body{{max-width:58rem;margin:3rem auto;padding:0 1rem;font:17px/1.65 system-ui}}
td,th{{padding:.5rem;text-align:left;border-bottom:1px solid #ccc;overflow-wrap:anywhere}}</style>
<h1>운율 연구 독립 검토</h1><p>압축을 모두 푼 뒤 <a href="{REVIEW}/독립검토_결과.md">독립 검토 결과</a>,
<a href="{REVIEW}/탐색기록_다시보기.html">탐색 기록</a>, <a href="{REVIEW}/현상별_첫질문과_파일럿.html">파일럿 판정표</a> 순서로 연다.</p>
<h2>합성 시험 재현</h2><p>압축을 푼 최상위 폴더에서 Python 3.10 이상으로 아래 명령을 실행한다. 시험은 임시 합성 입력을 사용한다.</p>
<pre>python -I tests/test_automatic_realization_offline.py</pre>
<p>동봉된 <a href="{MANIFEST}">SHA-256 목록</a>은 이 보존본의 파일 버전을 식별한다. 준비검증.json은 작성 당시의 검증 기록이다.</p>
<h2>별도로 열어야 하는 자료</h2><p>아래 표는 수록 HTML이 가리키는 외부 소장 파일과 프로젝트 자료다. 같은 문서에서 한 파일의 여러 쪽을 인용하면 한 줄로 표시한다. 웹 출처는 각 검토 문서의 링크를 이용한다.</p>
<table><tr><th>인용 문서</th><th>자료</th><th>위치</th></tr>{rows}</table></html>""".encode("utf-8")


def main():
    payloads = {name: (ROOT / name).read_bytes() for name in FILES}
    omissions = missing_links(payloads)
    payloads[START] = start_page(omissions)
    manifest = "".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in payloads.items())
    payloads[MANIFEST] = manifest.encode("utf-8")
    if missing_links(payloads) != omissions:
        raise ValueError("The entry page introduced a missing link")
    with tempfile.TemporaryDirectory(dir=ARCHIVE.parent) as temporary:
        candidate = Path(temporary) / "candidate.zip"
        with zipfile.ZipFile(candidate, "w", zipfile.ZIP_DEFLATED) as bundle:
            for name, data in payloads.items():
                bundle.writestr(name, data)
        extracted = Path(temporary) / "extracted"
        with zipfile.ZipFile(candidate) as bundle:
            if bundle.testzip() or set(bundle.namelist()) != set(payloads):
                raise ValueError("Invalid archive")
            bundle.extractall(extracted)
        for row in (extracted / MANIFEST).read_text("utf-8").splitlines():
            digest, name = row.split("  ", 1)
            copy = (extracted / name).read_bytes()
            if hashlib.sha256(copy).hexdigest() != digest or copy != payloads[name]:
                raise ValueError(f"File differs: {name}")
        subprocess.run([sys.executable, "-I", "tests/test_automatic_realization_offline.py"], cwd=extracted, check=True)
        os.replace(candidate, ARCHIVE)
    print(f"{len(payloads) - 1} file digests verified. {len(omissions)} external local references listed.")


if __name__ == "__main__":
    main()
