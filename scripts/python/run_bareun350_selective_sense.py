"""Run a small target-only review packet using the verified local baropy 3.5.0 server."""

from argparse import ArgumentParser
from contextlib import closing
from hashlib import sha256
from importlib.metadata import version
import json
import os
from pathlib import Path
import sys

from analysis_release import checked_dictionary, read, sha
from build_three_corpus_frequency import open_frozen
from preflight_bareun_wsd_environment import load_api_key


ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / 'work/baropy350_pilot_20261207/cache'
CATALOG = ROOT / 'config/analysis_release_bareun340_20261105.json'
PACKAGE = '3.5.0'
MODEL = 'T261206-A8F921'


def selected_morphs(response, text, begin, end, dictionary):
    result = []
    for sentence in response.get('sentences', []):
        for token in sentence.get('tokens', []):
            surface = token['text']
            token_start = int(surface.get('beginOffset', 0))
            token_end = token_start + int(surface.get('length', 0))
            if text[token_start:token_end] != surface['content']:
                raise ValueError('Local token does not match the input coordinates')
            for morph in token.get('morphemes', []):
                span = morph['text']
                start = int(span.get('beginOffset', 0))
                stop = start + int(span.get('length', 0))
                if start >= end or stop <= begin:
                    continue
                sense = morph.get('sense') or {}
                target = sense.get('urimalTargetId')
                linked = (dictionary.execute('SELECT group_id FROM entries WHERE target=?', (str(target),)).fetchone()
                          if target else None)
                result.append(dict(form=span['content'], pos=morph['tag'], begin=start, end=stop,
                                   sense=sense, group_id=linked[0] if linked else None))
    return result


def save_new(path, value):
    with path.open('x', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write('\n')


def run(packet_path, output):
    import baropy

    packet = read(packet_path)
    identifiers = [case['id'] for case in packet]
    if not 1 <= len(packet) <= 12 or len(set(identifiers)) != len(identifiers):
        raise ValueError('Expected 1 to 12 cases with unique IDs')
    for case in packet:
        text, begin, end = case['input'], case['begin'], case['end']
        if (not 0 <= begin < end <= len(text) <= 4000 or not text[begin:end].strip()
                or not case['id'].isascii() or not case['id'].isalnum()):
            raise ValueError('Malformed target in input packet')
    if version('bareun-baropy') != PACKAGE:
        raise ValueError('Unexpected baropy package version')
    model_path, = CACHE.rglob('applied-model.json')
    if read(model_path)['model'] != MODEL:
        raise ValueError('Unexpected locally applied model')
    binary = Path(baropy.__file__).parent / '_bin' / 'bareun.exe'
    release = read(CATALOG)['releases']['bareun340_20261105']
    dictionary_path = checked_dictionary(release)
    provenance = dict(package=PACKAGE, engine=PACKAGE, engine_sha256=sha(binary), model=MODEL,
                      model_files_sha256={p.name: sha(p) for p in sorted(model_path.parent.iterdir()) if p.is_file()},
                      dictionary_sha256=release['dictionary_sha256'], packet_sha256=sha(packet_path),
                      with_sense=True, encoding='UTF32', auto_spacing=False,
                      auto_jointing=False, auto_split_sentence=False)
    paths = read(ROOT / 'config/paths.json')
    key_dir = Path(os.path.expandvars(paths['secrets_bareun']))
    key, _ = load_api_key({'candidate_files': [str(key_dir / name) for name in ('bareun.env', 'bareun_api.txt')]})
    if not key:
        raise ValueError('Missing local registration credential')
    output.mkdir(parents=True, exist_ok=True)
    manifest = output / 'PROVENANCE.json'
    if manifest.exists():
        if read(manifest) != provenance:
            raise ValueError('Output belongs to a different packet or engine')
    else:
        save_new(manifest, provenance)
    with (baropy.Bareun(api_key=key, cache_dir=CACHE, model_catalog_url='', start_timeout=75, threads=2) as analyzer,
          closing(open_frozen(dictionary_path)) as dictionary):
        for case in packet:
            destination = output / (case['id'] + '.json')
            if destination.exists():
                if read(destination)['case'] != case:
                    raise ValueError('Saved request binding differs from the packet')
                continue
            text = case['input']
            request = dict(document={'content': text, 'language': 'ko-KR'}, encodingType='UTF32',
                           withSense=True, autoSpacing=False, autoJointing=False, autoSplitSentence=False)
            # The public result objects omit urimalTargetId. Retain it from the
            # raw response of the same pinned local client transport.
            response = analyzer._call('AnalyzeSyntax', request)
            if response.get('truncation') or not response.get('sentences'):
                raise ValueError('Incomplete local response')
            selected = selected_morphs(response, text, case['begin'], case['end'], dictionary)
            saved = dict(case=case, input_sha256=sha256(text.encode()).hexdigest(),
                         selected=selected, raw_response=response)
            temporary = destination.with_suffix('.partial')
            save_new(temporary, saved)
            temporary.rename(destination)
            print(case['id'], len(selected), flush=True)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('packet', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    try:
        run(args.packet, args.output)
    except Exception as error:
        print(type(error).__name__, str(error) if type(error) is ValueError else '', file=sys.stderr)
        raise SystemExit(1) from None
