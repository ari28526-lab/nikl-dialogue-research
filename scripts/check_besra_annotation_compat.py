"""Isolated source-level Besra compatibility probe; does not import its UI or models."""
import ast
import bisect
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import types
import sys
from typing import List, Union

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'work/besra_review_20261029/source/besra/besra.py'
OUT = ROOT / 'outputs/reports/besra_review_20261029'


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    names = {'Interval', 'Point', '_normalize_intervals', 'IntervalTier',
             'PointTier', 'TextGrid', '_parse_textgrid', '_serialize_textgrid', '_q'}
    tree = ast.parse(SOURCE.read_text(encoding='utf-8'))
    nodes = [n for n in tree.body if isinstance(n, (ast.ClassDef, ast.FunctionDef)) and n.name in names]
    module = types.ModuleType('besra_isolated_probe')
    sys.modules[module.__name__] = module
    module.__dict__.update(dict(dataclass=dataclass, bisect=bisect, re=re, Path=Path,
                               List=List, Union=Union))
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(SOURCE), 'exec'), module.__dict__)
    B = module
    results = []

    def snapshot(tg):
        return [(type(t).__name__, t.name, t.xmin, t.xmax,
                 [(v.xmin, v.xmax, v.text) if isinstance(t, B.IntervalTier)
                  else (v.time, v.mark) for v in t]) for t in tg]

    tg = B.TextGrid(12.123456789, 14.987654321)
    for name in ['utterance', 'words', 'phones_mfa', 'morphemes', 'pron_reference', 'review']:
        t = tg.add_interval_tier(name, fill=False)
        t.append(tg.xmin, 13.5, '한글 "인용" ㄴ ᄂ ã \\ 경로')
        t.append(13.5, tg.xmax, '')
    tg.add_point_tier('AP/IP').add(13.123456789, '경계 "후보"')
    text = B._serialize_textgrid(tg)
    rt = B._parse_textgrid(text)
    results.append(dict(case='long_textgrid_hangul_quotes_ipa_6tiers_points_precision', passed=snapshot(tg)==snapshot(rt)))
    before = snapshot(rt)
    rt['review'].set_text(0, '사람 교정 후보')
    after = B._parse_textgrid(B._serialize_textgrid(rt))
    results.append(dict(case='single_tier_edit_other_tiers_preserved', passed=[x for x in before if x[1]!='review']==[x for x in snapshot(after) if x[1]!='review']))
    # Valid short TextGrid syntax is not parsed by the current long-format regex parser.
    short = 'File type = "ooTextFile"\nObject class = "TextGrid"\n\n0\n1\n<exists>\n1\n"IntervalTier"\n"words"\n0\n1\n1\n0\n1\n"한글"\n'
    short_rt = B._parse_textgrid(short)
    results.append(dict(case='short_textgrid_supported', passed=len(short_rt)==1,
                        observed_tiers=len(short_rt), observed_xmax=short_rt.xmax))
    quoted = B.TextGrid(0, 1)
    quoted.add_interval_tier('층 "인용"')
    quoted_rt = B._parse_textgrid(B._serialize_textgrid(quoted))
    results.append(dict(case='quoted_tier_name_preserved', passed=quoted.tier_names()==quoted_rt.tier_names(),
                        observed=quoted_rt.tier_names()))
    report = dict(method='AST-isolated upstream classes/functions, no Besra package/UI import',
                  source_sha256=hashlib.sha256(SOURCE.read_bytes()).hexdigest(), results=results,
                  passed=sum(x['passed'] for x in results), total=len(results),
                  limitations=['No GUI, audio playback, acoustic estimation or real corpus validation performed.'])
    (OUT/'COMPATIBILITY.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
