"""Run from root of a disposable source checkout with python -B -m unittest discover -s tests -p test_acs_safety.py."""
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch
from types import SimpleNamespace
from tempfile import TemporaryDirectory
import json
from datetime import datetime, timezone
from agents import run_acs_cycle as runner
from agents.infrastructure_guardian import InfrastructureGuardian
from tools import fitness_tracking_verifier as fitness

class Safety(TestCase):
    def test_guardian(self):
        for line, expected in [(' M memory/logs/a','healthy'),(' M agents/a','warning'),
                               ('D  memory/logs/a','warning'), ('UU memory/logs/a','warning'),
                               ('R  memory/logs/a -> agents/b','warning'),('M  memory/state/f','warning')]:
            with self.subTest(line=line):
                obj=Mock()
                obj.git.side_effect=[SimpleNamespace(stdout='test'), SimpleNamespace(stdout=line+'\n',returncode=0)]
                InfrastructureGuardian.check_git_status(obj)
                self.assertEqual(obj.add.call_args.args[0], expected)
                self.assertEqual(obj.git.call_count, 2)

    def test_records(self):
        with TemporaryDirectory() as d, patch.object(fitness,'SOURCE',Path(d)/'synthetic'):
            t=datetime.now(timezone.utc)
            row={'steps':1,'timestamp':t.isoformat()}
            for bad in [dict(row,steps=10**400), dict(row,timestamp='0001-01-01T00:00:00+23:00')]:
                with self.subTest(case=bad['timestamp']):
                    fitness.SOURCE.write_text(json.dumps(bad)+'\n')
                    self.assertFalse(fitness.check_files(t))
                    with fitness.SOURCE.open('a') as out:
                        print(json.dumps(row),file=out)
                    self.assertTrue(fitness.check_files(t))

    def test_missing_cloud(self):
        with TemporaryDirectory() as d, patch.object(runner.subprocess,'run') as launch:
            result=runner.run_process('health_connect_cloud_cycle',Path(d)/'absent')
            self.assertEqual(result.get('reason_code'),'CLOUD_SCRIPT_UNAVAILABLE')
            self.assertFalse(result['ok'])
            launch.assert_not_called()

    def test_verifier_categories(self):
        for message, reason in [('FAIL: genuine fitness measurements are stale','STALE'),
                                ('FAIL: genuine fitness input missing','MISSING'),
                                ('unrecognized private text','UNKNOWN')]:
            with self.subTest(reason=reason),patch.object(runner.subprocess,'run',return_value=SimpleNamespace(stdout=message,stderr='private',returncode=1)):
                result=runner.run_process('fitness_tracking_verifier',Path('dummy'))
                self.assertEqual(result.get('reason_code'),reason)
                self.assertNotIn('private',repr(result))
                self.assertFalse(result['ok'])
