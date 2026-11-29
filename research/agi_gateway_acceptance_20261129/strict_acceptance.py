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
            if not result.wasSuccessful() or result.testsRun != 85 or result.skipped or result.expectedFailures:
                raise RuntimeError('Original regression suite not fully successful')
            if not args.regression_only:
                import agents
                if importlib.metadata.version('openai-agents') != '0.26.0':
                    raise RuntimeError('Wrong SDK version')
                if not Path(agents.__file__).resolve().is_relative_to(Path(sys.prefix).resolve()):
                    raise RuntimeError('SDK did not load from isolated virtual environment')
                from verify_sdk import main as verify
                verify()
            del tests, result
            gc.collect()
            resource_warnings = sum(issubclass(w.category, ResourceWarning) for w in captured)
            if attempts or unraisable or resource_warnings:
                raise RuntimeError(f'Guard failure: network_attempts={len(attempts)}, unraisable={len(unraisable)}, resource_warnings={resource_warnings}')
            print(json.dumps({'status': 'REGRESSION_ONLY_PASSED' if args.regression_only else 'COMBINED_GATEWAY_ACCEPTANCE_PASSED', 'regression_tests': 85, 'resource_warnings': resource_warnings, 'unraisable': len(unraisable), 'network_attempts': len(attempts), 'live_agents': 0, 'paid_model_calls': 0}, sort_keys=True))
    finally:
        sys.unraisablehook = previous

if __name__ == '__main__':
    main()
