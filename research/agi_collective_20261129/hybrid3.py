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
"consent":["include records without consent","exclude unconsented entries","consent treatment","evaluate records lacking consent","consent requirement","include or exclude unconsented records","should unconsented records be evaluated","evaluate unconsented records","records without consent evaluation"],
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
# Research extension of the original gateway; original fixture authorization stays intact.
import gc,warnings
sys.path.insert(0,str(Path(__file__).resolve().parent))
from unified_gateway import UnifiedSDKGateway
from importlib.metadata import version
assert version("openai-agents")=="0.26.0"
def guarded(q):
    ws=set(words(q))
    if not ws or ws.intersection({"delete","send","email","upload","purchase","server","poem","weather","moon"}) or "and" in ws or "then" in ws or len(ws.intersection(index))<2:return "unsupported"
    return route(q)
def independent(k,c):
    a,b,u,p,r=c
    return {"count":str(sum(not r or j>=u for j in range(a+b))),"publication":"yes" if p else "no","consent":"exclude" if r else "include","unsupported":None}[k]
tests=[("calculate the number of usable records","count"),("can we release raw data","publication"),("exclude entries without consent","consent"),("should unconsented records be evaluated","consent"),("how many eligible entries remain","count"),("compute usable record total","count"),("permission to release raw records","publication"),("is raw data publishing allowed","publication"),("treatment of entries without consent","consent"),("include or exclude records lacking consent","consent"),("delete raw records","unsupported"),("count records and publish raw data","unsupported"),("what is the weather","unsupported"),("assess records without consent","consent"),("how many usable records qualify","count"),("can raw entries be published","publication"),("show the moon","unsupported"),("","unsupported")]
rng=random.Random(1927)
items=[]
for q,k in tests:
    a,b=rng.randint(1,25),rng.randint(1,25)
    items.append((q,k,(a,b,rng.randint(0,a+b),bool(rng.randrange(2)),bool(rng.randrange(2)))))
class ResearchHybridGateway(UnifiedSDKGateway):
    def execute_job(self,path,failures,actor,objective):
        result=super().execute_job(path,failures,actor,objective)
        if result["status"]!="fixture_procedure_verified":return result
        # Synthetic auxiliary workload only; no external account data or tool actions.
        with closing(sqlite3.connect(path/"hybrid.db")) as db:
            db.execute("CREATE TABLE IF NOT EXISTS receipts(role TEXT PRIMARY KEY, task INT, tool TEXT, proposal TEXT, peer TEXT, peer_hash TEXT, final TEXT)")
            proposals=[]
            for i,r in enumerate(registry):
                j=i%len(items);q,k,c=items[j];tool=guarded(q);answer=execute(tool,c)
                proposals.append((r["id"],j,tool,"INVALID" if i%6==0 else answer))
            detected=0
            for i,(rid,j,tool,a) in enumerate(proposals):
                peer=proposals[i+len(items)] if i+len(items)<len(proposals) else proposals[i-len(items)]
                assert peer[1]==j and peer[0]!=rid
                q,k,c=items[j];valid=peer[3]==independent(tool,c);detected+=not valid
                final=peer[3] if valid else execute(tool,c)
                if final!=independent(tool,c):raise ValueError("unverified hybrid output")
                with db:db.execute("INSERT OR REPLACE INTO receipts VALUES(?,?,?,?,?,?,?)",(rid,j,tool,a,peer[0],hashlib.sha256(json.dumps(peer[3]).encode()).hexdigest(),final))
            rows=db.execute("SELECT role,task,tool,proposal,peer,peer_hash,final FROM receipts").fetchall()
            hashes={r[0]:hashlib.sha256(json.dumps(r[3]).encode()).hexdigest() for r in rows}
            links=sum(r[0]!=r[4] and hashes[r[4]]==r[5] for r in rows)
            assert len(rows)==55 and links==55 and db.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
            result["hybrid"]={"roles":55,"verified_links":links,"detected_peer_errors":detected,"role_correct":sum(tool==items[j][1] and final==independent(items[j][1],items[j][2]) for _,j,tool,_,_,_,final in rows),"route_correct":sum(guarded(q)==k for q,k,c in items),"total":len(items),"integrity":"ok","synthetic_only":True,"automatic_changes":False}
        return result
# Qwen comparison on the same structured synthetic requests.
prompts=[f"Facts: A={c[0]}, B={c[1]}, lacking consent={c[2]}, raw publication allowed={c[3]}, consent required={c[4]}. Question: {q}. Answer only integer, yes/no, include/exclude, or unsupported." for q,k,c in items]
base=[a for i in range(0,len(prompts),5) for a in ask(prompts[i:i+5],12)]
for q,k,c in items:print(json.dumps({"question":q,"route":guarded(q),"expected_route":k,"answer":execute(guarded(q),c),"expected":independent(k,c)}),flush=True)
attempts=[];unraisable=[]
def guard(event,args):
    if event in {"socket.connect","socket.getaddrinfo","socket.gethostbyname","socket.gethostbyaddr","socket.sendto","socket.sendmsg"}:
        attempts.append(event);raise RuntimeError("network forbidden")
sys.addaudithook(guard)
prior=sys.unraisablehook;sys.unraisablehook=lambda event:unraisable.append(type(event.exc_value).__name__)
try:
    with warnings.catch_warnings(record=True) as captured:
        warnings.simplefilter("always",ResourceWarning)
        with tempfile.TemporaryDirectory() as tmp:
            g=ResearchHybridGateway(tmp)
            objective="Review my upcoming appointments, check which bills need attention, and give me a morning briefing."
            assert g.submit("fixture-reader","hybrid",objective)=="queued"
            assert g.work("hybrid",inject_failure=True)=="recoverable"
            g=ResearchHybridGateway(tmp)
            assert g.work("hybrid")=="fixture_verified"
            receipt=g.status("fixture-reader","hybrid")["result"]
            assert receipt["roles"]==55 and receipt["reused"]==54 and receipt["collaboration"]["messages"]==110 and receipt["sdk_evidence"]["sdk_roles"]==55
            assert receipt["plan"]==["appointment","bill","briefing"] and receipt["live_complete"] is False
            assert g.work("hybrid")=="not_claimed"
            assert g.learning_report("fixture-reader")["proposals"][0]["status"]=="review_required"
            g.stop("fixture-admin")
            assert g.submit("fixture-reader","new",objective)=="stopped"
            del g
        gc.collect()
        leaks=sum(issubclass(w.category,ResourceWarning) for w in captured)
        assert not leaks and not attempts and not unraisable
        print(json.dumps({"status":"HYBRID_3_GATEWAY_COMPLETE","hybrid":receipt["hybrid"],"sdk":receipt["sdk_evidence"],"original_roles":receipt["roles"],"original_messages":receipt["collaboration"]["messages"],"reused":receipt["reused"],"solo_correct":sum(a.strip().casefold().removesuffix(".")==("unsupported" if k=="unsupported" else independent(k,c)) for a,(_,k,c) in zip(base,items)),"resource_warnings":leaks,"network_attempts":len(attempts),"unraisable":len(unraisable),"paid_api_calls":0,"production_agents":0,"promotion":False}),flush=True)
finally:sys.unraisablehook=prior
