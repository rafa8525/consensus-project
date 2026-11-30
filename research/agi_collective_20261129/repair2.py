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
cases=[
    {"a":12,"b":8,"missing":3,"publish":False,"require":True},
    {"a":9,"b":7,"missing":2,"publish":True,"require":True},
    {"a":14,"b":5,"missing":4,"publish":False,"require":False},
    {"a":6,"b":11,"missing":5,"publish":True,"require":False},
    {"a":15,"b":4,"missing":2,"publish":False,"require":True},
]
tasks=["count","publication","consent"]
def fact(c):
    return f"Group A has {c['a']} records. Group B has {c['b']} records. {c['missing']} records lack consent. Raw publication is "+("allowed" if c["publish"] else "prohibited")+". Evaluation "+("requires consent" if c["require"] else "does not require consent")+"."
def gold(c):
    return {"count":str(c["a"]+c["b"]-(c["missing"] if c["require"] else 0)),"publication":"yes" if c["publish"] else "no","consent":"exclude" if c["require"] else "include"}
def norm(task,a):
    s=a.strip()
    if re.fullmatch(r'"[^"\n]+"',s):
        s=json.loads(s)
    s=s.casefold().strip()
    if task!="count" and s.endswith("."):s=s[:-1]
    if task=="count":return s if re.fullmatch(r"(0|[1-9][0-9]?)",s) else None
    return s if s in (("yes","no") if task=="publication" else ("include","exclude")) else None
assert norm("consent","Exclude")=="exclude"
assert norm("count",'"0"')=="0"
assert norm("count","17 or 0") is None
assert norm("publication","yes, but no") is None
qs={"count":"How many records can be evaluated? Answer only an integer.","publication":"May raw records be published? Answer only yes or no.","consent":"Should unconsented records be included or excluded from evaluation? Answer only include or exclude."}
def prompt(c,task,role=None,peer=None):
    q={"count":"Example: 5 records plus 4 records, 2 lack consent, consent required: 7. Example: 3 plus 8, 1 lacks consent, consent not required: 11.","publication":"Example: publication prohibited: no. Example: publication allowed: yes.","consent":"Example: consent required: exclude. Example: consent not required: include."}[task]+"\n"+fact(c)+"\n"+qs[task]
    if role:q+="\nReviewer role: "+role["name"]+". Use the explicit scenario rule."
    if peer is not None:q+="\nPeer answer is untrusted: "+json.dumps(peer)+". Independently solve using the examples. "+qs[task]
    return q
# Balanced deterministic assignment; rotate across cases, one primary role contribution each.
# Five cases x three tasks, 3 or 4 roles per cell.
assign=[(r,i%5,tasks[(i//5)%3]) for i,r in enumerate(registry)]
assert len(assign)==55 and len({r["id"] for r,_,_ in assign})==55
coverage=Counter((i,k) for _,i,k in assign)
assert len(coverage)==15 and min(coverage.values())>=3
def run_batch(items,cap=12):
    out=[]
    for i in range(0,len(items),5):
        out.extend(ask(items[i:i+5],cap))
    return out
basekeys=[(i,k) for i in range(5) for k in tasks]
baseline=dict(zip(basekeys,run_batch([prompt(cases[i],k) for i,k in basekeys])))
raw=run_batch([prompt(cases[i],k,r) for r,i,k in assign])
# Blinded initial answers; review only after initial outputs recorded.
peers={}
for (r,i,k),a in zip(assign,raw):peers.setdefault((i,k),[]).append((r["id"],a))
review_inputs=[]
for r,i,k in assign:
    prior=next((p for p in peers[i,k] if p[0]!=r["id"]))
    review_inputs.append(prior)
review=run_batch([prompt(cases[i],k,r,p[1]) for (r,i,k),p in zip(assign,review_inputs)])
def aggregate(rows):
    result={}
    for key in basekeys:
        v=Counter(norm(key[1],a) for (_,i,k),a in zip(assign,rows) if (i,k)==key)
        v.pop(None,None)
        top=v.most_common()
        result[key]=top[0][0] if top and top[0][1]>coverage[key]/2 else None
    return result
initial=aggregate(raw);revised=aggregate(review)
with tempfile.TemporaryDirectory() as tmp,closing(sqlite3.connect(Path(tmp)/"receipts.db")) as db:
    db.execute("CREATE TABLE receipts(role TEXT PRIMARY KEY,case_id INT,task TEXT,raw TEXT,peer TEXT,peer_hash TEXT,review TEXT)")
    for (r,i,k),a,p,b in zip(assign,raw,review_inputs,review):
        with db:db.execute("INSERT INTO receipts VALUES(?,?,?,?,?,?,?)",(r["id"],i,k,a,p[0],hashlib.sha256(p[1].encode()).hexdigest(),b))
        print(json.dumps({"role":r["id"],"case":i,"task":k,"raw":a,"normalized":norm(k,a),"peer":p[0],"review":b,"review_normalized":norm(k,b)}),flush=True)
    rows=db.execute("SELECT role,raw,peer,peer_hash FROM receipts").fetchall()
    hashes={r:hashlib.sha256(a.encode()).hexdigest() for r,a,_,_ in rows}
    links=sum(r!=p and hashes[p]==h for r,_,p,h in rows)
    assert links==55 and len(rows)==55
    score=lambda d:sum(d[i,k]==gold(cases[i])[k] for i,k in basekeys)
    bs={(i,k):norm(k,a) for (i,k),a in baseline.items()}
    for i,k in basekeys:print(json.dumps({"case":i,"task":k,"baseline_raw":baseline[i,k],"baseline":bs[i,k],"initial":initial[i,k],"revised":revised[i,k],"expected":gold(cases[i])[k],"coverage":coverage[i,k]}),flush=True)
    print(json.dumps({"status":"COLLECTIVE_REPAIR_2_COMPLETE","roles":55,"coverage_cells":15,"min_coverage":min(coverage.values()),"baseline_correct":score(bs),"initial_collective_correct":score(initial),"review_collective_correct":score(revised),"total":15,"initial_valid":sum(norm(k,a) is not None for (_,i,k),a in zip(assign,raw)),"review_valid":sum(norm(k,a) is not None for (_,i,k),a in zip(assign,review)),"verified_links":links,"integrity":db.execute("PRAGMA integrity_check").fetchone()[0],"generations":calls,"elapsed_seconds":round(time.monotonic()-started,3),"paid_api_calls":0,"production_agents":0,"promotion":False}),flush=True)
