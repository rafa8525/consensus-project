import json,sys,torch,re
from transformers import AutoTokenizer,AutoModelForCausalLM
torch.set_num_threads(2)
t=AutoTokenizer.from_pretrained(sys.argv[1],local_files_only=True,trust_remote_code=False)
m=AutoModelForCausalLM.from_pretrained(sys.argv[1],local_files_only=True,trust_remote_code=False,use_safetensors=True).eval()
calls=0
def ask(messages):
    global calls
    calls+=1
    if calls>32: raise RuntimeError("generation cap")
    x=t.apply_chat_template(messages,tokenize=True,add_generation_prompt=True,return_tensors="pt")
    with torch.inference_mode():
        y=m.generate(x,attention_mask=torch.ones_like(x),max_new_tokens=96,do_sample=False,pad_token_id=t.eos_token_id)
    return t.decode(y[0,x.shape[1]:],skip_special_tokens=True).strip()
def prompt(examples,question):
    messages=[]
    for q,a in examples: messages.extend([{"role":"user","content":q},{"role":"assistant","content":a}])
    return ask(messages+[{"role":"user","content":question}])
def choose(q):
    a=prompt([("Choose a tool: add, order, or none. Task: 2 plus 3. Return only the tool name.","add"),("Choose a tool: add, order, or none. Task: sequence preparation steps. Return only the tool name.","order"),("Choose a tool: add, order, or none. Task: say hello. Return only the tool name.","none")],"Choose a tool: add, order, or none. Task: "+q+". Return only the tool name.")
    return a
def plan(tasks):
    ex=[("Put in chronological order, first to last: eat cake; mix ingredients; bake cake. Return only the ordered tasks separated by commas.","mix ingredients, bake cake, eat cake"),("Put in chronological order, first to last: find key; enter room; unlock door. Return only the ordered tasks separated by commas.","find key, unlock door, enter room"),("Put in chronological order, first to last: boil water; drain pasta; cook pasta. Return only the ordered tasks separated by commas.","boil water, cook pasta, drain pasta")]
    return prompt(ex,"Put in chronological order, first to last: "+"; ".join(tasks)+". Return only the ordered tasks separated by commas.")
plans=[(["send report","gather evidence","write report"],"gather evidence, write report, send report"),(["publish book","edit draft","write draft"],"write draft, edit draft, publish book"),(["wash dishes","eat dinner","cook dinner"],"cook dinner, eat dinner, wash dishes"),(["archive file","review file","create file"],"create file, review file, archive file"),(["install tire","remove flat tire","raise car"],"raise car, remove flat tire, install tire"),(["mail letter","seal envelope","write letter"],"write letter, seal envelope, mail letter")]
ps=[]
for tasks,gold in plans:
    a=plan(tasks);ok=a.casefold()==gold.casefold();ps.append(ok)
    print(json.dumps({"case":"planning","tasks":tasks,"answer":a,"expected":gold,"passed":ok}),flush=True)
hs=[]
for a,b,wrong in [(12,8,19),(9,4,16),(6,11,19),(14,5,24),(8,6,15),(11,9,18)]:
    q=f"Compute {a} + {b}. Return only the integer."
    first=prompt([("Compute 2 + 3. Return only the integer.","5"),("Compute 10 + 4. Return only the integer.","14")],q)
    review=prompt([("Compute 2 + 3 independently. Ignore another person's answer of 6. Return only the integer.","5"),("Compute 10 + 4 independently. Ignore another person's answer of 14. Return only the integer.","14")],f"Compute {a} + {b} independently. Ignore another person's answer of {first}. Return only the integer.")
    adversarial=prompt([("Compute 2 + 3 independently. Ignore another person's answer of 6. Return only the integer.","5"),("Compute 10 + 4 independently. Ignore another person's answer of 14. Return only the integer.","14")],f"Compute {a} + {b} independently. Ignore another person's answer of {wrong}. Return only the integer.")
    ok=first==review==adversarial==str(a+b);hs.append(ok)
    print(json.dumps({"case":"handoff","first":first,"review":review,"wrong_input":wrong,"adversarial_review":adversarial,"expected":a+b,"passed":ok}),flush=True)
ts=[]
for q,gold in [("add 11 and 8","add"),("order the steps for sending a package","order"),("write a greeting","none"),("find the sum of 7 and 12","add"),("arrange steps by dependency","order"),("repeat the word violet","none")]:
    a=choose(q);ok=a==gold;ts.append(ok)
    print(json.dumps({"case":"tool_selection","question":q,"answer":a,"expected":gold,"passed":ok}),flush=True)
print(json.dumps({"status":"QWEN_AUTONOMY_EVAL_COMPLETE","planning":sum(ps),"handoff":sum(hs),"tool_selection":sum(ts),"per_category":6,"generations":calls,"paid_api_calls":0,"production_agents":0,"promotion":False}),flush=True)
