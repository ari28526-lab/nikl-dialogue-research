"""Require an explicit later start instruction before new real-data exploration."""
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
POLICY=ROOT/'config/automatic_realization_execution_policy.json'

def require_execution_authorized(path=POLICY):
    policy=json.loads(Path(path).read_text('utf8'))
    if policy.get('mode')!='execution_authorized' or policy.get('execution_allowed') is not True:
        raise RuntimeError('현재는 준비 전용입니다. 사용자의 명시적 실행 지시 전에는 실제 자료 분석을 시작하지 않습니다.')
