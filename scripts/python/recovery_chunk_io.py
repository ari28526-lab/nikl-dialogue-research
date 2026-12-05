"""Bounded-memory staging for immutable backup chunks."""
import hashlib
from pathlib import Path


def stage_chunk(archive, target, chunk):
    target = Path(target)
    if target.exists():
        sha = hashlib.sha256()
        with target.open('rb') as stream:
            for block in iter(lambda: stream.read(2**20), b''):
                sha.update(block)
        if target.stat().st_size != chunk['bytes'] or sha.hexdigest() != chunk['sha256']:
            raise ValueError('Existing staged chunk differs')
        return
    partial = target.with_name(target.name + '.writing')
    remaining = chunk['bytes']
    sha = hashlib.sha256()
    with Path(archive).open('rb') as source, partial.open('xb') as sink:
        source.seek(chunk['offset'])
        while remaining:
            block = source.read(min(2**20, remaining))
            if not block:
                raise ValueError('Source archive ended before chunk boundary')
            sink.write(block)
            sha.update(block)
            remaining -= len(block)
    if sha.hexdigest() != chunk['sha256']:
        raise ValueError('Staged source chunk mismatch')
    partial.replace(target)
