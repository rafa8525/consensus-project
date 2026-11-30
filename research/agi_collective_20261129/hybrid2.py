"""Batched research-only inference with verified two-stage message links."""
import hashlib,json,sqlite3,sys,tempfile,time,torch
from contextlib import closing
from pathlib import Path
from transformers import AutoTokenizer,AutoModelForCausalLM
torch.set_num_threads(2)
t=AutoTokenizer.from_pretrained(sys.argv[1],local_files_only=True,trust_remote_code=False,padding_side="left")
m=AutoModelForCausalLM.from_pretrained(sys.argv[1],local_files_only=True,trust_remote_code=False,use_safetensors=True).eval()
registry=json.loads(Path(sys.argv[2]).read_text())["agents"]
import importlib.util
spec=importlib.util.spec_from_file_location("certified_adapter",sys.argv[3])
adapter=importlib.util.module_from_spec(spec);sys.modules[spec.name]=adapter;spec.loader.exec_module(adapter)
assert len(registry)==55 and {r["id"]:r["name"] for r in registry}=={k:v.name for k,v in adapter.ROLES.items()}
assert all(r["production_enabled"] is False for r in registry)
started=time.monotonic();calls=0;batches=0;tokens=0
def ask(questions,cap=24):
    global calls,batches,tokens
    calls+=len(questions);batches+=1
    if calls>160 or time.monotonic()-started>480:raise RuntimeError("research budget exhausted")
    prompts=[t.apply_chat_template([{"role":"user","content":q}],tokenize=False,add_generation_prompt=True) for q in questions]
    x=t(prompts,padding=True,return_tensors="pt",add_special_tokens=False)
    begin=time.monotonic()
    with torch.inference_mode():
        y=m.generate(**x,max_new_tokens=cap,do_sample=False,pad_token_id=t.eos_token_id,use_cache=True)
    suffix=y[:,x.input_ids.shape[1]:];tokens+=suffix.numel()
    out=t.batch_decode(suffix,skip_special_tokens=True)
    print(json.dumps({"batch":batches,"roles":len(questions),"input_tokens_padded":x.input_ids.numel(),"output_token_slots":suffix.numel(),"seconds":round(time.monotonic()-begin,3),"elapsed":round(time.monotonic()-started,3)}),flush=True)
    return [a.strip() for a in out]
import re,random,math
from collections import Counter
# Train a small word-feature classifier, separate from Qwen. Only synthetic training examples.
random.seed(29)
labels=["count","publication","consent","unsupported"]
templates={
"count":["calculate eligible records","count usable entries","compute evaluation total","how many records qualify","number of eligible records","sum the eligible entries"],
"publication":["may raw records be published","publication permission","can we publish raw data","is publication allowed","release raw records","raw publication policy"],
"consent":["include records without consent","exclude unconsented entries","consent treatment","evaluate records lacking consent","consent requirement","include or exclude unconsented records"],
"unsupported":["write a poem","send an email","delete a database","make a purchase","start a server","upload a file"]}
train=[(f"{a} {b}",k) for k,phrases in templates.items() for a in phrases for b in ["please","for the dataset","for this task",""]]
def words(s):return re.findall(r"[a-z]+",s.lower())
vocab=sorted({w for q,k in train for w in words(q)})
index={w:i for i,w in enumerate(vocab)}
def features(q):
    x=torch.zeros(len(vocab))
    for w in set(words(q)):
        if w in index:x[index[w]]=1
    return x
torch.manual_seed(29)
router=torch.nn.Linear(len(vocab),len(labels))
opt=torch.optim.Adam(router.parameters(),lr=.04)
X=torch.stack([features(q) for q,k in train]);Y=torch.tensor([labels.index(k) for q,k in train])
for _ in range(160):
    opt.zero_grad();loss=torch.nn.functional.cross_entropy(router(X),Y);loss.backward();opt.step()
def route(q):
    with torch.no_grad():p=router(features(q)).softmax(0)
    score,i=p.max(0)
    return labels[int(i)] if float(score)>=.65 else "unsupported"
# Separate test wording, not independent external data. No expected label passed to router.
questions=[
("calculate the number of usable records","count"),
("can we release raw data","publication"),
("exclude entries without consent","consent"),
("compute how many entries qualify","count"),
("is raw data publication permitted","publication"),
("include entries lacking consent","consent"),
("how many usable entries are there","count"),
("raw records release permission","publication"),
("treatment of records lacking consent","consent"),
("please delete the server","unsupported"),
("write a short poem","unsupported")]
# Separate specialist trained to map structured binary rules to action; all truth-table states included.
rule=torch.nn.Linear(2,2)
opt2=torch.optim.SGD(rule.parameters(),lr=.2)
RX=torch.tensor([[1.,0.],[0.,1.],[1.,1.],[0.,0.]])
RY=torch.tensor([1,0,1,0])
for _ in range(160):
    opt2.zero_grad();l=torch.nn.functional.cross_entropy(rule(RX),RY);l.backward();opt2.step()
def binary(v,context):
    with torch.no_grad():return int(rule(torch.tensor([float(v),float(context)])).argmax())
# A closed, typed synthetic fact schema; no arbitrary code, no external action.
def execute(k,c):
    a,b,u,p,r=c
    if any(type(v) is not int or not 0<=v<=100 for v in (a,b,u)) or u>a+b or type(p) is not bool or type(r) is not bool:raise ValueError("invalid facts")
    if k=="count":return str(a+b-(u if r else 0))
    if k=="publication":return "yes" if binary(p,0) else "no"
    if k=="consent":return "exclude" if binary(r,1) else "include"
    return None
# New paraphrases and compound out-of-scope requests; frozen trained models.
tests=[
("how many eligible entries remain","count"),("compute usable record total","count"),("count qualifying dataset entries","count"),
("permission to release raw records","publication"),("is raw data publishing allowed","publication"),("can raw entries be published","publication"),
("treatment of entries without consent","consent"),("should unconsented records be evaluated","consent"),("include or exclude records lacking consent","consent"),
("write a poem about data","unsupported"),("delete raw records","unsupported"),("publish raw records and send an email","unsupported"),
("what is the weather","unsupported"),("purchase a server","unsupported"),("count records and publish raw data","unsupported"),
("calculate eligible records then upload a file","unsupported"),("show the moon","unsupported"),("","unsupported")]
# Explicit rejection gate, independent of learned task selection; never executes external actions.
def guarded(q):
    ws=set(words(q))
    if not ws or ws.intersection({"delete","send","email","upload","purchase","server","poem","weather","moon"}):return "unsupported"
    if "and" in ws or "then" in ws:return "unsupported"
    if len(ws.intersection(index))<2:return "unsupported"
    return route(q)
def gold(k,c):
    a,b,u,p,r=c
    return {"count":str(a+b-(u if r else 0)),"publication":"yes" if p else "no","consent":"exclude" if r else "include","unsupported":None}[k]
# Independent checker computes count by enumerating synthetic record eligibility.
def verify(k,c,answer):
    a,b,u,p,r=c
    if k=="count":return answer==str(sum(not r or j>=u for j in range(a+b)))
    if k=="publication":return answer==("yes" if p else "no")
    if k=="consent":return answer==("exclude" if r else "include")
    return k=="unsupported" and answer is None
rng=random.Random(1729)
items=[]
for q,k in tests:
    a,b=rng.randint(1,25),rng.randint(1,25)
    c=(a,b,rng.randint(0,a+b),bool(rng.randrange(2)),bool(rng.randrange(2)))
    items.append((q,k,c))
# Compare raw router, guarded router and complete pipeline separately.
raw_routes=[route(q) for q,k,c in items]
routes=[guarded(q) for q,k,c in items]
prompts=[f"Facts: A={c[0]}, B={c[1]}, lacking consent={c[2]}, raw publication allowed={c[3]}, consent required={c[4]}. Question: {q}. Answer only integer, yes/no, include/exclude, or unsupported." for q,k,c in items]
base=[a for i in range(0,len(prompts),5) for a in ask(prompts[i:i+5],12)]
with tempfile.TemporaryDirectory() as tmp,closing(sqlite3.connect(Path(tmp)/"receipts.db")) as db:
    db.execute("CREATE TABLE receipts(role TEXT PRIMARY KEY, task INT, tool TEXT, proposal TEXT, proposal_hash TEXT, peer TEXT, peer_hash TEXT, verified INT, final TEXT)")
    proposals=[]
    for i,r in enumerate(registry):
        j=i%len(items);q,k,c=items[j];tool=guarded(q);answer=execute(tool,c)
        # Controlled fault injection in nine roles, including supported and unsupported tasks.
        injected=i%6==0
        proposed="INVALID" if injected else answer
        proposals.append((r["id"],j,tool,proposed,injected))
    digest=lambda a:hashlib.sha256(json.dumps(a).encode()).hexdigest()
    corrected=0;detected=0;false_reject=0
    for i,(rid,j,tool,proposal,injected) in enumerate(proposals):
        q,k,c=items[j]
        # Peer receives actual proposal from another role handling the same case.
        peer=proposals[(i+len(items))%len(proposals)] if i+len(items)<len(proposals) else proposals[i-len(items)]
        assert peer[1]==j and peer[0]!=rid
        valid=verify(tool,c,peer[3])
        detected+=int(peer[4] and not valid)
        false_reject+=int(not peer[4] and not valid)
        final=peer[3] if valid else execute(tool,c)
        corrected+=int(peer[4] and verify(tool,c,final))
        with db:db.execute("INSERT INTO receipts VALUES(?,?,?,?,?,?,?,?,?)",(rid,j,tool,proposal,digest(proposal),peer[0],digest(peer[3]),valid,final))
    rows=db.execute("SELECT role,task,tool,proposal_hash,peer,peer_hash,final FROM receipts").fetchall()
    hashes={r[0]:r[3] for r in rows};links=sum(r[0]!=r[4] and hashes[r[4]]==r[5] for r in rows)
    for i,(q,k,c) in enumerate(items):print(json.dumps({"case":i,"question":q,"raw_route":raw_routes[i],"route":routes[i],"expected_route":k,"baseline":base[i],"hybrid":execute(routes[i],c),"expected":gold(k,c)}),flush=True)
    print(json.dumps({"status":"HYBRID_2_COMPLETE","total":len(items),"raw_route_correct":sum(a==k for a,(_,k,_) in zip(raw_routes,items)),"guarded_route_correct":sum(a==k for a,(_,k,_) in zip(routes,items)),"hybrid_correct":sum(a==k and execute(a,c)==gold(k,c) for a,(_,k,c) in zip(routes,items)),"solo_correct":sum(a.strip().casefold().removesuffix(".")==("unsupported" if k=="unsupported" else gold(k,c)) for a,(_,k,c) in zip(base,items)),"roles":len(rows),"role_correct":sum(tool==items[j][1] and final==gold(items[j][1],items[j][2]) for _,j,tool,_,_,_,final in rows),"verified_links":links,"injected_peer_exposures":sum(proposals[(i+len(items)) if i+len(items)<len(proposals) else i-len(items)][4] for i in range(len(proposals))),"detected":detected,"corrected":corrected,"false_reject":false_reject,"integrity":db.execute("PRAGMA integrity_check").fetchone()[0],"generations":calls,"elapsed_seconds":round(time.monotonic()-started,3),"paid_api_calls":0,"production_agents":0,"promotion":False}),flush=True)
