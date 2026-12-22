"""Refresh the shipped Dubias reference cache; run explicitly by maintainers online."""
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import tempfile

import lmfpd


def main():
    destination = Path(__file__).resolve().parents[1] / 'modules/dubias/data'
    destination.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.bundle-', dir=destination) as directory:
        cache = Path(directory) / 'data.bin'
        detector = lmfpd.load(cache=str(cache))
        raw = cache.read_bytes()
        manifest = {
            'sources': list(lmfpd.DEFAULT_DATA_URLS),
            'built_at': detector.built_at,
            'sdk_version': version('lmfpd'),
            'bytes': len(raw),
            'sha256': hashlib.sha256(raw).hexdigest(),
        }
        metadata = Path(directory) / 'manifest.json'
        metadata.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        # A partial maintainer run leaves a detectable manifest mismatch, never a silently accepted bundle.
        os.replace(cache, destination / 'data.bin')
        os.replace(metadata, destination / 'manifest.json')
        print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
