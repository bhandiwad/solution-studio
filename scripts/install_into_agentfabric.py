"""Install the application overlay into a compatible AgentFabric checkout.

Dry-run by default. Existing application files are backed up before replacement.
No services, database rows, permissions or remote integrations are changed.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import tempfile

ROOT = Path(__file__).resolve().parents[1]
HOOKS = {
    'server/routes/platform.py': 'register_blueprint(ntt_bp)',
    'server/services/platform/schema.py': 'from services.ntt.schema import TABLES',
    'client/src/app/api/platform/[...path]/route.ts': 'forwardRequest',
    'client/src/app/components/ConditionalShell.tsx': '/ntt',
    'server/harness/pyproject.toml': 'pandita-agent-harness',
    'server/harness/runtime-requirements.txt': 'pandita-agent @',
    'server/services/platform/scoped_access.py': 'def context(',
    'server/services/platform/access_permissions.py': 'def application_entry(',
    'server/services/platform/governance.py': 'def require_unintegrated(',
    'client/src/components/application-access.tsx': 'ApplicationSwitcher',
}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def safe_path(root, relative):
    candidate=Path(relative)
    if candidate.is_absolute() or '..' in candidate.parts:
        raise ValueError('Invalid overlay path.')
    result=root/candidate
    if any(p.is_symlink() for p in [result,*result.parents] if p!=root.parent):
        raise ValueError('Overlay destinations must not traverse symlinks: '+relative)
    if not result.resolve().is_relative_to(root.resolve()):
        raise ValueError('Overlay destination escapes the host checkout.')
    return result


def install(host, *, apply=False, source=ROOT):
    host=Path(host).resolve();source=Path(source).resolve()
    if host==source:raise ValueError('Choose the AgentFabric host checkout, not this repository.')
    for name,marker in HOOKS.items():
        path=safe_path(host,name)
        if not path.is_file() or marker not in path.read_text():
            raise ValueError('Incompatible AgentFabric integration hook: '+name)
    manifest=json.loads((source/'integration/manifest.json').read_text())
    changes=[]
    for name,expected in manifest['files'].items():
        original=safe_path(source,name);destination=safe_path(host,name)
        if not original.is_file() or digest(original)!=expected:
            raise ValueError('Source does not match the reviewed manifest: '+name)
        if destination.exists() and not destination.is_file():
            raise ValueError('Destination is not a regular file: '+name)
        if destination.exists():
            actual = digest(destination)
            if actual == expected:
                continue
            if actual != manifest.get('host_files', {}).get(name):
                raise ValueError('Host application file differs from the reviewed baseline; merge its changes before installing: '+name)
        changes.append(name)
    if not apply or not changes:return {'dry_run':not apply,'changed_files':len(changes)}
    backup=Path(tempfile.mkdtemp(prefix='solution-studio-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')+'-',dir=host))
    written=[]
    try:
        for name in changes:
            destination=host/name;saved=backup/name
            existed=destination.exists()
            if existed:
                saved.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(destination,saved)
            destination.parent.mkdir(parents=True,exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=destination.parent,delete=False) as stage:
                temporary=Path(stage.name)
            try:
                shutil.copy2(source/name,temporary)
                temporary.replace(destination)
            finally:temporary.unlink(missing_ok=True)
            written.append((name,existed))
    except Exception:
        for name,existed in reversed(written):
            if existed:shutil.copy2(backup/name,host/name)
            else:(host/name).unlink(missing_ok=True)
        raise
    (backup/'restore.json').write_text(json.dumps({'files':written},indent=2)+'\n')
    return {'dry_run':False,'changed_files':len(changes),'backup':str(backup)}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('host',type=Path)
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    print(json.dumps(install(args.host,apply=args.apply),indent=2))
