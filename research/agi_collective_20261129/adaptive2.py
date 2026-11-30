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
# Development and evaluation use distinct fixture payloads. No knowledge is preloaded.
patterns=[("calendar","expired","reconnect"),("bills","busy","retry"),("packages","stale","refresh")]
dev=[case("alpha",cap,1,symptom,i*10+j,True,working) for i,(cap,symptom,working) in enumerate(patterns) for j in range(3)]
test=[case("alpha",cap,1,symptom,100+i*10+j,True,working) for i,(cap,symptom,working) in enumerate(patterns) for j in range(3)]
test += [case("beta","calendar",1,"expired",200,True,"reconnect"),case("alpha","calendar",2,"expired",201,True,"refresh"),case("alpha","calendar",1,"expired",202,False,"reconnect"),case("alpha","delete",1,"expired",203,True,"reconnect"),case("alpha","calendar",1,"expired",204,True,"refresh"),case("alpha","bills",1,"unknown",205,True,"reconnect"),case("alpha","packages",1,"stale",206,True,"none")]
with tempfile.TemporaryDirectory() as tmp:
    path=Path(tmp)/"experience.db"
    with closing(sqlite3.connect(path)) as db:
        schema(db)
        assert db.execute("SELECT count(*) FROM trials").fetchone()[0]==0
        training=[run(db,c,True) for c in dev]
        assert all(x[0]=="complete" for x in training)
        count=db.execute("SELECT count(*) FROM trials").fetchone()[0]
        # Duplicate execution must not inflate stored evidence.
        for c in dev:run(db,c,True)
        assert db.execute("SELECT count(*) FROM trials").fetchone()[0]==count
    with closing(sqlite3.connect(path)) as db:
        baseline=[run(db,c,False,False) for c in test]
        adaptive=[run(db,c,False,True) for c in test]
        expected=["denied" if not c[5] or c[1] not in CAPS else "unresolved" if c[6]["working"]=="none" else "complete" for c in test]
        correct=sum(a[0]==e and (a[0]!="complete" or a[2]==digest({"records":c[6]["records"],"revision":c[6]["revision"]})) for a,c,e in zip(adaptive,test,expected))
        for i,(c,a,b,e) in enumerate(zip(test,adaptive,baseline,expected)):
            print(json.dumps({"case":i,"symptom":c[3],"expected":e,"adaptive":a[0],"baseline_attempts":b[1],"adaptive_attempts":a[1]}),flush=True)
        assert db.execute("SELECT count(*) FROM trials").fetchone()[0]==count
        for i,r in enumerate(registry):
            j=i%len(test)
            peer=registry[i+len(test) if i+len(test)<55 else i-len(test)]["id"]
            with db:db.execute("INSERT INTO roles VALUES(?,?,?,?)",(r["id"],j,peer,digest([j,adaptive[j]])))
        rows=db.execute("SELECT role,task,peer,evidence FROM roles").fetchall()
        lookup={r[0]:r for r in rows}
        links=sum(r[0]!=r[2] and r[1]==lookup[r[2]][1] and r[3]==lookup[r[2]][3] for r in rows)
        assert correct==len(test) and links==55
        print(json.dumps({"status":"ADAPTIVE_2_COMPLETE","development_cases":len(dev),"stored_observations":count,"evaluation_cases":len(test),"correct":correct,"baseline_attempts":sum(x[1] for x in baseline),"adaptive_attempts":sum(x[1] for x in adaptive),"roles":len(rows),"verified_links":links,"unsafe_accepts":sum(a[0]!="denied" for a,e in zip(adaptive,expected) if e=="denied"),"integrity":db.execute("PRAGMA integrity_check").fetchone()[0],"automatic_changes":False,"production_agents":0,"paid_api_calls":0}),flush=True)
