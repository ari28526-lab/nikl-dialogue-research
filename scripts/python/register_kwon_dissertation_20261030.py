"""Register the user-supplied Kwon dissertation without replacing existing files."""
from pathlib import Path
import hashlib
import json
import re
import shutil

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / '.codex-attachments/29c18aa7-be6c-41d1-9320-e68a85fd1836/c2ce3dab-aec4-419a-9c3f-40cbb532c00d/Kwon_cornellgrad_0058F_15577 _1_.pdf'
RELATIVE = Path('00_참고문헌/사잇소리/Kwon_2026_Korean word-medial stops and compound tensification_Acoustic and perceptual studies.pdf')
NOTE = Path('outputs/reports/Kwon_2026_variation_reading_note_20261030.txt')

def sha(path):
    return hashlib.file_digest(path.open('rb'), 'sha256').hexdigest()

source_hash = sha(SOURCE)
same_size = [p for p in (ROOT / '00_참고문헌').rglob('*.pdf') if p.stat().st_size == SOURCE.stat().st_size]
duplicates = [p.relative_to(ROOT).as_posix() for p in same_size if sha(p) == source_hash]
destination = ROOT / RELATIVE
if destination.exists():
    if sha(destination) != source_hash:
        raise RuntimeError('Destination differs; refusing to overwrite.')
else:
    if duplicates:
        raise RuntimeError(f'Already stored elsewhere: {duplicates}')
    shutil.copy2(SOURCE, destination)
assert sha(destination) == source_hash

bib = ROOT / '00_참고문헌/서지정보_정리.md'
raw = bib.read_bytes()
encoding = 'utf-8-sig' if raw.startswith(b'\xef\xbb\xbf') else 'utf-8'
body = raw.decode(encoding)
filename = RELATIVE.name
if filename not in body:
    numbers = [int(m.group(1)) for m in re.finditer(r'^\|\s*(\d+)\s*\|', body, re.M)]
    row = f'| {max(numbers) + 1} | Kwon, Dokyung | 2026 | Korean word-medial stops and compound tensification: Acoustic and perceptual studies | `사잇소리/{filename}` | Cornell University PhD dissertation, May 2026; 첨부 표지·초록 확인; variation 독서노트: `../{NOTE.as_posix()}` |'
    lines = body.splitlines(keepends=True)
    last = max(i for i, line in enumerate(lines) if re.match(r'^\|\s*\d+\s*\|', line))
    newline = '\r\n' if '\r\n' in body else '\n'
    lines.insert(last + 1, row + newline)
    bib.write_bytes(''.join(lines).encode(encoding))

manifest = {
    'schema': 'literature_import.v1',
    'date': '2026-10-30',
    'source_kind': 'user_attachment',
    'author': 'Dokyung Kwon',
    'year': 2026,
    'title': 'Korean word-medial stops and compound tensification: Acoustic and perceptual studies',
    'institution': 'Cornell University',
    'pdf_pages': 305,
    'pdf': RELATIVE.as_posix(),
    'bytes': destination.stat().st_size,
    'sha256': source_hash,
    'copy_verified': True,
    'note': NOTE.as_posix(),
    'note_sha256': sha(ROOT / NOTE),
    'reviewed_sections': ['2.4', '3.2', '3.3-3.9', '4.3.1', '5', '6.2', '6.4', '7.1-7.3'],
    'visual_checks_pdf_pages': [102, 128, 179, 205, 207],
    'remote_same_filename_candidate': 'identity_not_hash_verified; not moved',
    'research_contract_changed': False,
    'committed_or_pushed': False,
}
output = ROOT / 'outputs/reports/Kwon_2026_import_receipt_20261030.json'
output.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print(json.dumps({'pdf': RELATIVE.as_posix(), 'sha256': source_hash, 'verified': True}, ensure_ascii=True))
