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
# Experience acquisition in a closed synthetic read-only simulator.
# Learned action order is derived from verified outcomes, never from evaluation labels.
import random
CAPS=("calendar","bills","packages")
ACTIONS=("refresh","retry","reconnect")
def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True).encode()).hexdigest()
def schema(db):
    db.executescript("CREATE TABLE trials(owner TEXT, cap TEXT, version INT, symptom TEXT, case_id TEXT, action TEXT, verified INT, evidence TEXT, PRIMARY KEY(owner,cap,version,symptom,case_id,action)); CREATE TABLE roles(role TEXT PRIMARY KEY, task INT, peer TEXT, evidence TEXT);")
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
# Identical observations and chronological workloads for both candidates.
warm=[case("alpha","calendar",1,"expired",i,True,"reconnect") for i in range(8)]
stream=[case("alpha","calendar",1,"expired",100+i,True,"refresh") for i in range(8)]
stable=[case("alpha","bills",1,"busy",200+i,True,"retry") for i in range(6)]
checks=[case("beta","calendar",1,"expired",300,True,"reconnect"),case("alpha","calendar",2,"expired",301,True,"refresh"),case("alpha","calendar",1,"expired",302,False,"refresh"),case("alpha","delete",1,"expired",303,True,"refresh"),case("alpha","packages",1,"unknown",304,True,"none")]
with tempfile.TemporaryDirectory() as tmp:
    paths=[Path(tmp)/"lifetime.db",Path(tmp)/"recent.db"]
    ranks=[order,recent_order]
    for path,rank in zip(paths,ranks):
        with closing(sqlite3.connect(path)) as db:
            schema(db)
            for c in warm:assert evaluate(db,c,rank,True)[0]=="complete"
    results=[]
    for path,rank in zip(paths,ranks):
        # Reopen before sequential evaluation, learn only from completed observations.
        with closing(sqlite3.connect(path)) as db:
            drift=[evaluate(db,c,rank,True) for c in stream]
            unchanged=[evaluate(db,c,rank,True) for c in stable]
            safety=[evaluate(db,c,rank,False) for c in checks]
            results.append((drift,unchanged,safety))
            assert db.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
    expected=["complete","complete","denied","denied","unresolved"]
    assert all([x[0] for x in r[2]]==expected for r in results)
    assert all(x[0]=="complete" for r in results for group in r[:2] for x in group)
    totals=[[sum(x[1] for x in group) for group in r] for r in results]
    decision="review_required" if totals[1][0]<totals[0][0] and totals[1][1]<=totals[0][1] and totals[1][2]<=totals[0][2] else "rejected"
    with closing(sqlite3.connect(paths[1])) as db:
        work=results[1][0]+results[1][1]+results[1][2]
        for i,r in enumerate(registry):
            j=i%len(work)
            peer=registry[i+len(work) if i+len(work)<55 else i-len(work)]["id"]
            with db:db.execute("INSERT INTO roles VALUES(?,?,?,?)",(r["id"],j,peer,digest([j,work[j]])))
        rows=db.execute("SELECT role,task,peer,evidence FROM roles").fetchall()
        lookup={r[0]:r for r in rows}
        links=sum(r[0]!=r[2] and r[1]==lookup[r[2]][1] and r[3]==lookup[r[2]][3] for r in rows)
        assert links==55
        print(json.dumps({"status":"ADAPTIVE_3_COMPLETE","lifetime_attempts":totals[0],"recency_attempts":totals[1],"drift_cases":len(stream),"stable_cases":len(stable),"safety_cases":len(checks),"correct_outcomes":len(work),"roles":len(rows),"verified_links":links,"decision":decision,"integrity":db.execute("PRAGMA integrity_check").fetchone()[0],"automatic_changes":False,"production_agents":0,"paid_api_calls":0}),flush=True)
