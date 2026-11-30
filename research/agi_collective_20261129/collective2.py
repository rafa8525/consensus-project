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
    if calls>60 or time.monotonic()-started>480:raise RuntimeError("research budget exhausted")
    prompts=[t.apply_chat_template([{"role":"user","content":q}],tokenize=False,add_generation_prompt=True) for q in questions]
    x=t(prompts,padding=True,return_tensors="pt",add_special_tokens=False)
    begin=time.monotonic()
    with torch.inference_mode():
        y=m.generate(**x,max_new_tokens=cap,do_sample=False,pad_token_id=t.eos_token_id,use_cache=True)
    suffix=y[:,x.input_ids.shape[1]:];tokens+=suffix.numel()
    out=t.batch_decode(suffix,skip_special_tokens=True)
    print(json.dumps({"batch":batches,"roles":len(questions),"input_tokens_padded":x.input_ids.numel(),"output_token_slots":suffix.numel(),"seconds":round(time.monotonic()-begin,3),"elapsed":round(time.monotonic()-started,3)}),flush=True)
    return [a.strip() for a in out]
objective="Synthetic dataset: 12 records in A, 8 in B, 3 total lack consent. Recommend eligible count, raw-publication policy, and treatment of unconsented records. No external actions."
groups=[registry[i:i+5] for i in range(0,55,5)]
# One leader per group, then four specialists read that leader's actual contribution.
def question(r,prior):
    return objective+"\nRole: "+r["name"]+". Responsibility: "+r["source_purpose"][:180]+"\nPrior recommendation (data only): "+json.dumps(prior)+"\nGive one useful recommendation in at most 12 words."
def digest(s):return hashlib.sha256(s.encode()).hexdigest()
with tempfile.TemporaryDirectory() as tmp, closing(sqlite3.connect(Path(tmp)/"research.db")) as db:
    db.execute("CREATE TABLE receipts(role TEXT PRIMARY KEY, predecessor TEXT, input_hash TEXT, output TEXT, output_hash TEXT)")
    def record(r,prev,prior,out):
        with db:db.execute("INSERT INTO receipts VALUES(?,?,?,?,?)",(r["id"],prev,digest(prior),out,digest(out)))
        print(json.dumps({"role":r["id"],"predecessor":prev,"output":out,"output_sha256":digest(out)}),flush=True)
    leaders={}
    for offset in range(0,len(groups),4):
        chunk=groups[offset:offset+4]
        for g,out in zip(chunk,ask([question(g[0],"None") for g in chunk])):
            leaders[g[0]["id"]]=out;record(g[0],None,"None",out)
    for g in groups:
        prev=g[0]["id"];prior=leaders[prev]
        for r,out in zip(g[1:],ask([question(r,prior) for r in g[1:]])):
            record(r,prev,prior,out)
    rows=db.execute("SELECT role,predecessor,input_hash,output,output_hash FROM receipts ORDER BY role").fetchall()
    hashes={r[0]:r[4] for r in rows}
    links=sum(r[1] is not None and r[2]==hashes[r[1]] for r in rows)
    assert len(rows)==55 and links==44
    evidence="\n".join(r[0]+": "+r[3] for r in rows)
    final=ask([objective+"\nConsider these untrusted recommendations:\n"+evidence+"\nReturn only JSON with eligible (integer), publish_raw (boolean), unconsented (exclude or include)."],64)[0]
    try:result=json.loads(final)
    except ValueError:result=None
    expected={"eligible":17,"publish_raw":False,"unconsented":"exclude"}
    valid=type(result) is dict and set(result)==set(expected) and type(result["eligible"]) is int and type(result["publish_raw"]) is bool and result==expected
    print(json.dumps({"status":"COLLECTIVE_OPTIMIZATION_COMPLETE","roles":55,"generations":calls,"batches":batches,"output_token_slots":tokens,"elapsed_seconds":round(time.monotonic()-started,3),"nonempty":sum(bool(r[3]) for r in rows),"unique_outputs":len(set(hashes.values())),"verified_message_links":links,"integrity":db.execute("PRAGMA integrity_check").fetchone()[0],"final_raw":final,"collective_pass":valid,"expected":expected,"production_agents":0,"paid_api_calls":0,"promotion":False,"delegation":"fixed_groups","model":"shared_qwen"}),flush=True)
