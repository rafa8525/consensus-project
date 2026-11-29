"""Run original gateway acceptance with network and resource leak guards."""
import argparse
import gc
import importlib.metadata
import json
import os
from pathlib import Path
import sys
import unittest
import warnings

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--regression-only', action='store_true')
    args = parser.parse_args()
    attempts = []
    unraisable = []
    def guard(event, arguments):
        if event in {'socket.connect', 'socket.getaddrinfo', 'socket.gethostbyname', 'socket.gethostbyaddr', 'socket.sendto', 'socket.sendmsg'}:
            attempts.append(event)
            raise RuntimeError('Network is forbidden during gateway acceptance')
    sys.addaudithook(guard)
    if any(os.environ.get(key) for key in ('OPENAI_API_KEY', 'OPENAI_ADMIN_KEY', 'AZURE_OPENAI_API_KEY', 'GITHUB_TOKEN', 'GH_TOKEN')):
        raise RuntimeError('Unexpected credential in acceptance environment')
    os.environ['OPENAI_AGENTS_DISABLE_TRACING'] = '1'
    previous = sys.unraisablehook
    sys.unraisablehook = lambda event: unraisable.append(type(event.exc_value).__name__)
    try:
        with warnings.catch_warnings(record=True) as captured:
            warnings.simplefilter('always', ResourceWarning)
            tests = unittest.defaultTestLoader.discover(str(ROOT), pattern='test_*.py')
            result = unittest.TextTestRunner(verbosity=1, warnings=None).run(tests)
            if not result.wasSuccessful() or result.testsRun != 104 or result.skipped or result.expectedFailures:
                raise RuntimeError('Original regression suite not fully successful')
            if not args.regression_only:
                import agents
                if importlib.metadata.version('openai-agents') != '0.26.0':
                    raise RuntimeError('Wrong SDK version')
                if not Path(agents.__file__).resolve().is_relative_to(Path(sys.prefix).resolve()):
                    raise RuntimeError('SDK did not load from isolated virtual environment')
                from verify_sdk import main as verify
                verify()
                from flexible_gateway import FlexibleSDKGateway
                import tempfile
                with tempfile.TemporaryDirectory() as tmp:
                    g = FlexibleSDKGateway(tmp)
                    objective = 'prepare morning briefing and track appointments and track bills'
                    assert g.submit('fixture-reader', 'flex-sdk', objective) == 'queued'
                    assert g.work('flex-sdk', inject_failure=True) == 'recoverable'
                    g = FlexibleSDKGateway(tmp)
                    assert g.work('flex-sdk') == 'fixture_verified'
                    receipt = g.status('fixture-reader', 'flex-sdk')['result']
                    assert receipt['roles'] == 55 and receipt['reused'] == 54
                    assert receipt['plan'] == ['appointment', 'bill', 'briefing']
                    assert receipt['live_complete'] is False
                    assert receipt['sdk_evidence'] == {'sdk_version':'0.26.0','sdk_roles':55,'handoffs':1,'tool_calls':1,'mode':'scripted_synthetic'}
                    assert g.work('flex-sdk') == 'not_claimed'
                    g.stop('fixture-admin')
                    assert g.submit('fixture-reader', 'new', objective) == 'stopped'
                    print(json.dumps({'status':'FLEXIBLE_SDK_ACCEPTANCE_PASSED','plan':receipt['plan'],'sdk_evidence':receipt['sdk_evidence'],'reused':receipt['reused']},sort_keys=True))
                from natural_gateway import NaturalSDKGateway
                with tempfile.TemporaryDirectory() as tmp:
                    g = NaturalSDKGateway(tmp)
                    prompt = 'Review my upcoming appointments, check which bills need attention, and give me a morning briefing.'
                    assert g.submit('fixture-reader', 'natural', prompt) == 'queued'
                    assert g.work('natural', inject_failure=True) == 'recoverable'
                    g = NaturalSDKGateway(tmp)
                    assert g.work('natural') == 'fixture_verified'
                    receipt = g.status('fixture-reader', 'natural')['result']
                    assert receipt['roles'] == 55 and receipt['reused'] == 54
                    assert receipt['plan'] == ['appointment', 'bill', 'briefing']
                    assert receipt['live_complete'] is False
                    assert receipt['sdk_evidence'] == {'sdk_version':'0.26.0','sdk_roles':55,'handoffs':1,'tool_calls':1,'mode':'scripted_synthetic'}
                    assert g.work('natural') == 'not_claimed'
                    g.stop('fixture-admin')
                    assert g.submit('fixture-reader', 'new', prompt) == 'stopped'
                    print(json.dumps({'status':'NATURAL_SDK_ACCEPTANCE_PASSED','plan':receipt['plan'],'sdk_evidence':receipt['sdk_evidence'],'reused':receipt['reused']},sort_keys=True))
            del tests, result
            gc.collect()
            resource_warnings = sum(issubclass(w.category, ResourceWarning) for w in captured)
            if attempts or unraisable or resource_warnings:
                raise RuntimeError(f'Guard failure: network_attempts={len(attempts)}, unraisable={len(unraisable)}, resource_warnings={resource_warnings}')
            print(json.dumps({'status': 'REGRESSION_ONLY_PASSED' if args.regression_only else 'COMBINED_GATEWAY_ACCEPTANCE_PASSED', 'regression_tests': 104, 'resource_warnings': resource_warnings, 'unraisable': len(unraisable), 'network_attempts': len(attempts), 'live_agents': 0, 'paid_model_calls': 0}, sort_keys=True))
    finally:
        sys.unraisablehook = previous

if __name__ == '__main__':
    main()
