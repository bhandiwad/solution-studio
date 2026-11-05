import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

SCRIPT=Path(__file__).resolve().parents[1]/'scripts/install_into_agentfabric.py'
spec=importlib.util.spec_from_file_location('overlay_installer',SCRIPT)
installer=importlib.util.module_from_spec(spec);spec.loader.exec_module(installer)


class InstallationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve();self.host=self.root/'host';self.source=self.root/'source'
        for name,marker in installer.HOOKS.items():
            path=self.host/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(marker)
        self.file='server/services/ntt/example.py'
        path=self.source/self.file;path.parent.mkdir(parents=True,exist_ok=True);path.write_text('value = 2\n')
        (self.source/'integration').mkdir()
        (self.source/'integration/manifest.json').write_text(json.dumps({'files':{self.file:installer.digest(path)}}))

    def test_dry_run_backup_and_idempotency(self):
        target=self.host/self.file;target.parent.mkdir(parents=True);target.write_text('value = 1\n')
        unrelated=self.host/'keep.txt';unrelated.write_text('preserve')
        self.assertEqual(installer.install(self.host,source=self.source),{'dry_run':True,'changed_files':1})
        self.assertEqual(target.read_text(),'value = 1\n')
        result=installer.install(self.host,source=self.source,apply=True)
        self.assertEqual((Path(result['backup'])/self.file).read_text(),'value = 1\n')
        self.assertEqual(target.read_text(),'value = 2\n');self.assertEqual(unrelated.read_text(),'preserve')
        self.assertEqual(installer.install(self.host,source=self.source,apply=True)['changed_files'],0)

    def test_tampering_and_incompatible_host_fail_before_writes(self):
        (self.source/self.file).write_text('tampered')
        with self.assertRaisesRegex(ValueError,'manifest'):installer.install(self.host,source=self.source,apply=True)
        self.assertFalse((self.host/self.file).exists())
        (self.host/next(iter(installer.HOOKS))).unlink()
        with self.assertRaisesRegex(ValueError,'integration hook'):installer.install(self.host,source=self.source)

    def test_symlinks_and_path_escape_are_rejected(self):
        outside=self.root/'outside';outside.mkdir()
        (self.host/'server/services').mkdir(exist_ok=True)
        (self.host/'server/services/ntt').symlink_to(outside,target_is_directory=True)
        with self.assertRaisesRegex(ValueError,'symlink'):installer.install(self.host,source=self.source,apply=True)
        with self.assertRaises(ValueError):installer.safe_path(self.host,'../outside')
        self.assertFalse((outside/'example.py').exists())


if __name__=='__main__':unittest.main()
