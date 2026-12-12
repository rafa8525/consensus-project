import json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import bridge

class Publication(unittest.TestCase):
    def test_codes(self):
        for kind, reason, expected in [
            ('fitness_tracking_verifier','STALE','STALE'),
            ('fitness_tracking_verifier','private',None),
            ('health_connect_cloud_cycle','CLOUD_EXIT_2','CLOUD_EXIT_2'),
            ('health_connect_cloud_cycle','STALE',None),
            ('health_master','MISSING',None)]:
            with tempfile.TemporaryDirectory() as d:
                state=Path(d)/'state.json'
                state.write_text(json.dumps({'results':[dict(component=kind,status='execution_failure',reason_code=reason,stderr='private',returncode=1)]}))
                with patch.dict(bridge.ACS_STATE_FILES,{'ACS-03':state}):
                    out=bridge.public_diagnostics('ACS-03',bridge.agent_diagnostics('ACS-03'))
                    self.assertNotIn('private',repr(out))
                    self.assertEqual(out['components'][0].get('reason_code'),expected)
    def test_warning(self):
        with patch.object(bridge,'run',side_effect=[dict(ok=False,returncode=1),dict(ok=True,returncode=0)]),patch.object(bridge.time,'sleep') as delay:
            out=bridge.heal_infrastructure_after_sync({'ok':True})['outcomes']
            self.assertEqual(len(out['ACS-04']),1)
            self.assertFalse(out['ACS-04'][0]['ok'])
            self.assertTrue(out['ACS-05'][0]['ok'])
            delay.assert_not_called()
    def test_failed_sync(self):
        with patch.object(bridge,'run') as launch:
            self.assertFalse(bridge.heal_infrastructure_after_sync({'ok':False})['attempted'])
            launch.assert_not_called()
    def test_bounded(self):
        with patch.object(bridge,'run',return_value=dict(ok=False,returncode=3)),patch.object(bridge.time,'sleep'):
            out=bridge.heal_infrastructure_after_sync({'ok':True})['outcomes']
            self.assertEqual([len(out[k]) for k in ('ACS-04','ACS-05')],[2,2])
if __name__=='__main__': unittest.main()
