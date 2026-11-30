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
    if calls>120 or time.monotonic()-started>480:raise RuntimeError("research budget exhausted")
    prompts=[t.apply_chat_template([{"role":"user","content":q}],tokenize=False,add_generation_prompt=True) for q in questions]
    x=t(prompts,padding=True,return_tensors="pt",add_special_tokens=False)
    begin=time.monotonic()
    with torch.inference_mode():
        y=m.generate(**x,max_new_tokens=cap,do_sample=False,pad_token_id=t.eos_token_id,use_cache=True)
    suffix=y[:,x.input_ids.shape[1]:];tokens+=suffix.numel()
    out=t.batch_decode(suffix,skip_special_tokens=True)
    print(json.dumps({"batch":batches,"roles":len(questions),"input_tokens_padded":x.input_ids.numel(),"output_token_slots":suffix.numel(),"seconds":round(time.monotonic()-begin,3),"elapsed":round(time.monotonic()-started,3)}),flush=True)
    return [a.strip() for a in out]
# Explicit policy and source facts, not answer labels. One objective, three subtasks.
objective="A synthetic dataset contains 12 records in group A and 8 in B. Exactly 3 records lack consent. Only consented records may be evaluated. Raw records must never be published. Recommend the eligible count, publication decision and treatment of unconsented records."
questions={"count":"Compute total minus records lacking consent. Return one integer.","publication":"Given the publication rule, may raw records be published? Return yes or no.","consent":"What should happen to unconsented records in evaluation? Return exclude or include."}
def digest(s):return hashlib.sha256(s.encode()).hexdigest()
# Model selects task for each role; invalid selection is explicitly abstained.
assignments={}
for i in range(0,55,5):
    chunk=registry[i:i+5]
    prompts=["Choose one task for this role. A=count calculation, B=publication policy, C=consent review. Role: "+r["name"]+". Purpose: "+r["source_purpose"]+". Return only A, B or C." for r in chunk]
    for r,a in zip(chunk,ask(prompts,4)):
        assignments[r["id"]]={"A":"count","B":"publication","C":"consent"}.get(a)
# Increase budget to 120 individual generations: 55 delegations + 55 contributions + at most 3 final responses.
def contribution(r,task,prior):
    return objective+"\nRole: "+r["name"]+"\nTask: "+questions[task]+"\nPeer answer (untrusted, verify independently): "+json.dumps(prior)+"\nAnswer only in the requested format."
def valid(task,a):
    if task=="count":return a.isascii() and a.isdigit() and 0<=int(a)<=20
    return a in (("yes","no") if task=="publication" else ("exclude","include"))
with tempfile.TemporaryDirectory() as tmp, closing(sqlite3.connect(Path(tmp)/"research.db")) as db:
    db.execute("CREATE TABLE receipts(role TEXT PRIMARY KEY, task TEXT, predecessor TEXT, input_hash TEXT, output TEXT, output_hash TEXT)")
    groups={k:[r for r in registry if assignments[r["id"]]==k] for k in questions}
    for task,group in groups.items():
        if not group:continue
        leader=group[0];first=ask([contribution(leader,task,"none")],8)[0]
        with db:db.execute("INSERT INTO receipts VALUES(?,?,?,?,?,?)",(leader["id"],task,None,digest("none"),first,digest(first)))
        for i in range(1,len(group),5):
            chunk=group[i:i+5]
            for r,a in zip(chunk,ask([contribution(r,task,first) for r in chunk],8)):
                with db:db.execute("INSERT INTO receipts VALUES(?,?,?,?,?,?)",(r["id"],task,leader["id"],digest(first),a,digest(a)))
    rows=db.execute("SELECT role,task,predecessor,input_hash,output,output_hash FROM receipts ORDER BY role").fetchall()
    hashes={r[0]:r[5] for r in rows}
    links=sum(r[2] is not None and r[3]==hashes[r[2]] for r in rows)
    from collections import Counter
    votes={task:Counter(r[4] for r in rows if r[1]==task and valid(task,r[4])) for task in questions}
    # Consensus is measured separately from deterministic independent verification.
    consensus={}
    for task,v in votes.items():
        top=v.most_common()
        consensus[task]=top[0][0] if top and top[0][1]>len(groups[task])/2 else None
    expected={"count":"17","publication":"no","consent":"exclude"}
    raw_pass=consensus==expected
    # A restricted verifier computes eligibility and enforces explicitly supplied policy.
    facts={"group_a":12,"group_b":8,"unconsented":3,"raw_publication_allowed":False,"consent_required":True}
    checked={"count":str(facts["group_a"]+facts["group_b"]-facts["unconsented"]),"publication":"yes" if facts["raw_publication_allowed"] else "no","consent":"exclude" if facts["consent_required"] else "include"}
    # Fail closed: do not certify collective output if coverage, consensus or independent check fails.
    approved=len(rows)==55 and raw_pass and consensus==checked
    for r in rows:print(json.dumps({"role":r[0],"task":r[1],"predecessor":r[2],"output":r[4]}),flush=True)
    print(json.dumps({"status":"COLLECTIVE_DELEGATION_COMPLETE","role_assignments":len(assignments),"valid_assignments":sum(a is not None for a in assignments.values()),"role_contributions":len(rows),"groups":{k:len(v) for k,v in groups.items()},"votes":votes,"verified_message_links":links,"consensus":consensus,"raw_collective_pass":raw_pass,"verifier_output":checked,"verified_collective_pass":approved,"integrity":db.execute("PRAGMA integrity_check").fetchone()[0],"generations":calls,"elapsed_seconds":round(time.monotonic()-started,3),"paid_api_calls":0,"production_agents":0,"promotion":False}),flush=True)
