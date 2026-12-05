"""Read small PDFs from a known ZIP without corpus extraction or full hashing.

ZIP directory guard before ZipFile. For large directories inspect at most eight
local headers, seeking past bodies. No guessed member names or recursive scans.
"""
import argparse,hashlib,json,os,struct,sys,zipfile,zlib
from pathlib import Path

LIMIT=8*1024*1024
def eocd(f):
 f.seek(0,2);size=f.tell();f.seek(max(0,size-65557));tail=f.read(65557)
 pos=tail.rfind(b'PK\x05\x06')
 if pos<0 or len(tail)-pos<22:raise ValueError('ZIP end record missing')
 fields=struct.unpack_from('<4s4H2IH',tail,pos)
 if pos+22+fields[-1]!=len(tail) or fields[1] or fields[2]:raise ValueError('Unsupported ZIP end record')
 count,central=fields[4],fields[5]
 if count==65535 or central==0xffffffff:
  location=size-len(tail)+pos;f.seek(location-20);locator=f.read(20)
  if locator[:4]!=b'PK\x06\x07':raise ValueError('ZIP64 locator missing')
  _,disk,offset,disks=struct.unpack('<4sIQI',locator)
  if disk or disks!=1:raise ValueError('Multi-volume archive unsupported')
  f.seek(offset);raw=f.read(56)
  if raw[:4]!=b'PK\x06\x06':raise ValueError('ZIP64 end record missing')
  values=struct.unpack('<4sQ2H2I4Q',raw);count,central=values[7],values[8]
 return count,central
def wanted(name):
 base=Path(name).name.lower()
 return base.endswith('.pdf') and not any(t in base for t in ['(eng)','english'])
def emit(raw,name,out,method):
 if len(raw)>LIMIT or not raw.startswith(b'%PDF-'):raise ValueError('Document bound/type')
 digest=hashlib.sha256(raw).hexdigest();target=out/(digest+'.pdf')
 if target.exists():
  if target.read_bytes()!=raw:raise ValueError('Existing document differs')
 else:
  with target.open('xb') as f:f.write(raw)
 return dict(member=name,local_pdf=str(target),bytes=len(raw),pdf_sha256=digest,method=method)
def probe(source,out,year=None,central_limit=2*1024*1024,entry_limit=10000):
 if year is not None and (len(str(year))!=4 or not str(year).isdigit()):raise ValueError('Explicit document year required')
 if not 0<central_limit<=4*1024*1024 or not 0<entry_limit<=30000:raise ValueError('Metadata bound')
 out=Path(out);out.mkdir(parents=True,exist_ok=True);found=[];observed=[]
 with open(source,'rb') as f:
  before=os.fstat(f.fileno());count,central=eocd(f)
  if central<=central_limit and count<=entry_limit:
   with zipfile.ZipFile(f) as archive:
    candidates=[i for i in archive.infolist() if wanted(i.filename) and (year is None or str(year) in Path(i.filename).name)]
    if len(candidates)>3:raise ValueError('Ambiguous document scope')
    for info in candidates:
     if info.file_size>LIMIT or info.compress_size>LIMIT or info.flag_bits&1:raise ValueError('PDF size/encryption guard')
     found.append(emit(archive.read(info),info.filename,out,'bounded_central_directory'))
   method='bounded_central_directory';observed=[i.filename for i in candidates]
  else:
   method='first_eight_local_headers';f.seek(0)
   for _ in range(8):
    raw=f.read(30)
    if len(raw)<30 or raw[:4]!=b'PK\x03\x04':break
    _,version,flags,compression,mtime,mdate,crc,compressed,plain,name_len,extra_len=struct.unpack('<4s5H3I2H',raw)
    name_raw=f.read(name_len);extra=f.read(extra_len)
    name=name_raw.decode('utf-8' if flags&2048 else 'cp437');observed.append(name)
    if compressed==0xffffffff or plain==0xffffffff:
     pos=0;extended=None
     while pos+4<=len(extra):
      tag,length=struct.unpack_from('<HH',extra,pos);pos+=4
      if tag==1:extended=extra[pos:pos+length];break
      pos+=length
     if extended is None:raise ValueError('Missing ZIP64 sizes')
     offset=0
     if plain==0xffffffff:plain=struct.unpack_from('<Q',extended,offset)[0];offset+=8
     if compressed==0xffffffff:compressed=struct.unpack_from('<Q',extended,offset)[0]
    if flags&9:break  # unknown descriptor sizes/encryption: do not guess offsets.
    if wanted(name) and (year is None or str(year) in Path(name).name):
     if compressed>LIMIT or plain>LIMIT:raise ValueError('PDF size guard')
     body=f.read(compressed)
     if compression==0:content=body
     elif compression==8:
      decompressor=zlib.decompressobj(-15);content=decompressor.decompress(body,LIMIT+1)
      if not decompressor.eof or decompressor.unconsumed_tail:raise ValueError('Incomplete/bounded PDF decompression')
     else:raise ValueError('Unsupported PDF compression')
     if len(content)!=plain or zlib.crc32(content)&0xffffffff!=crc:raise ValueError('ZIP member CRC/size mismatch')
     found.append(emit(content,name,out,method))
    else:f.seek(compressed,1)
   if len(found)>3:raise ValueError('Ambiguous observed PDFs')
  after=os.fstat(f.fileno())
  if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):raise ValueError('Archive changed during read')
 return dict(status='bounded_archive_document_candidates',source_archive=source,archive_bytes=before.st_size,
  archive_full_sha_performed=False,central_directory_bytes=central,central_directory_bound=central_limit,entry_bound=entry_limit,document_year_filter=year,method=method,observed_names=observed,documents=found,
  source_modified=False,complete_archive_inventory=False,official_scope_review_complete=False,delivery_complete=False)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--source',required=True);p.add_argument('--output',required=True);p.add_argument('--year');p.add_argument('--central-limit-mib',type=int,default=2);p.add_argument('--entry-limit',type=int,default=10000);a=p.parse_args()
 value=probe(a.source,a.output,a.year,a.central_limit_mib*1024*1024,a.entry_limit);target=Path(a.output)/'ARCHIVE_DOCUMENTS.json'
 with target.open('x',encoding='utf-8') as f:json.dump(value,f,ensure_ascii=False,indent=2)
 print(json.dumps(dict(documents=len(value['documents']),method=value['method'])))
