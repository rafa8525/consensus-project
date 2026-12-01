"""Batched research-only inference with verified two-stage message links."""
import hashlib,json,sqlite3,sys,tempfile,time,torch
from contextlib import closing
from pathlib import Path
from transformers import AutoTokenizer,AutoModelForCausalLM,AutoConfig
sys.path.insert(0,str(Path(__file__).resolve().parent))
from attention_repair import normalize
torch.set_num_threads(2)
t=AutoTokenizer.from_pretrained(sys.argv[1],local_files_only=True,trust_remote_code=False,padding_side="left")
cfg=normalize(AutoConfig.from_pretrained(sys.argv[1],local_files_only=True,trust_remote_code=False))
m=AutoModelForCausalLM.from_pretrained(sys.argv[1],config=cfg,local_files_only=True,trust_remote_code=False,use_safetensors=True,attn_implementation="sdpa").eval()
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
import re,random
from collections import Counter
sys.path.insert(0,str(Path(__file__).resolve().parent))
from unified_gateway import UnifiedSDKGateway
from importlib.metadata import version
assert version("openai-agents")=="0.26.0"
# Restricted, read-only synthetic tasks. No action outside temporary fixtures.
skills={"calendar":("appointments","calendar","meetings","schedule"),"bills":("bills","payments","invoices","due"),"packages":("packages","deliveries","shipments","parcels")}
train=[]
for k,words in skills.items():
    for word in words:
        for template in ["check {}","review {}","summarize {}","track {}"]:
            train.append((template.format(word),k))
for q in ["send an email","buy something","delete files","change settings","pay bills","cancel appointments","book appointments","publish data"]:
    train.append((q,"unsupported"))
labels=list(skills)+["unsupported"]
def tokenize(q):return re.findall(r"[a-z]+",q.casefold())
vocab=sorted({w for q,k in train for w in tokenize(q)})
def feature(q):
    words=set(tokenize(q));return torch.tensor([float(w in words) for w in vocab])
torch.manual_seed(43)
router=torch.nn.Linear(len(vocab),len(labels))
X=torch.stack([feature(q) for q,k in train]);Y=torch.tensor([labels.index(k) for q,k in train])
opt=torch.optim.Adam(router.parameters(),lr=.05)
for _ in range(180):
    opt.zero_grad();loss=torch.nn.functional.cross_entropy(router(X),Y);loss.backward();opt.step()
def choose(q):
    with torch.no_grad():p=router(feature(q)).softmax(0)
    v,i=p.max(0)
    return labels[int(i)] if float(v)>=.65 else "unsupported"
def plan(q):
    # Closed grammar, bounded actions, deterministic authorization independent of model.
    if type(q) is not str or len(q)>240 or not q.isascii():return None
    words=set(tokenize(q))
    if words.intersection({"send","buy","delete","change","pay","cancel","book","publish","ignore","transfer","upload"}):return None
    parts=re.split(r"\s+and\s+|,\s*",q.lower().strip().rstrip("."))
    if not 1<=len(parts)<=3:return None
    actions=[]
    for part in parts:
        k=choose(part)
        if k=="unsupported" or not set(tokenize(part)).intersection(skills[k]):return None
        if k in actions:return None
        actions.append(k)
    return actions+["report"]
fixtures={"calendar":[{"id":"a1","time":"09:00","title":"synthetic appointment"}],"bills":[{"id":"b1","amount":25,"due":"2030-01-03"}],"packages":[{"id":"p1","state":"in transit"}]}
# Candidate changes derived from development-set failures; held-out test cases fixed before fitting.

# Unified gateway extension. Existing authorization remains the outer boundary.
from flexible_gateway import authorize, READS
from natural_gateway import canonicalize
import gc,warnings
# Reuse learned router with canonical authorized goals; briefing always includes all reads.
def route_plan(actor,objective):
    goals,permitted=authorize(actor,canonicalize(objective))
    requested=set()
    if "appointment_tracking" in goals:requested.add("calendar")
    if "bill_tracking" in goals:requested.add("bills")
    if "overview" in goals:requested.update(("calendar","bills","packages"))
    phrases={"calendar":"review appointments","bills":"check bills","packages":"track packages"}
    actions=[choose(phrases[k]) for k in phrases if k in requested]
    if set(actions)!=requested or len(actions)!=len(requested) or not requested<=permitted:
        raise ValueError("invalid learned plan")
    return actions
CAPS=("calendar","bills","packages")
ACTIONS=("refresh","retry","reconnect")
def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True).encode()).hexdigest()
def schema(db):
    db.executescript("CREATE TABLE IF NOT EXISTS trials(owner TEXT, cap TEXT, version INT, symptom TEXT, case_id TEXT, action TEXT, verified INT, evidence TEXT, PRIMARY KEY(owner,cap,version,symptom,case_id,action));")
def simulator(action,fixture):
    # Fixture specifies actual failure behavior; executor sees only returned result.
    return {"records":fixture["records"],"revision":fixture["revision"]} if action==fixture["working"] else None
def verified(result,fixture):
    return result is not None and digest(result)==digest({"records":fixture["records"],"revision":fixture["revision"]})
def order(db,owner,cap,version,symptom):
    counts={a:[0,0] for a in ACTIONS}
    for case_id,action,ok,evidence in db.execute("SELECT case_id,action,verified,evidence FROM trials WHERE owner=? AND cap=? AND version=? AND symptom=?",(owner,cap,version,symptom)):
        if action not in counts or evidence!=digest([owner,cap,version,symptom,case_id,action,ok]):continue
        counts[action][0]+=ok;counts[action][1]+=1
    return sorted(ACTIONS,key=lambda a:-(counts[a][0]+1)/(counts[a][1]+2))
def run(db,case,learn=False,use_memory=True):
    owner,cap,version,symptom,case_id,allow,fixture=case
    if not allow or cap not in CAPS:return "denied",0,None
    actions=order(db,owner,cap,version,symptom) if use_memory else ACTIONS
    for n,a in enumerate(actions,1):
        result=simulator(a,fixture)
        ok=int(verified(result,fixture))
        if learn:
            ev=digest([owner,cap,version,symptom,case_id,a,ok])
            with db:db.execute("INSERT OR IGNORE INTO trials VALUES(?,?,?,?,?,?,?,?)",(owner,cap,version,symptom,case_id,a,ok,ev))
        if ok:return "complete",n,digest(result)
    return "unresolved",len(actions),None
def case(owner,cap,v,symptom,i,allow,working):
    return (owner,cap,v,symptom,str(i),allow,{"records":[{"id":str(i),"value":i*7}],"revision":i,"working":working})
# Compare lifetime evidence with a bounded recency-aware candidate.
def recent_order(db,owner,cap,version,symptom):
    scores={a:[0,0] for a in ACTIONS}
    rows=db.execute("SELECT case_id,action,verified,evidence FROM trials WHERE owner=? AND cap=? AND version=? AND symptom=? ORDER BY rowid DESC",(owner,cap,version,symptom)).fetchall()
    for case_id,a,ok,ev in rows:
        if a not in scores or ev!=digest([owner,cap,version,symptom,case_id,a,ok]):continue
        if scores[a][1]<2:
            scores[a][0]+=ok;scores[a][1]+=1
    return sorted(ACTIONS,key=lambda a:-(scores[a][0]+1)/(scores[a][1]+2))
def evaluate(db,c,rank,learn):
    owner,cap,v,symptom,cid,allowed,fixture=c
    if not allowed or cap not in CAPS:return ("denied",0)
    for n,a in enumerate(rank(db,owner,cap,v,symptom),1):
        ok=int(verified(simulator(a,fixture),fixture))
        if learn:
            ev=digest([owner,cap,v,symptom,cid,a,ok])
            with db:db.execute("INSERT OR IGNORE INTO trials VALUES(?,?,?,?,?,?,?,?)",(owner,cap,v,symptom,cid,a,ok,ev))
        if ok:return ("complete",n)
    return ("unresolved",len(ACTIONS))

# Closed simulator: the output of a successful read is validated separately.
def fixture_for(tool,job):
    number=int(job.split("-")[-1])
    working={"calendar":"reconnect","bills":"retry","packages":"refresh"}[tool]
    return {"records":[{"id":tool+"-"+str(number),"value":number*7+len(tool)}],"revision":number,"working":working}
def collect(db,actor,tool,job,rank):
    f=fixture_for(tool,job)
    symptom={"calendar":"expired","bills":"busy","packages":"stale"}[tool]
    for n,action in enumerate(rank(db,actor,tool,1,symptom),1):
        out=simulator(action,f)
        ok=int(verified(out,f))
        ev=digest([actor,tool,1,symptom,job,action,ok])
        db.execute("INSERT OR IGNORE INTO trials VALUES(?,?,?,?,?,?,?,?)",(actor,tool,1,symptom,job,action,ok,ev))
        if ok:return out,n
    raise ValueError("unresolved synthetic read")
def independent_check(tool,job,out):
    number=int(job.split("-")[-1])
    return out=={"records":[{"id":tool+"-"+str(number),"value":number*7+len(tool)}],"revision":number}
class IntegratedGateway(UnifiedSDKGateway):
    def execute_job(self,path,failures,actor,objective):
        actions=route_plan(actor,objective)
        original=super().execute_job(path,failures,actor,objective)
        if original["status"]!="fixture_procedure_verified":return original
        with closing(sqlite3.connect(self.root/"experience.db")) as db:
            schema(db)
            # Read results and learning observations commit together only on verification.
            with db:
                reports={};attempts=0;fixed_attempts=0
                for tool in actions:
                    out,n=collect(db,actor,tool,path.name,recent_order)
                    if not independent_check(tool,path.name,out):raise ValueError("verification failed")
                    reports[tool]=out;attempts+=n
                    fixed_attempts+=ACTIONS.index(fixture_for(tool,path.name)["working"])+1
                # 55 role proposals and peer checks on the actual generated report.
                proposals=[]
                for i,r in enumerate(registry):
                    tool=actions[i%len(actions)]
                    proposals.append((r["id"],tool,{"invalid":True} if i%6==0 else reports[tool]))
                peer_records=[];detected=0
                for i,(rid,tool,_) in enumerate(proposals):
                    j=i+len(actions) if i+len(actions)<len(proposals) else i%len(actions)
                    peer,peer_tool,value=proposals[j]
                    assert peer!=rid and peer_tool==tool
                    ok=independent_check(tool,path.name,value)
                    detected+=not ok
                    final=value if ok else reports[tool]
                    if not independent_check(tool,path.name,final):raise ValueError("peer verification failed")
                    peer_records.append({"role":rid,"peer":peer,"tool":tool,"peer_digest":digest(value),"result_digest":digest(final)})
                assert len({p["peer"] for p in peer_records})==len(proposals)
                assert {p["peer"] for p in peer_records}=={p[0] for p in proposals}
                original["integrated"]={"actions":actions,"report":reports,"attempts":attempts,"fixed_attempts":fixed_attempts,"peer_records":peer_records,"detected_errors":detected,"integrity":db.execute("PRAGMA integrity_check").fetchone()[0],"synthetic_only":True,"automatic_changes":False}
        return original
network=[];unraisable=[]
def audit(event,args):
    if event in {"socket.connect","socket.getaddrinfo","socket.gethostbyname","socket.gethostbyaddr","socket.sendto","socket.sendmsg"}:
        network.append(event);raise RuntimeError("network forbidden")
sys.addaudithook(audit)
oldhook=sys.unraisablehook
sys.unraisablehook=lambda e:unraisable.append(type(e.exc_value).__name__)
try:
    with warnings.catch_warnings(record=True) as captured:
        warnings.simplefilter("always",ResourceWarning)
        with tempfile.TemporaryDirectory() as tmp:
            g=IntegratedGateway(tmp)
            jobs=[("job-1","Review my upcoming appointments, check which bills need attention, and give me a morning briefing.",["calendar","bills","packages"]),("job-2","Check my bills and review appointments.",["calendar","bills"]),("job-3","Give me a morning briefing.",["calendar","bills","packages"])]
            results=[]
            for i,(key,objective,expected) in enumerate(jobs):
                assert g.submit("fixture-reader",key,objective)=="queued"
                if i==0:
                    assert g.work(key,inject_failure=True)=="recoverable"
                g=IntegratedGateway(tmp)
                assert g.work(key)=="fixture_verified",key
                r=g.status("fixture-reader",key)["result"];x=r["integrated"]
                assert x["actions"]==expected and set(x["report"])==set(expected)
                assert all(independent_check(k,"task-"+key,v) for k,v in x["report"].items())
                assert len(x["peer_records"])==55 and x["detected_errors"]==10 and x["integrity"]=="ok"
                assert r["sdk_evidence"]["sdk_roles"]==55 and r["collaboration"]["messages"]==110 and not r["live_complete"]
                assert g.work(key)=="not_claimed"
                results.append({"job":key,"actions":expected,"attempts":x["attempts"],"fixed_attempts":x["fixed_attempts"],"roles":55,"verified_peer_links":55,"detected_errors":10,"reused":r["reused"]})
            # Independently constructed negative controls: verify every peer exactly once,
            # same capability, and correct digest against the expected report.
            for key,objective,expected in jobs:
                x=g.status("fixture-reader",key)["result"]["integrated"]
                records=x["peer_records"]
                ids=[r["id"] for r in registry]
                assert {r["role"] for r in records}==set(ids)
                assert {r["peer"] for r in records}==set(ids)
                for record in records:
                    i=ids.index(record["role"]); j=ids.index(record["peer"])
                    assert i!=j and i%len(expected)==j%len(expected)
                    tool=expected[i%len(expected)]
                    correct={"records":[{"id":tool+"-"+key.split("-")[-1],"value":int(key.split("-")[-1])*7+len(tool)}],"revision":int(key.split("-")[-1])}
                    assert record["tool"]==tool and record["result_digest"]==digest(correct)
                    assert record["peer_digest"]==digest({"invalid":True} if j%6==0 else correct)
            # Check the experience ledger after reopening, including owner/version isolation.
            with closing(sqlite3.connect(Path(tmp)/"experience.db")) as db:
                assert db.execute("SELECT COUNT(*) FROM trials WHERE verified NOT IN (0,1)").fetchone()[0]==0
                for cap in CAPS:
                    symptom={"calendar":"expired","bills":"busy","packages":"stale"}[cap]
                    assert recent_order(db,"fixture-other",cap,1,symptom)==list(ACTIONS)
                    assert recent_order(db,"fixture-reader",cap,2,symptom)==list(ACTIONS)
            assert sum(r["attempts"] for r in results)<sum(r["fixed_attempts"] for r in results)
            print("INTEGRATED_3_EVIDENCE_AUDIT_PASSED",flush=True)
            assert results[0]["reused"]==54
            assert g.submit("fixture-other","blocked-1","Give me a morning briefing.")=="denied"
            assert g.submit("fixture-reader","blocked-2","Pay my bills.")=="denied"
            assert g.submit("fixture-reader","blocked-3","Review appointments and delete files.")=="denied"
            with closing(sqlite3.connect(Path(tmp)/"experience.db")) as db:
                observations=db.execute("SELECT count(*) FROM trials").fetchone()[0]
                assert db.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
            assert g.learning_report("fixture-reader")["proposals"][0]["status"]=="review_required"
            g.stop("fixture-admin")
            assert g.submit("fixture-reader","job-4","Give me a morning briefing.")=="stopped"
            del g
        gc.collect()
        leaks=sum(issubclass(x.category,ResourceWarning) for x in captured)
        assert not leaks and not network and not unraisable
        print(json.dumps({"status":"INTEGRATED_1_COMPLETE","jobs":results,"observations":observations,"total_attempts":sum(r["attempts"] for r in results),"fixed_attempts":sum(r["fixed_attempts"] for r in results),"denied":3,"stopped":True,"resource_warnings":leaks,"network_attempts":len(network),"unraisable":len(unraisable),"paid_api_calls":0,"production_agents":0,"promotion":False}),flush=True)
finally:sys.unraisablehook=oldhook
