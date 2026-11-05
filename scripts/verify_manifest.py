"""Check the exact application payload without requiring a configured host."""
import hashlib
import json
from pathlib import Path


def main():
    root=Path(__file__).resolve().parents[1]
    manifest=json.loads((root/'integration/manifest.json').read_text())
    for relative,expected in manifest['files'].items():
        path=root/relative
        if path.is_symlink() or not path.resolve().is_relative_to(root):
            raise SystemExit('Unsafe manifest entry: '+relative)
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=expected:
            raise SystemExit('Manifest mismatch: '+relative)
    print(f"Verified {len(manifest['files'])} application files.")


if __name__=='__main__':main()
