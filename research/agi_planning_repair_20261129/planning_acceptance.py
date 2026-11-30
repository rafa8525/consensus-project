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
            if not result.wasSuccessful() or result.testsRun != 163 or result.skipped or result.expectedFailures:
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
                from learning_gateway import LearningSDKGateway
                with tempfile.TemporaryDirectory() as tmp:
                    g = LearningSDKGateway(tmp)
                    prompt = 'Show me my upcoming appointments.'
                    assert g.submit('fixture-reader', 'learning', prompt) == 'queued'
                    assert g.work('learning', inject_failure=True) == 'recoverable'
                    g = LearningSDKGateway(tmp)
                    assert g.work('learning') == 'fixture_verified'
                    receipt = g.status('fixture-reader', 'learning')['result']
                    assert receipt['sdk_evidence']['sdk_version'] == '0.26.0'
                    assert receipt['roles'] == 55 and receipt['reused'] == 54
                    g = LearningSDKGateway(tmp)
                    report = g.learning_report('fixture-reader')
                    assert report['goals']['track appointments'] == {'completed':1,'failed':0,'stopped':0,'retries':1}
                    assert report['proposals'][0]['status'] == 'review_required'
                    assert report['automatic_changes'] is False
                    assert g.learning_report('fixture-other')['goals'] == {}
                    print(json.dumps({'status':'LEARNING_SDK_ACCEPTANCE_PASSED','report':report,'sdk_evidence':receipt['sdk_evidence']},sort_keys=True))
                from improvement_evaluator import EvaluationSDKGateway
                with tempfile.TemporaryDirectory() as tmp:
                    g=EvaluationSDKGateway(tmp)
                    assert g.submit('fixture-reader','evaluation','Show me my upcoming appointments.')=='queued'
                    assert g.work('evaluation',inject_failure=True)=='recoverable'
                    assert g.work('evaluation')=='fixture_verified'
                    g=EvaluationSDKGateway(tmp)
                    receipt=g.evaluate_improvement('fixture-reader')
                    assert receipt['status']=='review_required' and not receipt['automatic_changes']
                    assert all(x['equivalent_fixture_results'] for x in receipt['scenarios'])
                    print(json.dumps({'status':'IMPROVEMENT_EVALUATION_PASSED','receipt':receipt},sort_keys=True))
                from crash_cycle import CycleSDKGateway
                with tempfile.TemporaryDirectory() as tmp:
                    g=CycleSDKGateway(tmp)
                    assert g.submit('fixture-reader','cycle','Show me my upcoming appointments.')=='queued'
                    assert g.work('cycle',inject_failure=True)=='recoverable'
                    assert g.work('cycle')=='fixture_verified'
                    receipt=g.improvement_cycle('fixture-reader')
                    assert receipt['status']=='rejected' and not receipt['automatic_changes']
                    assert all(x['equivalent_recovered_results'] and x['integrity_ok'] for x in receipt['scenarios'])
                    print(json.dumps({'status':'CRASH_CYCLE_ACCEPTANCE_PASSED','receipt':receipt},sort_keys=True))
                from read_optimization import evaluate
                receipt=evaluate()
                assert receipt["status"]=="review_required" and not receipt["automatic_changes"]
                print(json.dumps({"status":"READ_OPTIMIZATION_PASSED","receipt":receipt},sort_keys=True))
                from parallel_evaluation import evaluate as evaluate_parallel
                receipt=evaluate_parallel()
                assert receipt["status"]=="review_required"
                print(json.dumps({"status":"PARALLEL_EVALUATION_PASSED","receipt":receipt},sort_keys=True))
                from collaboration import evaluate as evaluate_collaboration
                receipt=evaluate_collaboration()
                assert receipt["messages"]==110 and receipt["replays"]==55 and receipt["conflicts_referred"]==1
                print(json.dumps({"status":"COLLABORATION_EVALUATION_PASSED","receipt":receipt},sort_keys=True))
                from unified_gateway import UnifiedSDKGateway
                with tempfile.TemporaryDirectory() as tmp:
                    g=UnifiedSDKGateway(tmp)
                    assert g.submit('fixture-reader','unified','Review my upcoming appointments, check which bills need attention, and give me a morning briefing.')=='queued'
                    assert g.work('unified',inject_failure=True)=='recoverable'
                    g=UnifiedSDKGateway(tmp)
                    assert g.work('unified')=='fixture_verified'
                    receipt=g.status('fixture-reader','unified')['result']
                    assert receipt['reused']==54 and receipt['parallel']['calls']==1 and receipt['collaboration']['messages']==110
                    assert receipt['plan']==['appointment','bill','briefing'] and not receipt['live_complete']
                    assert g.learning_report('fixture-reader')['proposals'][0]['status']=='review_required'
                    print(json.dumps({'status':'UNIFIED_SDK_ACCEPTANCE_PASSED','receipt':receipt},sort_keys=True))
                from recursive_gateway import RecursiveSDKGateway
                with tempfile.TemporaryDirectory() as tmp:
                    g=RecursiveSDKGateway(tmp)
                    assert g.submit('fixture-reader','recursive','Show me my upcoming appointments.')=='queued'
                    assert g.work('recursive',inject_failure=True)=='recoverable'
                    assert g.work('recursive')=='fixture_verified'
                    r=RecursiveSDKGateway(tmp).improvement_report('fixture-reader')
                    assert r['state']=='evaluated' and r['receipt']['decision']=={'batch':'rejected','read':'review_required'}
                    assert not r['receipt']['automatic_changes']
                    print(json.dumps({'status':'RECURSIVE_CYCLE_ACCEPTANCE_PASSED','receipt':r},sort_keys=True))
                from healing_gateway import HealingSDKGateway
                with tempfile.TemporaryDirectory() as tmp:
                    g=HealingSDKGateway(tmp)
                    assert g.submit('fixture-reader','healing','Show me my upcoming appointments.')=='queued'
                    assert g.work('healing',inject_failure=True)=='recoverable'
                    assert g.work('healing')=='fixture_verified'
                    r=HealingSDKGateway(tmp).improvement_report('fixture-reader')
                    assert r['state']=='evaluated' and r['attempts']==1
                    assert r['receipt']['decision']=={'batch':'rejected','read':'review_required'}
                    assert not r['receipt']['automatic_changes']
                    assert g.recover_evaluation('fixture-reader')=='evaluated'
                    print(json.dumps({'status':'HEALING_SDK_ACCEPTANCE_PASSED','receipt':r},sort_keys=True))
                from planning_gateway import PlanningSDKGateway
                with tempfile.TemporaryDirectory() as tmp:
                    g=PlanningSDKGateway(tmp)
                    tasks=['send report','gather evidence','write report']
                    proposal=g.propose_plan('fixture-reader',tasks)
                    assert proposal['proposal']==['gather evidence','write report','send report']
                    assert proposal['state']=='review_required' and not proposal['automatic_changes']
                    assert g.submit('fixture-reader','planning-sdk','Show me my upcoming appointments.')=='queued'
                    assert g.work('planning-sdk')=='fixture_verified'
                    receipt=g.status('fixture-reader','planning-sdk')['result']
                    assert receipt['roles']==55 and receipt['sdk_evidence']['sdk_version']=='0.26.0'
                    assert not receipt['live_complete']
                    assert PlanningSDKGateway(tmp).propose_plan('fixture-reader',list(reversed(tasks)))==proposal
                    g.stop('fixture-admin')
                    try: g.propose_plan('fixture-reader',tasks)
                    except PermissionError: pass
                    else: raise AssertionError('stop bypass')
                    print(json.dumps({'status':'PLANNING_SDK_ACCEPTANCE_PASSED','proposal':proposal,'sdk_evidence':receipt['sdk_evidence']},sort_keys=True))
            del tests, result
            gc.collect()
            resource_warnings = sum(issubclass(w.category, ResourceWarning) for w in captured)
            if attempts or unraisable or resource_warnings:
                raise RuntimeError(f'Guard failure: network_attempts={len(attempts)}, unraisable={len(unraisable)}, resource_warnings={resource_warnings}')
            print(json.dumps({'status': 'REGRESSION_ONLY_PASSED' if args.regression_only else 'COMBINED_GATEWAY_ACCEPTANCE_PASSED', 'regression_tests': 163, 'resource_warnings': resource_warnings, 'unraisable': len(unraisable), 'network_attempts': len(attempts), 'live_agents': 0, 'paid_model_calls': 0}, sort_keys=True))
    finally:
        sys.unraisablehook = previous

if __name__ == '__main__':
    main()
