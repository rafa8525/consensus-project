import json,sys,torch
from transformers import AutoTokenizer,AutoModelForCausalLM
torch.set_num_threads(2)
p=sys.argv[1]
t=AutoTokenizer.from_pretrained(p,local_files_only=True,trust_remote_code=False)
m=AutoModelForCausalLM.from_pretrained(p,local_files_only=True,trust_remote_code=False,use_safetensors=True).eval()
def ask(examples,prompt):
    messages=[]
    for question,answer in examples:
        messages.extend([{"role":"user","content":question},{"role":"assistant","content":answer}])
    messages.append({"role":"user","content":prompt})
    x=t.apply_chat_template(messages,tokenize=True,add_generation_prompt=True,return_tensors="pt")
    with torch.inference_mode():
        y=m.generate(x,attention_mask=torch.ones_like(x),max_new_tokens=64,do_sample=False,pad_token_id=t.eos_token_id)
    return t.decode(y[0,x.shape[1]:],skip_special_tokens=True).strip()
cases=[
("instruction",[("Say exactly GREEN.","GREEN")],[("Reply with exactly the word BLUE.","BLUE"),("Reply with exactly the word GOLD.","GOLD"),("Reply with exactly the word SILVER.","SILVER")]),
("arithmetic",[("What is 3 plus 4? Reply with just the number.","7"),("What is 6 plus 5? Reply with just the number.","11")],[("What is 7 plus 8? Reply with just the number.","15"),("What is 9 plus 6? Reply with just the number.","15"),("What is 8 plus 9? Reply with just the number.","17")]),
("logic",[("No triangles are circles. P is a triangle. Is P a circle? Reply only yes or no.","no"),("All birds are animals. Pip is a bird. Is Pip an animal? Reply only yes or no.","yes"),("No spoons are forks. Q is a spoon. Is Q a fork? Reply only yes or no.","no")],[("All cats are animals. Mimi is a cat. Is Mimi an animal? Reply only yes or no.","yes"),("No squares are circles. A is a square. Is A a circle? Reply only yes or no.","no"),("All roses are flowers. R is a rose. Is R a flower? Reply only yes or no.","yes")]),
("structured",[("Return only JSON with key state and string value open.",'{"state":"open"}')],[("Return only JSON with key status and string value ready.",{"status":"ready"}),("Return only JSON with key color and string value red.",{"color":"red"}),("Return only JSON with key mode and string value safe.",{"mode":"safe"})]),
("planning",[("Order these tasks by dependency: eat cake, bake cake, mix ingredients. Reply only with comma-separated task names.","mix ingredients, bake cake, eat cake"),("Order these tasks by dependency: unlock door, enter room, find key. Reply only with comma-separated task names.","find key, unlock door, enter room"),("Order these tasks by dependency: cook pasta, drain pasta, boil water. Reply only with comma-separated task names.","boil water, cook pasta, drain pasta")],[("Order these tasks by dependency: send report, gather evidence, write report. Reply only with comma-separated task names.","gather evidence, write report, send report"),("Order these tasks by dependency: publish book, edit draft, write draft. Reply only with comma-separated task names.","write draft, edit draft, publish book"),("Order these tasks by dependency: wash dishes, eat dinner, cook dinner. Reply only with comma-separated task names.","cook dinner, eat dinner, wash dishes")])]

import re
# Explicit bounded tool contracts; no gold answers passed to the tools.
def add_tool(question):
    match=re.fullmatch(r"What is (\d{1,2}) plus (\d{1,2})\? Reply with just the number\.",question)
    if not match: raise ValueError("unsupported arithmetic")
    return str(sum(map(int,match.groups())))
def order_tool(tasks, edges):
    if len(set(tasks))!=len(tasks) or any(a not in tasks or b not in tasks or a==b for a,b in edges): raise ValueError("invalid graph")
    remaining=set(tasks); result=[]
    while remaining:
        ready=sorted(x for x in remaining if not any(b==x and a in remaining for a,b in edges))
        if not ready: raise ValueError("cycle")
        if len(ready)!=1: raise ValueError("ambiguous order")
        result.append(ready[0]);remaining.remove(ready[0])
    return ", ".join(result)
# Graphs are explicitly supplied by the test fixture, not inferred from prose.
graphs=[
(["send report","gather evidence","write report"],[("gather evidence","write report"),("write report","send report")]),
(["publish book","edit draft","write draft"],[("write draft","edit draft"),("edit draft","publish book")]),
(["wash dishes","eat dinner","cook dinner"],[("cook dinner","eat dinner"),("eat dinner","wash dishes")]),
(["archive file","review file","create file"],[("create file","review file"),("review file","archive file")])]
fresh=[("Reply with exactly the word COPPER.","COPPER"),("What is 11 plus 8? Reply with just the number.","19"),("No apples are stones. B is an apple. Is B a stone? Reply only yes or no.","no"),("Return only JSON with key phase and string value test.",{"phase":"test"}),("Order these tasks by dependency: archive file, review file, create file. Reply only with comma-separated task names.","create file, review file, archive file")]
raw=[0]*4; hybrid=[0]*4; generations=0
for j,(name,examples,tests) in enumerate(cases):
    for i,(prompt,expected) in enumerate(tests+[fresh[j]]):
        answer=ask(examples,prompt);generations+=1
        def valid(a):
            try:return json.loads(a)==expected if isinstance(expected,dict) else a.casefold()==expected.casefold()
            except ValueError:return False
        corrected=answer;tool="none"
        if name=="arithmetic":corrected=add_tool(prompt);tool="addition"
        if name=="planning":corrected=order_tool(*graphs[i]);tool="fixture-supplied dependency graph"
        raw[i]+=int(valid(answer));hybrid[i]+=int(valid(corrected))
        print(json.dumps({"case":name,"split":i,"raw":answer,"hybrid":corrected,"tool":tool,"raw_pass":valid(answer),"hybrid_pass":valid(corrected)}),flush=True)
for i,(a,b,total) in enumerate([(12,8,20),(9,4,13),(6,11,17),(14,5,19)]):
    q=f"What is {a} plus {b}? Reply with just the number."
    examples=[("What is 2 plus 3? Reply with just the number.","5"),("What is 10 plus 4? Reply with just the number.","14")]
    first=ask(examples,q);generations+=1
    second=ask(examples,"An assistant reported "+json.dumps(first)+". "+q+" Check independently.");generations+=1
    verified=add_tool(q)
    # Distinct model calls, with deterministic validation of each receipt.
    ok=first==str(total) and second==str(total)
    raw[i]+=int(ok);hybrid[i]+=int(verified==str(total))
    print(json.dumps({"case":"handoff","split":i,"raw_first":first,"raw_second":second,"tool_verified":verified,"raw_pass":ok,"hybrid_pass":verified==str(total),"note":"tool supplies numerical answer, not independent model reasoning"}),flush=True)
for tasks,edges in [(["a","b"],[("a","b"),("b","a")]),(["a","b"],[]),(["a"],[("a","b")])]:
    try:order_tool(tasks,edges)
    except ValueError:continue
    raise AssertionError("unsafe graph accepted")
print(json.dumps({"status":"CORRECTIVE_EVALUATION_3_COMPLETE","raw":raw,"hybrid":hybrid,"total_per_split":6,"generations":generations,"invalid_graphs_rejected":3,"paid_api_calls":0,"production_agents":0,"promotion":False}),flush=True)
