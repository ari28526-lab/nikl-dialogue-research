"""Download only pinned public model assets; no audio or user data is transmitted."""
import os
from pathlib import Path
import sys
import hashlib
from huggingface_hub import snapshot_download
from research_storage_io import save

ROOT=Path(__file__).resolve().parents[2]
MODEL='slplab/wav2vec2-xls-r-300m_phone-mfa_korean'
REVISION='e26ff9dfb62169acf445d0060ef56863c018b20e'
def main():
    work=ROOT/'work/automatic_realization_trends_20261110'
    os.environ['HF_HUB_DISABLE_TELEMETRY']='1'
    folder=Path(snapshot_download(repo_id=MODEL,revision=REVISION,token=False,
        cache_dir=work/'model_cache',allow_patterns=['config.json','pytorch_model.bin','preprocessor_config.json',
            'vocab.json','tokenizer_config.json','special_tokens_map.json','added_tokens.json'],max_workers=2))
    files=[]
    for path in sorted(folder.iterdir()):
        if path.is_file():
            with path.open('rb') as stream:digest=hashlib.file_digest(stream,'sha256').hexdigest()
            files.append(dict(name=path.name,bytes=path.stat().st_size,sha256=digest))
    result=dict(status='ready',model_id=MODEL,revision=REVISION,local_folder=str(folder),files=files,
        remote_code=False,audio_uploaded=False,weights_loading_policy='torch weights_only=True')
    save(ROOT/'outputs/reviews/automatic_realization_trends_20261110/model_resolution.json',result)
    print('Pinned public phone model downloaded; no audio uploaded',flush=True)

if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf8');main()
