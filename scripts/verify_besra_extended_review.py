"""Validate boundary edits and reproduce upstream UI sanitisation on synthetic tiers."""
import ast
import hashlib
import json
from pathlib import Path
import shutil
from besra.besra import TextGrid, IntervalTier, parse_tsv, build_textgrid_from_tsv

root=Path(__file__).resolve().parents[1]
out=root/'outputs/reports/besra_extended_20261029'
base=root/'outputs/reports/besra_demo_20261029/existing_pilot'
shutil.copy2(base/'pilot_copy.besra',out/'after_boundary_gui.besra')
data,duration,error,meta=parse_tsv(out/'after_boundary_gui.besra')
assert error is None, error
after=build_textgrid_from_tsv(data,duration,meta)
before=TextGrid.read(base/'after_gui.TextGrid')
other_names=[t.name for t in before if t.name!='검토_메모']
def snap(t):
    return [(x.xmin,x.xmax,x.text) for x in t]
assert all(snap(before[n])==snap(after[n]) for n in other_names)
assert len(after['검토_메모'])==3
assert abs(after['검토_메모'][1].xmin-0.33580940280940286)<.0001
after.write(out/'after_boundary_gui.TextGrid')

src=root/'work/besra_review_20261029/source/besra/ui.py'
tree=ast.parse(src.read_text(encoding='utf-8'))
window=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='BesraWindow')
methods=[n for n in window.body if isinstance(n,ast.FunctionDef) and n.name in ('_sanitise_tier','_sanitise_all_tiers')]
namespace={'IntervalTier':IntervalTier,'MIN_INTERVAL':0.0125}
exec(compile(ast.Module(body=methods,type_ignores=[]),str(src),'exec'),namespace)
class Fixture:
    _sanitise_tier=namespace['_sanitise_tier']
    _sanitise_all_tiers=namespace['_sanitise_all_tiers']
    def _is_untimed(self):
        return False
fixture=Fixture()
fixture.textgrid=TextGrid.read(out/'synthetic_6tier.TextGrid')
original=[snap(t) for t in fixture.textgrid]
fixture._sanitise_all_tiers()
changed=[t.name for i,t in enumerate(fixture.textgrid) if snap(t)!=original[i]]
assert len(changed)==6
report=dict(status='extended_review_complete',gui=dict(selection=True,zoom=True,pitch_display=True,formants_display=True,
    split_review_interval=True,undo_redo=True,boundary_drag=True,save_reload=True,
    changed_boundary_start=float(after['검토_메모'][1].xmin),other_tiers_preserved=True),
    short_interval_risk=dict(method='AST-isolated exact upstream UI sanitisation methods on synthetic fixture; not a GUI short-interval test',
        default_min_interval_seconds=.0125,synthetic_short_interval_seconds=.005,
        changed_tiers=changed,observed='all six tiers merged the short interval into an adjacent interval',
        source_sha256=hashlib.sha256(src.read_bytes()).hexdigest(),
        trigger='source mouse-release handler calls sanitisation across all tiers after a tier drag'),
    recommendation='Use copied clips with separate review tiers for selected-case review. Do not edit production phone-tier files directly. Short-interval preservation needs a fix or guarded adapter before corpus adoption.',
    not_established=['Actual phonetic realization labels','Human-validated F0/formant accuracy','Time savings relative to Praat','Production multi-tier roundtrip'],
    original_corpus_modified=False,tapa='reference_only')
(out/'REVIEW.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(report,ensure_ascii=False,indent=2))
