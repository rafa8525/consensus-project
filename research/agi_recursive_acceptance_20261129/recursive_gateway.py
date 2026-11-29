"""Bounded synthetic post-task evaluation; never modifies runtime code or policy."""
import json
from unified_gateway import UnifiedGateway, UnifiedSDKGateway
from improvement_evaluator import evaluate as batch_evaluate
from crash_cycle import evaluate_crashes
from read_optimization import evaluate as read_evaluate
VERSION='bounded-cycle-v1'

def experiment():
    batch=batch_evaluate(); crash=evaluate_crashes(); read=read_evaluate()
    return {'version':VERSION,'batch':batch,'crash':crash,'read':read,
            'decision':{'batch':'rejected' if crash['status']=='rejected' or batch['status']=='rejected' else 'review_required',
                        'read':read['status']},'automatic_changes':False,'synthetic_only':True}

class RecursiveMixin:
    def __init__(self,root):
        super().__init__(root)
        with self.tx() as db:
            db.execute('CREATE TABLE IF NOT EXISTS recursive_evidence(owner TEXT, version TEXT, job TEXT, state TEXT, receipt TEXT, PRIMARY KEY(owner,version))')
    def work(self,key,**kwargs):
        state=super().work(key,**kwargs)
        if state=='fixture_verified': self.evaluate_after_job(key)
        return state
    def evaluate_after_job(self,key):
        # Trusted worker only. One bounded cycle per owner/version, triggered by a verified retry.
        with self.tx() as db:
            if db.execute('SELECT stopped FROM control').fetchone()[0]: return 'stopped'
            row=db.execute("SELECT owner FROM jobs WHERE id=? AND state='fixture_verified' AND attempts>1",(key,)).fetchone()
            if not row: return 'not_eligible'
            owner=row[0]
            if not db.execute('INSERT OR IGNORE INTO recursive_evidence VALUES (?,?,?,\'running\',NULL)',(owner,VERSION,key)).rowcount: return 'already_claimed'
        try:
            receipt=experiment(); state='evaluated'
        except Exception:
            receipt=None; state='failed'
        with self.tx() as db:
            if db.execute('SELECT stopped FROM control').fetchone()[0]: state='stopped'; receipt=None
            db.execute('UPDATE recursive_evidence SET state=?,receipt=? WHERE owner=? AND version=? AND state=\'running\'',(state,json.dumps(receipt,sort_keys=True) if receipt else None,owner,VERSION))
        return state
    def improvement_report(self,token):
        owner=self.authenticate(token)
        with self.tx() as db:
            row=db.execute('SELECT job,state,receipt FROM recursive_evidence WHERE owner=? AND version=?',(owner,VERSION)).fetchone()
        return None if not row else {'job':row[0],'state':row[1],'receipt':json.loads(row[2]) if row[2] else None}

class RecursiveGateway(RecursiveMixin,UnifiedGateway): pass
class RecursiveSDKGateway(RecursiveMixin,UnifiedSDKGateway): pass
