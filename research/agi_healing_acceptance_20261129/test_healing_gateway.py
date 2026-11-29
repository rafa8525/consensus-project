import fcntl, tempfile, unittest, sys, threading, time
from unittest.mock import patch
from healing_gateway import HealingGateway, HEALING_VERSION
PROMPT='Show me my upcoming appointments.'
class HealingTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.g=HealingGateway(self.tmp.name)
    def eligible(self):
        self.g.submit('fixture-reader','job',PROMPT)
        with self.g.tx() as db: db.execute("UPDATE jobs SET state='fixture_verified',attempts=2 WHERE id='job'")
    def test_actual_experiment(self):
        self.eligible(); self.assertEqual(self.g.evaluate_after_job('job'),'evaluated'); self.assertEqual(self.g.improvement_report('fixture-reader')['receipt']['decision']['batch'],'rejected')
    def test_interrupted_recovery(self):
        self.eligible()
        with self.g.tx() as db: db.execute('INSERT INTO healing_evidence VALUES (?,?,?,?,?,NULL)',('reader',HEALING_VERSION,'job','running',1))
        g=HealingGateway(self.tmp.name)
        with patch.object(g,'_run_experiment',return_value=('evaluated',{'automatic_changes':False})):
            self.assertEqual(g.recover_evaluation('fixture-reader'),'evaluated')
        r=g.improvement_report('fixture-reader'); self.assertEqual(r['attempts'],2); self.assertIn('interrupted',r['events']); self.assertIsNone(g.improvement_report('fixture-other'))
    def test_lock_blocks_duplicate(self):
        self.eligible()
        with open(self.g.root/'healing-reader.lock','a+b') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            self.assertEqual(self.g.evaluate_after_job('job'),'busy')
        self.assertIsNone(self.g.improvement_report('fixture-reader'))
    def test_bounded_retry(self):
        self.eligible()
        with patch.object(self.g,'_run_experiment',return_value=('failed',None)) as f:
            self.assertEqual(self.g.evaluate_after_job('job'),'failed'); self.assertEqual(self.g.recover_evaluation('fixture-reader'),'exhausted'); self.assertEqual(self.g.recover_evaluation('fixture-reader'),'exhausted'); self.assertEqual(f.call_count,2)
    def test_active_stop(self):
        self.eligible(); results=[]
        with patch.object(self.g,'_command',return_value=[sys.executable,'-I','-c','import time; time.sleep(30)']):
            t=threading.Thread(target=lambda:results.append(self.g.evaluate_after_job('job'))); t.start()
            try:
                deadline=time.monotonic()+5
                while self.g.improvement_report('fixture-reader') is None and time.monotonic()<deadline: time.sleep(.01)
                self.g.stop('fixture-admin')
            finally: t.join(5)
            self.assertFalse(t.is_alive()); self.assertEqual(results,['stopped']); self.assertIsNone(self.g.improvement_report('fixture-reader')['receipt'])
    def test_timeout(self):
        self.eligible()
        with patch('healing_gateway.TIMEOUT_SECONDS',.05),patch.object(self.g,'_command',return_value=[sys.executable,'-I','-c','import time; time.sleep(30)']):
            self.assertEqual(self.g.evaluate_after_job('job'),'timeout')
        self.assertEqual(self.g.improvement_report('fixture-reader')['attempts'],1)
