"""Separate local Bareun entry point; never modifies legacy analysis outputs."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import importlib.metadata
import json
import os
from pathlib import Path
import sys
import time

from preflight_bareun_wsd_environment import load_api_key

ROOT = Path(__file__).resolve().parents[2]


def create_analyzer():
    """Reuse the external key store; the caller must close/use a with block."""
    import baropy
    paths = json.loads((ROOT / "config/paths.json").read_text(encoding="utf-8-sig"))
    secret_dir = Path(os.path.expandvars(paths["secrets_bareun"]))
    key, _ = load_api_key({"candidate_files": [
        str(secret_dir / "bareun.env"), str(secret_dir / "bareun_api.txt")
    ]})
    if not key:
        raise RuntimeError("BAREUN_API_KEY 또는 기존 외부 키 파일을 확인하세요.")
    cfg = json.loads((ROOT / "config/baropy_local.json").read_text(encoding="utf-8"))
    cache = Path(os.environ["LOCALAPPDATA"]) / cfg["cache_subdir"]
    return baropy.Bareun(api_key=key, background=False, threads=cfg["threads"],
                        cache_dir=cache, model_catalog_url=cfg["model_catalog_url"])


def serialize(result):
    return {
        "sentences": [{"tokens": [
            {"text": t.text, "morphemes": [
                {"text": m.text, "tag": m.tag} for m in t.morphemes
            ]} for t in s.tokens
        ]} for s in result.sentences],
        "nouns": result.morphemes.nouns().texts(),
        "morpheme_count": result.stats().morpheme_count,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--text", action="append", help="반복 지정 시 문장 목록 분석")
    source.add_argument("--input", type=Path, help="UTF-8 텍스트 파일 전체를 분석")
    parser.add_argument("--output", type=Path, help="새 JSON 파일만 허용")
    parser.add_argument("--smoke", action="store_true", help="합성 문장 반복·목록·어절 분석 확인")
    args = parser.parse_args()
    if args.smoke and (args.text or args.input):
        parser.error("--smoke는 입력 옵션과 함께 쓰지 않습니다.")
    if args.output and args.output.exists():
        parser.error("기존 결과를 덮어쓰지 않습니다. 새 출력 경로를 지정하세요.")
    text = (args.input.read_text(encoding="utf-8-sig") if args.input else
            args.text or ["나는 어제 도서관에서 빌린 책을 읽었다."])
    started = time.perf_counter()
    with create_analyzer() as analyzer:
        result = analyzer.analyze(text, sense=False)
        data = serialize(result)
        first_seconds = time.perf_counter() - started
        checks = {}
        if args.smoke:
            warm = time.perf_counter()
            repeat = serialize(analyzer.analyze(text, sense=False))
            checks["repeat_seconds"] = round(time.perf_counter() - warm, 3)
            checks["repeat_identical"] = repeat == data
            checks["expected_nouns"] = data["nouns"] == ["어제", "도서관", "책"]
            batch = analyzer.analyze(["하늘이 맑다.", "책을 읽는다."], sense=False)
            checks["batch_two_sentences"] = len(batch.sentences) == 2
            tokenized = analyzer.tokenize("나는 책을 읽었다.")
            checks["tokenize_nonempty"] = len(tokenized) > 0
            checks["count_consistent"] = data["morpheme_count"] == sum(
                len(t["morphemes"]) for s in data["sentences"] for t in s["tokens"])
            if not all(v for k, v in checks.items() if k != "repeat_seconds"):
                raise RuntimeError("Smoke validation failed")
    if args.smoke:
        checks["closed_after_context"] = not analyzer.is_loaded
        if not checks["closed_after_context"]:
            raise RuntimeError("Local server did not close")
    payload = {"schema": "baropy_local.v1", "backend": "baropy_local",
               "model": json.loads((ROOT / "config/baropy_local.json").read_text())["model"],
               "package_version": importlib.metadata.version("bareun-baropy"),
               "created_at": datetime.now(timezone.utc).isoformat(),
               "sense": False, "first_seconds": round(first_seconds, 3),
               "checks": checks, "analysis": data}
    rendered = json.dumps(payload, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as handle:
            handle.write(rendered + "\n")
        print("Saved local analysis JSON.")
    else:
        print(rendered)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Library exceptions may contain request details; never echo keys/logs.
        print(f"Local analysis failed ({type(exc).__name__}); check installation, key and cache.", file=sys.stderr)
        sys.exit(1)
