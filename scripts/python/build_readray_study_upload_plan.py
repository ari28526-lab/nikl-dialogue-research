"""Compare named PDF copies and keep an auditable, non-destructive import plan."""
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'work/pdf_tools'))
import fitz

OUT = ROOT / 'outputs/readray_morphophonology_20261101'
rows = json.loads((OUT / 'upload_candidates.json').read_text(encoding='utf-8'))
selected = [dict(r) for r in rows if r['selection'] == 'candidate']
groups = defaultdict(list)
for row in selected:
    key = re.sub(r'[_ -]*ocr(?=\.|[_ -]|$)', '', row['name'], flags=re.I).lower()
    groups[key].append(row)

comparisons = []
for group in groups.values():
    if len(group) < 2:
        continue
    group.sort(key=lambda r: ('ocr' not in r['name'].lower(), len(r['relative_path'])))
    representative = group[0]
    for other in group[1:]:
        record = {'representative': representative['relative_path'], 'other': other['relative_path']}
        with fitz.open(ROOT / representative['relative_path']) as a, fitz.open(ROOT / other['relative_path']) as b:
            record['pages'] = [len(a), len(b)]
            differences = []
            if len(a) == len(b):
                for page in sorted({0, len(a)//2, len(a)-1}):
                    pa = a[page].get_pixmap(matrix=fitz.Matrix(.2, .2), colorspace=fitz.csGRAY, alpha=False)
                    pb = b[page].get_pixmap(matrix=fitz.Matrix(.2, .2), colorspace=fitz.csGRAY, alpha=False)
                    if (pa.width, pa.height) != (pb.width, pb.height):
                        differences.append(255.)
                    else:
                        differences.append(sum(abs(x-y) for x,y in zip(pa.samples,pb.samples))/len(pa.samples))
            record['sample_page_mean_pixel_differences'] = differences
            record['same_study_copy_supported'] = bool(differences) and max(differences) < 4
        if record['same_study_copy_supported']:
            other['selection'] = 'duplicate_study_copy'
            other['identical_to'] = representative['relative_path']
            other['copy_comparison'] = 'Same page count and matching first/middle/last rendered pages; OCR/copy relationship, not a full-page content audit.'
        comparisons.append(record)

plan = {'input_candidates': len(selected),
        'upload_candidates': sum(r['selection'] == 'candidate' for r in selected),
        'duplicate_study_copies': sum(r['selection'] == 'duplicate_study_copy' for r in selected),
        'comparisons': comparisons, 'files': selected}
(OUT / 'study_upload_plan.json').write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding='utf-8')
print(json.dumps({k:v for k,v in plan.items() if k != 'files'}, ensure_ascii=False, indent=2))
