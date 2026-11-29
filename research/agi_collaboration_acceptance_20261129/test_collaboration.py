import unittest, tempfile, secrets, hmac, hashlib, sqlite3
from pathlib import Path
from collaboration import Mailbox, encode, evaluate
from adapter import ROLES
class CollaborationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.keys={r:secrets.token_bytes(32) for r in ROLES}; self.path=Path(self.tmp.name)/'msg.db'; self.box=Mailbox(self.path,self.keys)
    def send(self,v='accept',r=1):
        sig=hmac.new(self.keys['AGI-01'],encode('j','AGI-01','AGI-02',r,v),hashlib.sha256).hexdigest()
        return self.box.send('j','AGI-01','AGI-02',r,v,sig)
    def test_all_roles(self):
        r=evaluate(); self.assertEqual((r['roles'],r['messages'],r['replays'],r['conflicts_referred']),(55,110,55,1)); self.assertFalse(r['automatic_changes'])
    def test_restart_replay(self):
        self.assertTrue(self.send()); self.box=Mailbox(self.path,self.keys); self.assertFalse(self.send()); self.assertEqual(self.box.inbox('j','AGI-02',self.keys['AGI-02']),[('AGI-01',1,'accept')])
    def test_forgery(self):
        with self.assertRaises(PermissionError): self.box.send('j','AGI-01','AGI-02',1,'accept','0'*64)
    def test_reader(self):
        with self.assertRaises(PermissionError): self.box.inbox('j','AGI-02',self.keys['AGI-01'])
    def test_conflicting_replay(self):
        self.send(); self.assertRaises(ValueError,self.send,'reject')
    def test_round_limit(self): self.assertRaises(ValueError,self.send,'accept',3)
