from unittest import TestCase
from unittest.mock import Mock, patch
from types import SimpleNamespace
from pathlib import Path
from agents import run_acs_cycle as runner
from agents.infrastructure_guardian import InfrastructureGuardian

class Boundary(TestCase):
    def test_git_failure(self):
        obj=Mock()
        obj.git.return_value=SimpleNamespace(stdout='',returncode=128)
        finding=SimpleNamespace(repaired=False)
        InfrastructureGuardian.maybe_push(obj,finding,'sample')
        self.assertFalse(finding.repaired)
        self.assertEqual(obj.git.call_count,1)
        self.assertIn('failed',finding.repair_message)

    def test_verify_stdout(self):
        proof='PASS: recent timestamped fitness measurements found'
        for message in ('','FAIL',proof+'\n'+proof,'FAIL\n'+proof,proof):
            with self.subTest(message=message), patch.object(runner.subprocess,'run',return_value=SimpleNamespace(stdout=message,stderr='',returncode=0)):
                actual=runner.run_process('fitness_tracking_verifier',Path('fixture'))
                self.assertEqual(actual['ok'],message==proof)

    def test_cloud_exit_two(self):
        with patch.object(runner.subprocess,'run',return_value=SimpleNamespace(stdout='',stderr='private',returncode=2)):
            result=runner.run_process('health_connect_cloud_cycle',Path(__file__))
            self.assertEqual(result.get('reason_code'),'CLOUD_EXIT_2')
            self.assertNotIn('private',repr(result))
