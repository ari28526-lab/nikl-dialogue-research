"""Read restored research results without drive letters or Windows dependencies."""
import csv
import io
import json
from pathlib import Path, PurePosixPath, PureWindowsPath
import sqlite3
import zipfile


def mapped_path(recovery_root, original):
    path = PureWindowsPath(original)
    if not path.drive or path.drive.startswith('\\\\'):
        raise ValueError('Expected an original drive-letter path')
    tail = path.parts[1:]
    if '..' in tail:
        raise ValueError('Unsafe original path')
    mapping_file = Path(recovery_root) / 'RECOVERY_PATHS.json'
    if mapping_file.exists():
        mappings = json.loads(mapping_file.read_text('utf8'))
        for mapping in sorted(mappings, key=lambda item: len(item['original']), reverse=True):
            prefix = PureWindowsPath(mapping['original'])
            if path.is_relative_to(prefix):
                target = Path(recovery_root).joinpath(mapping['restored'], *path.relative_to(prefix).parts).resolve()
                if not target.is_relative_to(Path(recovery_root).resolve()):
                    raise ValueError('Unsafe recovery mapping')
                return target
    return Path(recovery_root).joinpath('data', path.drive.rstrip(':'), *tail)


def open_database(path):
    return sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True)


def syllable_rows(recovery_root, job_key):
    job = PurePosixPath(job_key)
    if job.is_absolute() or '..' in job.parts or '\\' in job_key or ':' in job_key:
        raise ValueError('Unsafe syllable job key')
    base = Path(recovery_root) / 'data/F/90_DERIVED/syllable_transcription_20261115'
    layers = [('release_006_full_boundaries', 'patches'), ('release_005_local_links', 'patches'),
              ('release_004_improved', 'patches'), ('release_003_pron_reference', 'archives')]
    shadowed = set()
    found = False
    for release, folder in layers:
        archive = base / release / folder / (job_key + '.zip')
        if not archive.exists():
            continue
        found = True
        with zipfile.ZipFile(archive) as bundle:
            members = {row['file'] for row in map(json.loads, bundle.read('_manifest.jsonl').decode('utf8').splitlines())}
            selected = members - shadowed
            with bundle.open('_syllables.csv') as source, io.TextIOWrapper(source, encoding='utf-8-sig', newline='') as text:
                for row in csv.DictReader(text):
                    if row['source_file'] not in members:
                        raise ValueError('CSV row outside archive inventory')
                    if row['source_file'] in selected:
                        yield row
            shadowed.update(members)
    if not found:
        raise FileNotFoundError(job_key)
