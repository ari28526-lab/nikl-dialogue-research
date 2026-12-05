"""Prepared local adapter. Importing does not load a model or inspect real audio."""
import hashlib
import json
from pathlib import Path
import wave
from automatic_realization_policy import require_execution_authorized

def infer_verified_clip(audio_path, expected_sha, resolution_path):
    # This check intentionally precedes even optional heavy-library imports.
    require_execution_authorized()
    import numpy as np
    import torch
    from transformers import Wav2Vec2Config, Wav2Vec2ForCTC, Wav2Vec2Processor
    audio_path = Path(audio_path)
    if hashlib.sha256(audio_path.read_bytes()).hexdigest() != expected_sha:
        raise ValueError('audio SHA changed')
    resolution = json.loads(Path(resolution_path).read_text(encoding='utf-8'))
    folder = Path(resolution['local_folder'])
    for item in resolution['files']:
        h = hashlib.sha256()
        with (folder/item['name']).open('rb') as f:
            for block in iter(lambda: f.read(1024*1024), b''): h.update(block)
        if h.hexdigest() != item['sha256']: raise ValueError('model file changed')
    with wave.open(str(audio_path),'rb') as f:
        if (f.getframerate(),f.getnchannels(),f.getsampwidth()) != (16000,1,2):
            raise ValueError('require prepared mono16k PCM16 clip')
        pcm = np.frombuffer(f.readframes(f.getnframes()),dtype='<i2').astype('float32')/32768
    if not len(pcm): raise ValueError('empty clip')
    config = Wav2Vec2Config.from_pretrained(folder, local_files_only=True)
    processor = Wav2Vec2Processor.from_pretrained(folder, local_files_only=True, trust_remote_code=False)
    model = Wav2Vec2ForCTC(config)
    model.load_state_dict(torch.load(folder/'pytorch_model.bin',map_location='cpu',weights_only=True),strict=True)
    model.eval()
    inputs = processor(pcm,sampling_rate=16000,return_tensors='pt')
    with torch.inference_mode(): probabilities = torch.softmax(model(**inputs).logits[0],dim=-1).cpu().numpy()
    return dict(probabilities=probabilities, blank=config.pad_token_id,
                conv_stride=list(config.conv_stride),conv_kernel=list(config.conv_kernel),
                sample_rate=16000,input_samples=len(pcm),audio_sha=expected_sha,
                model_revision=resolution['revision'],outcome=None,
                warning='frame coordinates require convolution geometry and crop clock verification; no exact contact returned')
