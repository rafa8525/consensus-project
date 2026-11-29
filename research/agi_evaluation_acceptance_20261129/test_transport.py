import unittest,tempfile,json
from execution_gateway import Gateway,OBJECTIVE
from transport import Transport
class TransportTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.g=Gateway(self.tmp.name); self.t=Transport(self.g); self.auth='Bearer fixture-reader'; self.body=json.dumps({'id':'one','objective':OBJECTIVE}).encode()
    def req(self,m='POST',p='/tasks',a=None,b=None): return self.t.request(m,p,self.auth if a is None else a,self.body if b is None else b)
    def test_end_to_end(self):
        self.assertEqual(self.req()[0],200); self.assertEqual(self.g.work('one'),'fixture_verified'); self.assertEqual(self.req('GET','/tasks/one',b=b'')[2]['state'],'fixture_verified')
    def test_duplicate(self):
        self.req(); self.req(); self.assertEqual(self.g.status('fixture-reader','one')['attempts'],0)
        with self.g.tx() as db: self.assertEqual(db.execute('select count(*) from jobs').fetchone()[0],1)
    def test_owner(self):
        self.req(); self.assertEqual(self.req('GET','/tasks/one','Bearer fixture-other',b'')[0],403)
    def test_auth(self):
        self.assertEqual(self.req(a='')[0],401); self.assertEqual(self.req(a='Bearer bad')[0],403)
    def test_schema(self):
        for b in [b'{}',b'[]',b'{"id":"one","id":"two","objective":"x"}',b'{"id":1,"objective":"x"}']:
            self.assertEqual(self.req(b=b)[0],400)
    def test_limit(self): self.assertEqual(self.req(b=b'x'*4097)[0],413)
    def test_no_admin_routes(self):
        for p in ['/work','/stop','/reconcile']: self.assertEqual(self.req(p=p)[0],404)
    def test_stop(self):
        self.g.stop('fixture-admin'); self.assertEqual(self.req()[0],409)
    def test_no_cache(self): self.assertEqual(self.req()[1]['Cache-Control'],'no-store')
