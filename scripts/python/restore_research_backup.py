"""Restore selected verified recovery packages on Windows, Linux, or Colab."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import zipfile


def digest(path):
    value = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            value.update(block)
    return value.hexdigest()


def destination(root, relative):
    path = PurePosixPath(relative)
    if path.is_absolute() or '..' in path.parts or '\\' in relative or ':' in relative:
        raise ValueError('Unsafe recovery path')
    target = root.joinpath(*path.parts).resolve()
    if not target.is_relative_to(root.resolve()) or target == root.resolve():
        raise ValueError('Recovery path leaves destination')
    return target


def restore_archive(archive, output):
    output = Path(output).resolve()
    with zipfile.ZipFile(archive) as bundle:
        records = [json.loads(line) for line in bundle.read('_RECOVERY_FILES.jsonl').decode('utf8').splitlines()]
        expected = {record['relative'] for record in records}
        names = bundle.namelist()
        if len(expected) != len(records) or len(names) != len(set(names)) or set(names) != expected | {'_RECOVERY_FILES.jsonl'}:
            raise ValueError('Recovery archive member mismatch')
        for record in records:
            target = destination(output, record['relative'])
            if target.exists():
                if target.stat().st_size != record['bytes'] or digest(target) != record['sha256']:
                    raise ValueError('Existing restored file differs: ' + record['relative'])
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_name(target.name + '.recovery-partial')
            value = hashlib.sha256()
            size = 0
            with bundle.open(record['relative']) as source, temporary.open('wb') as sink:
                for block in iter(lambda: source.read(1024 * 1024), b''):
                    sink.write(block)
                    value.update(block)
                    size += len(block)
            if size != record['bytes'] or value.hexdigest() != record['sha256']:
                raise ValueError('Restored file hash mismatch')
            temporary.replace(target)
            if 'mtime_ns' in record:
                os.utime(target, ns=(record['mtime_ns'], record['mtime_ns']))
    return len(records)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--backup', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--category', action='append')
    parser.add_argument('--list', action='store_true')
    args = parser.parse_args()
    manifest = json.loads((args.backup / 'RECOVERY_MANIFEST.json').read_text('utf8'))
    if not args.list:
        args.output.mkdir(parents=True, exist_ok=True)
        mapping_path = args.output / 'RECOVERY_PATHS.json'
        mappings = manifest.get('path_mappings', [])
        if mapping_path.exists() and json.loads(mapping_path.read_text('utf8')) != mappings:
            raise ValueError('Existing recovery path mapping differs')
        mapping_path.write_text(json.dumps(mappings, ensure_ascii=False, indent=2), encoding='utf8')
    for package in manifest['packages']:
        if args.category and package['category'] not in args.category:
            continue
        if args.list:
            print(package['name'], package['category'], package['source_bytes'], package['files'])
            continue
        scratch = args.output / '.recovery_archives'
        scratch.mkdir(parents=True, exist_ok=True)
        archive = destination(scratch, package['name'])
        with archive.open('wb') as target:
            for chunk in package['chunks']:
                source = destination(args.backup / 'chunks', chunk['name'])
                if not source.exists():
                    source = destination(args.backup, chunk['name'])
                if source.stat().st_size != chunk['bytes'] or digest(source) != chunk['sha256']:
                    raise ValueError('Missing or damaged backup chunk: ' + chunk['name'])
                with source.open('rb') as stream:
                    shutil.copyfileobj(stream, target, 1024 * 1024)
        if archive.stat().st_size != package['bytes'] or digest(archive) != package['sha256']:
            raise ValueError('Reassembled archive hash mismatch')
        print('restored', package['name'], restore_archive(archive, args.output), flush=True)
        archive.unlink()


if __name__ == '__main__':
    main()
