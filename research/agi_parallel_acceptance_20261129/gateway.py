"""Bounded pull protocol. Host executes approved read calls; no credentials/network here."""
import sqlite3,json,sys
from pathlib import Path
from orchestrator import digest,canonical
from readonly_bridge import run
OPS=('policy','calendar','bills','packages')
class Gateway:
 def __init__(self,path):
  self.path=Path(path);self.path.mkdir(mode=0o700,exist_ok=True)
  self.db=sqlite3.connect(self.path/'gateway.db')
  self.db.execute('CREATE TABLE IF NOT EXISTS requests (op TEXT PRIMARY KEY, receipt TEXT)')
  with self.db:self.db.executemany('INSERT OR IGNORE INTO requests VALUES(?,NULL)',[(x,) for x in OPS])
 def close(self):self.db.close()
 def next(self):
  for op in OPS:
   if self.db.execute('SELECT receipt FROM requests WHERE op=?',(op,)).fetchone()[0] is None:return {'operation':op,'request_id':digest(['bounded-read-v1',op])}
  return None
 def accept(self,request,response):
  op=request.get('operation')
  if op not in OPS or request!={'operation':op,'request_id':digest(['bounded-read-v1',op])}:raise PermissionError('invalid request')
  if op=='policy':
   if response!={'roadmap_present':True,'bounded_policy_present':True,'single_prompt_protocol_present':True}:raise PermissionError('policy unavailable')
  elif type(response) is not dict or set(response)!={'count','more'} or type(response['count']) is not int or not 0<=response['count']<=50 or type(response['more']) is not bool:raise ValueError('invalid aggregate')
  blob=canonical(response)
  with self.db:
   old=self.db.execute('SELECT receipt FROM requests WHERE op=?',(op,)).fetchone()[0]
   if old is not None:
    if old!=blob:raise ValueError('conflicting receipt')
    return False
   if self.next()!=request:raise PermissionError('out of order')
   self.db.execute('UPDATE requests SET receipt=? WHERE op=?',(blob,op));return True
 def finish(self,observed):
  if self.next():raise RuntimeError('incomplete source retrieval')
  snap={k:json.loads(v) for k,v in self.db.execute('SELECT op,receipt FROM requests')}
  return run(self.path/'runtime',snap,observed)
if __name__=='__main__':
 g=Gateway(sys.argv[1]);print(json.dumps(g.next()));g.close()
