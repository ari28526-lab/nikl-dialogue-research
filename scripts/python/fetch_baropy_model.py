"""Download a pinned official model with size/MD5 validation and SHA256 receipt."""
import base64
import hashlib
import json
import os
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parents[2]


def digests(path):
    md5, sha = hashlib.md5(), hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            md5.update(chunk)
            sha.update(chunk)
    return base64.b64encode(md5.digest()).decode(), sha.hexdigest()


def main():
    cfg = json.loads((ROOT / "config/baropy_local.json").read_text())
    model = cfg["model"]
    url = f"https://storage.googleapis.com/bareun-deploy/serve/default/{model}/manifest.json"
    raw = urllib.request.urlopen(url, timeout=60).read()
    manifest = json.loads(raw)
    assert manifest["model"] == model
    expected_base = f"https://storage.googleapis.com/bareun-deploy/model/{model}"
    assert manifest["base_url"] == expected_base
    cache = Path(os.environ["LOCALAPPDATA"]) / cfg["cache_subdir"]
    target = cache / "var/models"
    target.mkdir(parents=True, exist_ok=True)
    records = []
    for name, spec in manifest["files"].items():
        assert Path(name).name == name and name == spec["path"]
        dest = target / name
        if dest.exists():
            md5, sha = digests(dest)
            if dest.stat().st_size != spec["size"] or md5 != spec["md5"]:
                raise RuntimeError("Existing model differs; refusing to overwrite")
        else:
            temp = dest.with_name(dest.name + ".download")
            print("Downloading", name, flush=True)
            with urllib.request.urlopen(expected_base + "/" + name, timeout=120) as response:
                with temp.open("wb") as handle:
                    for chunk in iter(lambda: response.read(1024 * 1024), b""):
                        handle.write(chunk)
            md5, sha = digests(temp)
            if temp.stat().st_size != spec["size"] or md5 != spec["md5"]:
                raise RuntimeError("Official model size/MD5 mismatch")
            temp.rename(dest)
        records.append({"name": name, "bytes": spec["size"], "md5_verified": True, "sha256": sha})
        print("Verified", name, flush=True)
    report = ROOT / "outputs/reports/baropy_setup_20261114"
    report.mkdir(parents=True, exist_ok=True)
    (report / "official_model_manifest.json").write_bytes(raw)
    (report / "model_receipt.json").write_text(json.dumps({
        "model": model, "source": url, "files": records,
        "total_bytes": sum(r["bytes"] for r in records)
    }, indent=2) + "\n", encoding="utf-8")
    print("Model download and verification complete.", flush=True)


if __name__ == "__main__":
    main()
