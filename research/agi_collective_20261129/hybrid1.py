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
cases=[(8,9,4,False,True),(6,7,2,True,False),(11,5,3,True,True),(10,8,1,False,False),(7,6,5,False,True)]
def gold(k,c):
    a,b,u,p,r=c
    return {"count":str(a+b-(u if r else 0)),"publication":"yes" if p else "no","consent":"exclude" if r else "include","unsupported":None}[k]
def norm(a):return a.strip().casefold().strip('"').removesuffix(".")
items=[(q,k,cases[i%5]) for i,(q,k) in enumerate(questions)]
prompts=[f"Synthetic facts: group A={c[0]}, group B={c[1]}, lacking consent={c[2]}, publication allowed={c[3]}, consent required={c[4]}. Question: {q}. Answer only integer, yes/no, include/exclude, or unsupported." for q,k,c in items]
baseline=[a for i in range(0,len(prompts),5) for a in ask(prompts[i:i+5],12)]
routing=[route(q) for q,k,c in items]
# 55 roles independently receive a question and typed facts. Tool routing is learned; outputs are verified against source facts.
with tempfile.TemporaryDirectory() as tmp,closing(sqlite3.connect(Path(tmp)/"receipts.db")) as db:
    db.execute("CREATE TABLE receipts(role TEXT PRIMARY KEY, task INTEGER, tool TEXT, answer TEXT)")
    for i,r in enumerate(registry):
        j=i%len(items);q,k,c=items[j];pred=route(q);answer=execute(pred,c)
        with db:db.execute("INSERT INTO receipts VALUES(?,?,?,?)",(r["id"],j,pred,answer))
    rows=db.execute("SELECT role,task,tool,answer FROM receipts").fetchall()
    assert len(rows)==55 and len({r[0] for r in rows})==55
    correct=sum(pred==k for pred,(_,k,_) in zip(routing,items))
    hybrid=sum(pred==k and execute(pred,c)==gold(k,c) for pred,(_,k,c) in zip(routing,items))
    solo=sum(norm(a)==(gold(k,c) if k!="unsupported" else "unsupported") for a,(_,k,c) in zip(baseline,items))
    for j,(q,k,c) in enumerate(items):print(json.dumps({"case":j,"question":q,"route":routing[j],"expected_route":k,"raw":baseline[j],"hybrid":execute(routing[j],c),"expected":gold(k,c)}),flush=True)
    for bad in [(1,2,4,False,True),(-1,2,0,False,True),(1,2,0,"yes",True)]:
        try:execute("count",bad)
        except ValueError:continue
        raise AssertionError("invalid facts accepted")
    print(json.dumps({"status":"HYBRID_1_COMPLETE","training_examples":len(train),"router_parameters":sum(p.numel() for p in router.parameters()),"rule_parameters":sum(p.numel() for p in rule.parameters()),"route_correct":correct,"hybrid_correct":hybrid,"solo_correct":solo,"total":len(items),"roles":len(rows),"role_correct":sum(tool==items[j][1] and answer==gold(items[j][1],items[j][2]) for _,j,tool,answer in rows),"negative_contract_tests":3,"integrity":db.execute("PRAGMA integrity_check").fetchone()[0],"generations":calls,"elapsed_seconds":round(time.monotonic()-started,3),"paid_api_calls":0,"production_agents":0,"promotion":False}),flush=True)
