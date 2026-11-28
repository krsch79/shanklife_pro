import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class MaintenanceSchedulerTests(unittest.TestCase):
    def test_both_runners_check_local_and_global_before_importing_app(self):
        source = Path(__file__).resolve().parents[1]
        for script in ['sync_trackman.py', 'run_scheduled_golfbox_bookings.py']:
            for local, configured in [(True, False), (False, True), (False, False)]:
                with self.subTest(script=script, local=local, configured=configured), tempfile.TemporaryDirectory() as directory:
                    root = Path(directory)
                    (root / 'scripts').mkdir(); (root / 'instance').mkdir()
                    (root / 'scripts' / script).write_text((source / 'scripts' / script).read_text())
                    (root / 'app.py').write_text("raise RuntimeError('synthetic_app_import_forbidden')\n")
                    global_flag = root / 'global-security-maintenance'
                    if local: (root / 'instance' / 'maintenance.lock').touch()
                    if configured: global_flag.touch()
                    env = {**os.environ, 'SHANKLIFE_MAINTENANCE_FILE': str(global_flag)}
                    result = subprocess.run([sys.executable, str(root / 'scripts' / script)], env=env, capture_output=True, text=True, timeout=10)
                    if local or configured:
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertIn('deferred during maintenance', result.stdout)
                        self.assertNotIn('synthetic_app_import_forbidden', result.stderr)
                    else:
                        self.assertNotEqual(result.returncode, 0)
                        self.assertIn('synthetic_app_import_forbidden', result.stderr)

    def test_golfbox_runner_does_not_import_app_or_connect_during_maintenance(self):
        with tempfile.TemporaryDirectory() as directory:
            flag = Path(directory) / 'maintenance.lock'
            flag.touch()
            env = {**os.environ, 'SHANKLIFE_MAINTENANCE_FILE': str(flag), 'DATABASE_URL': 'invalid-database://must-not-connect'}
            result = subprocess.run([sys.executable, 'scripts/run_scheduled_golfbox_bookings.py'], env=env, capture_output=True, text=True, cwd=Path(__file__).resolve().parents[1], timeout=10)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertIn('deferred during maintenance',result.stdout)
