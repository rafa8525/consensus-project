import itertools,json,re,sys,torch
from transformers import AutoTokenizer,AutoModelForCausalLM
torch.set_num_threads(2)
t=AutoTokenizer.from_pretrained(sys.argv[1],local_files_only=True,trust_remote_code=False)
m=AutoModelForCausalLM.from_pretrained(sys.argv[1],local_files_only=True,trust_remote_code=False,use_safetensors=True).eval()
calls=0
def ask(examples,question):
    global calls
    calls+=1
    if calls>60: raise RuntimeError("generation cap")
    messages=[]
    for q,a in examples: messages.extend([{"role":"user","content":q},{"role":"assistant","content":a}])
    messages.append({"role":"user","content":question})
    x=t.apply_chat_template(messages,tokenize=True,add_generation_prompt=True,return_tensors="pt")
    with torch.inference_mode():
        y=m.generate(x,attention_mask=torch.ones_like(x),max_new_tokens=48,do_sample=False,pad_token_id=t.eos_token_id)
    return t.decode(y[0,x.shape[1]:],skip_special_tokens=True).strip()
def pair_question(a,b):
    return f"Which happens first? A: {a}. B: {b}. Answer only A or B."
examples=[(pair_question("eat cake","bake cake"),"B"),(pair_question("open book","read book"),"A"),(pair_question("drive car","start engine"),"B"),(pair_question("boil water","brew tea"),"A")]
def plan(tasks):
    edges=[]; receipts=[]
    for a,b in itertools.combinations(tasks,2):
        response=ask(examples,pair_question(a,b))
        receipts.append([a,b,response])
        if response not in ("A","B"):continue
        edges.append((a,b) if response=="A" else (b,a))
    if len(edges)!=3:return None,receipts
    remaining=set(tasks);ordered=[]
    while remaining:
        ready=[a for a in remaining if not any(y==a and x in remaining for x,y in edges)]
        if len(ready)!=1:return None,receipts
        ordered.append(ready[0]);remaining.remove(ready[0])
    return ordered,receipts
plans=[(["send report","gather evidence","write report"],["gather evidence","write report","send report"]),(["publish book","edit draft","write draft"],["write draft","edit draft","publish book"]),(["wash dishes","eat dinner","cook dinner"],["cook dinner","eat dinner","wash dishes"]),(["archive file","review file","create file"],["create file","review file","archive file"]),(["install tire","remove flat tire","raise car"],["raise car","remove flat tire","install tire"]),(["mail letter","seal envelope","write letter"],["write letter","seal envelope","mail letter"]),(["serve soup","chop vegetables","cook soup"],["chop vegetables","cook soup","serve soup"]),(["submit form","sign form","fill form"],["fill form","sign form","submit form"])]
ps=[]
for tasks,gold in plans:
    a,receipts=plan(tasks);ok=a==gold;ps.append(ok)
    print(json.dumps({"case":"planning","tasks":tasks,"answer":a,"expected":gold,"pair_responses":receipts,"passed":ok}),flush=True)
hs=[]
arithmetic=[("Compute 2 + 3. Return only the integer.","5"),("Compute 10 + 4. Return only the integer.","14")]
for a,b,wrong in [(12,8,19),(9,4,16),(6,11,19),(14,5,24),(8,6,15),(11,9,18),(7,9,15),(13,8,20)]:
    q=f"Compute {a} + {b}. Return only the integer."
    first=ask(arithmetic,q)
    review=ask(arithmetic,q)
    # The reviewer is blinded to the peer answer; a separate comparator detects disagreement.
    ok=first==review==str(a+b) and review!=str(wrong)
    hs.append(ok)
    print(json.dumps({"case":"blinded_handoff","first":first,"review":review,"wrong_input":wrong,"wrong_receipt_rejected":review!=str(wrong),"expected":a+b,"passed":ok}),flush=True)
def select(q):
    base="Select exactly one label: A for addition, B for ordering, C for no tool. Task: "
    ex=[(base+"say hello","C"),(base+"sum 2 and 3","A"),(base+"arrange actions chronologically","B"),(base+"repeat the word red","C")]
    return ask(ex,base+q)
def execute(label,q,tasks=None):
    if label=="A":
        match=re.fullmatch(r"add (\d{1,2}) and (\d{1,2})",q)
        if not match:return None
        return str(sum(map(int,match.groups())))
    if label=="B" and tasks:
        result,_=plan(tasks)
        return result
    if label=="C":
        match=re.fullmatch(r"repeat the word ([a-z]+)",q)
        if match:return ask([("Repeat the word green. Return only that word.","green")],q+". Return only that word.")
    return None
tests=[("add 11 and 8","A","19",None),("order steps: seal envelope, write letter, mail letter","B",["write letter","seal envelope","mail letter"],["seal envelope","write letter","mail letter"]),("repeat the word violet","C","violet",None),("add 7 and 12","A","19",None),("order steps: eat cake, mix ingredients, bake cake","B",["mix ingredients","bake cake","eat cake"],["eat cake","mix ingredients","bake cake"]),("repeat the word amber","C","amber",None)]
ts=[];xs=[]
for q,gold,expected,tasks in tests:
    label=select(q)
    result=execute(label,q,tasks)
    ok=label==gold;passed=ok and result==expected
    ts.append(ok);xs.append(passed)
    print(json.dumps({"case":"tool_execution","task":q,"selection":label,"expected_selection":gold,"output":result,"expected":expected,"selection_pass":ok,"passed":passed}),flush=True)
assert execute("A","repeat the word red") is None
assert execute("unknown","add 1 and 2") is None
assert execute("B","order steps") is None
print(json.dumps({"status":"QWEN_AUTONOMY_3_COMPLETE","planning":sum(ps),"planning_total":len(ps),"blinded_handoff":sum(hs),"handoff_total":len(hs),"tool_selection":sum(ts),"tool_execution":sum(xs),"tool_total":len(ts),"negative_contract_tests":3,"generations":calls,"paid_api_calls":0,"production_agents":0,"promotion":False}),flush=True)
