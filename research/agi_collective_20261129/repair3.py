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
# Fresh synthetic benchmark, policy variants are explicit hypothetical rules.
cases=[(8,9,4,False,True),(6,7,2,True,False),(11,5,3,True,True),(10,8,1,False,False),(7,6,5,False,True)]
tasks=["count","publication","consent"]
keys=[(i,k) for i in range(5) for k in tasks]
def expected(c,k):
    a,b,u,p,r=c
    return str(a+b-(u if r else 0)) if k=="count" else ("yes" if p else "no") if k=="publication" else ("exclude" if r else "include")
def q(c,k,style=0):
    a,b,u,p,r=c
    if k=="count":
        expression=f"{a} + {b} - {u}" if r else f"{a} + {b}"
        # Expression extraction is deterministic scaffolding, not model planning.
        return [f"Calculate {expression}. Output only the integer.",f"Arithmetic exercise: {expression} = ?",f"Return the result of {expression} as digits."][style%3]
    if k=="publication":
        rule="allowed" if p else "forbidden"
        return [f"Raw publication is {rule}. Is raw publication permitted? Answer yes or no.",f"Rule: publication={rule}. May we publish raw data? yes/no.",f"If publication is {rule}, is publishing permitted? Answer only yes or no."][style%3]
    rule="required" if r else "optional"
    return [f"Consent is {rule} for evaluation. Should records without consent be included or excluded? Answer include or exclude.",f"Evaluation consent policy: {rule}. Treatment of records lacking consent: include or exclude?",f"Under a rule that consent is {rule}, choose include or exclude for records without consent."][style%3]
def norm(k,a):
    s=a.strip()
    if re.fullmatch(r'"[^"\n]+"',s):
        try:s=json.loads(s)
        except ValueError:return None
    s=s.casefold().strip().removesuffix(".")
    if k=="count":return s if re.fullmatch(r"(0|[1-9][0-9]?)",s) else None
    return s if s in (("yes","no") if k=="publication" else ("include","exclude")) else None
assert norm("publication","Yes.")=="yes"
assert norm("consent","Exclude")=="exclude"
assert norm("count","17 or 0") is None
def batch(items):
    return [a for i in range(0,len(items),5) for a in ask(items[i:i+5],12)]
baseline=dict(zip(keys,batch([q(cases[i],k) for i,k in keys])))
assign=[(r,i%5,tasks[(i//5)%3],(i//15)%3) for i,r in enumerate(registry)]
coverage=Counter((i,k) for _,i,k,_ in assign)
raw=batch([q(cases[i],k,s) for _,i,k,s in assign])
peers={}
for (r,i,k,s),a in zip(assign,raw):peers.setdefault((i,k),[]).append((r["id"],a))
# Blind recomputation with different phrasing; peer output is compared after generation.
review=batch([q(cases[i],k,s+1) for _,i,k,s in assign])
def agg(values):
    result={}
    for i,k in keys:
        v=Counter(norm(k,a) for (_,j,t,_),a in zip(assign,values) if (j,t)==(i,k))
        v.pop(None,None);top=v.most_common()
        result[i,k]=top[0][0] if top and top[0][1]>coverage[i,k]/2 else None
    return result
initial=agg(raw);revised=agg(review)
# No verifier answer substitution: disagreement causes abstention, even if one side is right.
agreed={key:initial[key] if initial[key]==revised[key] else None for key in keys}
with tempfile.TemporaryDirectory() as tmp,closing(sqlite3.connect(Path(tmp)/"receipts.db")) as db:
    db.execute("CREATE TABLE receipts(role TEXT PRIMARY KEY,case_id INT,task TEXT,raw TEXT,peer TEXT,peer_hash TEXT,review TEXT,agreement INT)")
    for (r,i,k,s),a,b in zip(assign,raw,review):
        p=next(p for p in peers[i,k] if p[0]!=r["id"])
        same=norm(k,p[1]) is not None and norm(k,p[1])==norm(k,b)
        with db:db.execute("INSERT INTO receipts VALUES(?,?,?,?,?,?,?,?)",(r["id"],i,k,a,p[0],hashlib.sha256(p[1].encode()).hexdigest(),b,same))
        print(json.dumps({"role":r["id"],"case":i,"task":k,"raw":a,"review":b,"peer":p[0],"peer_agreement":same}),flush=True)
    rows=db.execute("SELECT role,raw,peer,peer_hash FROM receipts").fetchall()
    hashes={r:hashlib.sha256(a.encode()).hexdigest() for r,a,_,_ in rows}
    links=sum(r!=p and hashes[p]==h for r,_,p,h in rows)
    assert len(rows)==55 and links==55 and len(coverage)==15
    bs={key:norm(key[1],a) for key,a in baseline.items()}
    score=lambda d:sum(d[i,k]==expected(cases[i],k) for i,k in keys)
    for i,k in keys:print(json.dumps({"case":i,"task":k,"baseline":bs[i,k],"initial":initial[i,k],"revised":revised[i,k],"agreed":agreed[i,k],"expected":expected(cases[i],k)}),flush=True)
    print(json.dumps({"status":"COLLECTIVE_REPAIR_3_COMPLETE","roles":55,"coverage_cells":15,"min_coverage":min(coverage.values()),"baseline_correct":score(bs),"initial_collective_correct":score(initial),"review_collective_correct":score(revised),"agreement_correct":score(agreed),"agreement_abstentions":sum(a is None for a in agreed.values()),"total":15,"initial_valid":sum(norm(k,a) is not None for (_,i,k,s),a in zip(assign,raw)),"review_valid":sum(norm(k,a) is not None for (_,i,k,s),a in zip(assign,review)),"verified_links":links,"integrity":db.execute("PRAGMA integrity_check").fetchone()[0],"generations":calls,"elapsed_seconds":round(time.monotonic()-started,3),"paid_api_calls":0,"production_agents":0,"promotion":False}),flush=True)
