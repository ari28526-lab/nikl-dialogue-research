"""Add native hyperlink relations unsupported by the authoring engine.
All cells, tables, formulas and formatting are authored with artifact-tool.
This narrowly patches only OOXML hyperlink records, using the standard library.
"""
import json,zipfile,xml.etree.ElementTree as E,posixpath,collections
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];W=ROOT/'work/literature_seoul_modu_20261024';O=ROOT/'outputs/literature_seoul_modu_20261024'
p=O/'코퍼스연구_주제별목록_20261024.xlsx'
N='http://schemas.openxmlformats.org/spreadsheetml/2006/main';R='http://schemas.openxmlformats.org/officeDocument/2006/relationships';P='http://schemas.openxmlformats.org/package/2006/relationships'
E.register_namespace('',N);E.register_namespace('r',R)
with zipfile.ZipFile(p) as z:parts={n:z.read(n) for n in z.namelist()}
book=E.fromstring(parts['xl/workbook.xml']);rels=E.fromstring(parts['xl/_rels/workbook.xml.rels']);paths={r.get('Id'):r.get('Target') for r in rels}
sheetpaths={s.get('name'):posixpath.normpath('xl/'+paths[s.get('{'+R+'}id')]).lstrip('/') for s in book.find('{'+N+'}sheets')}
groups=collections.defaultdict(list)
for x in json.loads((W/'native_hyperlinks.json').read_text(encoding='utf-8')):groups[x['sheet']].append(x)
count=0
for name,rows in groups.items():
    sp=sheetpaths[name]
    if sp.startswith('xl/xl/'):sp=sp[3:]
    rp=posixpath.dirname(sp)+'/_rels/'+posixpath.basename(sp)+'.rels'
    tree=E.fromstring(parts[sp]);rt=E.fromstring(parts[rp]) if rp in parts else E.Element('{'+P+'}Relationships')
    ids={r.get('Id') for r in rt};n=1
    for old in list(tree.findall('{'+N+'}hyperlinks')):tree.remove(old)
    hl=E.Element('{'+N+'}hyperlinks')
    for row in rows:
        while f'rId{n}' in ids:n+=1
        rid=f'rId{n}';ids.add(rid)
        E.SubElement(rt,'{'+P+'}Relationship',{'Id':rid,'Type':R+'/hyperlink','Target':row['target'],'TargetMode':'External'})
        E.SubElement(hl,'{'+N+'}hyperlink',{'ref':row['ref'],'{'+R+'}id':rid});count+=1
    later={'printOptions','pageMargins','pageSetup','headerFooter','rowBreaks','colBreaks','customProperties','cellWatches','ignoredErrors','smartTags','drawing','legacyDrawing','legacyDrawingHF','picture','oleObjects','controls','webPublishItems','tableParts','extLst'}
    index=next((i for i,c in enumerate(tree) if c.tag.rsplit('}',1)[-1] in later),len(tree));tree.insert(index,hl)
    parts[sp]=E.tostring(tree,encoding='utf-8',xml_declaration=True);parts[rp]=E.tostring(rt,encoding='utf-8',xml_declaration=True)
tmp=p.with_suffix('.tmp.xlsx')
with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED) as z:
    for n,b in parts.items():z.writestr(n,b)
tmp.replace(p)
print(json.dumps({'native_hyperlinks':count,'worksheets_with_links':len(groups)}))
