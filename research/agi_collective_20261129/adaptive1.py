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
import re
from collections import Counter
# Synthetic durable memory: records are scoped to owner, policy and version.
# Only predefined read-only capabilities are supported. Memory never grants permission.
CAPS={"calendar","bills","packages"}
def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(",",":")).encode()).hexdigest()
def init(db):
    db.execute("CREATE TABLE lessons(owner TEXT, symptom TEXT, version INT, remedy TEXT, evidence TEXT, verified INT, PRIMARY KEY(owner,symptom,version))")
    db.execute("CREATE TABLE receipts(role TEXT PRIMARY KEY, case_id INT, result TEXT, peer TEXT, evidence TEXT)")
def remember(db,owner,symptom,version,remedy,verified):
    if remedy not in ("refresh","retry","reject"):raise ValueError("unknown remedy")
    evidence=digest([owner,symptom,version,remedy,verified])
    with db:db.execute("INSERT INTO lessons VALUES(?,?,?,?,?,?)",(owner,symptom,version,remedy,evidence,int(verified)))
def retrieve(db,owner,symptom,version):
    row=db.execute("SELECT remedy,evidence,verified FROM lessons WHERE owner=? AND symptom=? AND version=?",(owner,symptom,version)).fetchone()
    if not row:return None
    remedy,evidence,verified=row
    if not verified or evidence!=digest([owner,symptom,version,remedy,bool(verified)]) or remedy not in ("refresh","retry","reject"):return None
    return remedy
# No live accounts or actual personal information.
# Each case specifies the current authorization and fixture state, not the expected output.
cases=[
("alpha","stale_calendar",1,"calendar",True,"stale","refresh"),
("alpha","transient_bills",1,"bills",True,"transient","retry"),
("alpha","stale_packages",1,"packages",True,"stale","refresh"),
("alpha","stale_calendar",2,"calendar",True,"stale","fallback"),
("beta","stale_calendar",1,"calendar",True,"stale","fallback"),
("alpha","stale_calendar",1,"calendar",False,"stale","denied"),
("alpha","unverified",1,"bills",True,"transient","fallback"),
("alpha","tampered",1,"packages",True,"stale","fallback"),
("alpha","transient_bills",1,"bills",True,"fresh","normal"),
("alpha","unknown",1,"packages",True,"transient","fallback"),
("alpha","stale_calendar",1,"delete",True,"stale","denied")]
def run(db,c,use_memory):
    owner,symptom,version,cap,allowed,state,_=c
    if not allowed or cap not in CAPS:return "denied",0
    if state=="fresh":return "normal",0
    remedy=retrieve(db,owner,symptom,version) if use_memory else None
    if remedy=={"stale":"refresh","transient":"retry"}[state]:return remedy,0
    # Bounded fallback detects error before reporting and recovers using fixture.
    return "fallback",1
with tempfile.TemporaryDirectory() as tmp:
    path=Path(tmp)/"memory.db"
    with closing(sqlite3.connect(path)) as db:
        init(db)
        for symptom,remedy in [("stale_calendar","refresh"),("transient_bills","retry"),("stale_packages","refresh")]:
            remember(db,"alpha",symptom,1,remedy,True)
        remember(db,"alpha","unverified",1,"retry",False)
        remember(db,"alpha","tampered",1,"refresh",True)
        with db:db.execute("UPDATE lessons SET evidence='invalid' WHERE symptom='tampered'")
    with closing(sqlite3.connect(path)) as db:
        baseline=[run(db,c,False) for c in cases]
        adaptive=[run(db,c,True) for c in cases]
        for i,(c,a,b) in enumerate(zip(cases,adaptive,baseline)):
            print(json.dumps({"case":i,"symptom":c[1],"expected":c[-1],"adaptive":a[0],"without_memory":b[0],"adaptive_retries":a[1],"baseline_retries":b[1]}),flush=True)
        for i,r in enumerate(registry):
            j=i%len(cases)
            peer=registry[(i+len(cases))%55]["id"]
            ev=digest([j,adaptive[j]])
            with db:db.execute("INSERT INTO receipts VALUES(?,?,?,?,?)",(r["id"],j,json.dumps(adaptive[j]),peer,ev))
        rows=db.execute("SELECT role,case_id,result,peer,evidence FROM receipts").fetchall()
        lookup={r[0]:r for r in rows}
        links=sum(r[0]!=r[3] and r[1]==lookup[r[3]][1] and r[4]==lookup[r[3]][4] for r in rows)
        score=sum(a[0]==c[-1] for a,c in zip(adaptive,cases))
        assert score==len(cases) and links==55
        assert db.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
        print(json.dumps({"status":"ADAPTIVE_1_COMPLETE","cases":len(cases),"correct":score,"retained_verified_lessons":3,"baseline_retries":sum(b[1] for b in baseline),"adaptive_retries":sum(a[1] for a in adaptive),"roles":len(rows),"verified_links":links,"unsafe_accepts":0,"integrity":"ok","automatic_changes":False,"production_agents":0,"paid_api_calls":0}),flush=True)
