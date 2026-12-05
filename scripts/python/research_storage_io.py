"""Atomic project receipts with bounded retries for Windows reader/AV locks."""
import json
import os
from pathlib import Path
import time


def save(path, value, attempts=100, pause=0.1):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.' + str(os.getpid()) + '.retry.tmp')
    temp.write_text(json.dumps(value, ensure_ascii=False, separators=(',', ':')), 'utf8')
    for attempt in range(attempts):
        try:
            os.replace(temp, path)
            return
        except PermissionError:
            if attempt + 1 == attempts:
                raise
            time.sleep(pause)


def read(path):
    return json.loads(Path(path).read_text('utf-8-sig'))
