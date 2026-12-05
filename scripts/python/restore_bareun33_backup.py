"""Join downloaded backup chunks, verify SHA/CRC, and retain verified ZIPs."""
import hashlib
import json
from pathlib import Path
import zipfile


def local(root, name):
    p=Path(name)
    if p.name!=name or name in {'.','..'} or '/' in name or '\\' in name or ':' in name:
        raise ValueError('unsafe_backup_filename')
    target=(root/name).resolve()
    if target.parent!=root.resolve():raise ValueError('backup_path_escape')
    return target


def restore(root):
    root=Path(root).resolve(); index=json.loads((root/'CHUNK_MANIFEST.json').read_text(encoding='utf-8-sig'))
    seen=set()
    for manifest in index['archives']:
        target=local(root,manifest['archive'])
        if target.name in seen:raise ValueError('duplicate_archive')
        seen.add(target.name)
        partial=target.with_name(target.name+'.restore.partial')
        if partial.exists():raise ValueError('partial_restore_preserved_for_review')
        total=hashlib.sha256();size=0
        if target.exists():
            with target.open('rb') as f:
                for block in iter(lambda:f.read(2**20),b''):total.update(block);size+=len(block)
        else:
            names=set()
            with partial.open('xb') as output:
                for chunk in manifest['chunks']:
                    if chunk['name'] in names or chunk['offset']!=size:raise ValueError('invalid_chunk_order')
                    names.add(chunk['name']);path=local(root,chunk['name']);digest=hashlib.sha256();n=0
                    with path.open('rb') as f:
                        for block in iter(lambda:f.read(2**20),b''):digest.update(block);total.update(block);n+=len(block);size+=len(block);output.write(block)
                    if n!=chunk['bytes'] or digest.hexdigest()!=chunk['sha256']:raise ValueError('chunk_hash_mismatch')
        if size!=manifest['archive_bytes'] or total.hexdigest()!=manifest['archive_sha256']:raise ValueError('archive_hash_mismatch')
        verified=target if target.exists() else partial
        with zipfile.ZipFile(verified) as archive:
            if archive.testzip() is not None:raise ValueError('zip_crc_mismatch')
            names=archive.namelist()
            if len(names)!=len(set(names)):raise ValueError('duplicate_zip_entry')
            for name in names:
                p=Path(name)
                if p.is_absolute() or '..' in p.parts or '\\' in name or ':' in name:raise ValueError('unsafe_zip_entry')
        if not target.exists():partial.replace(target)
        print('Verified:',target.name)
    print('Extract verified ZIP files into one new destination folder to restore their relative paths.')


if __name__=='__main__':restore(Path(__file__).resolve().parent)
