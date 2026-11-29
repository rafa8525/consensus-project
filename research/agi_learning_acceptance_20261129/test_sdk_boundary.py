import tempfile, unittest
from unittest.mock import patch
from sdk_bridge import SDKGateway
from execution_gateway import OBJECTIVE
class SDKBoundary(unittest.TestCase):
    def test_no_fallback_on_sdk_failure(self):
        with tempfile.TemporaryDirectory() as p:
            g=SDKGateway(p); g.submit('fixture-reader','job',OBJECTIVE)
            with patch('sdk_bridge.sdk_evidence',side_effect=ImportError('SDK missing')), patch('sdk_bridge.run') as fallback:
                self.assertEqual(g.work('job'),'recoverable')
                self.assertEqual(g.work('job'),'failed')
                fallback.assert_not_called()
            self.assertIsNone(g.status('fixture-reader','job')['result'])
