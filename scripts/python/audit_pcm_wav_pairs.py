"""Read-only, explicit small PCM/WAV pairs; compare payloads, never infer coverage."""
import argparse
import hashlib
import json
from pathlib import Path
import wave


def audit(pairs, max_bytes=16*1024*1024):
    total = sum(Path(x[k]).stat().st_size for x in pairs for k in ('pcm', 'wav'))
    if total > max_bytes:
        raise ValueError('Explicit sample exceeds byte budget')
    rows = []
    for item in pairs:
        pcm = Path(item['pcm']); wav = Path(item['wav'])
        raw = pcm.read_bytes()
        with wave.open(str(wav), 'rb') as w:
            payload = w.readframes(w.getnframes())
            params = dict(sample_rate=w.getframerate(), channels=w.getnchannels(),
                          sample_width_bytes=w.getsampwidth(), frames=w.getnframes())
        rows.append(dict(**item, pcm_sha256=hashlib.sha256(raw).hexdigest(),
                         wav_payload_sha256=hashlib.sha256(payload).hexdigest(),
                         payload_equal=raw == payload, pcm_bytes=len(raw), wav_header=params))
    return dict(schema='pcm_wav_sample.v1', pairs=rows, total_input_bytes=total,
                full_coverage_verified=False, source_modified=False,
                interpretation='Exact payload equality is only established for listed pairs. WAV header is observed, not independently verified against publisher documentation. No full-session recording is inferred.')


if __name__ == '__main__':
    p = argparse.ArgumentParser(); p.add_argument('--pairs', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args(); value = audit(json.loads(a.pairs.read_text(encoding='utf-8-sig')))
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
