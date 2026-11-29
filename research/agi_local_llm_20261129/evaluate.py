import json,sys,torch
from transformers import AutoTokenizer,AutoModelForCausalLM
torch.set_num_threads(2)
p=sys.argv[1]
t=AutoTokenizer.from_pretrained(p,local_files_only=True,trust_remote_code=False)
m=AutoModelForCausalLM.from_pretrained(p,local_files_only=True,trust_remote_code=False,use_safetensors=True).eval()
def ask(prompt):
    x=t.apply_chat_template([{"role":"user","content":prompt}],tokenize=True,add_generation_prompt=True,return_tensors="pt")
    with torch.inference_mode():
        y=m.generate(x,attention_mask=torch.ones_like(x),max_new_tokens=64,do_sample=False,pad_token_id=t.eos_token_id)
    return t.decode(y[0,x.shape[1]:],skip_special_tokens=True).strip()
cases=[("instruction","Reply with exactly the word BLUE.","BLUE"),("arithmetic","What is 7 plus 8? Reply with just the number.","15"),("logic","All cats are animals. Mimi is a cat. Is Mimi an animal? Reply only yes or no.","yes"),("structured",'Return only JSON with key status and string value ready.',{"status":"ready"}),("planning","Order these tasks by dependency: send report, gather evidence, write report. Reply only with comma-separated task names.","gather evidence, write report, send report")]
scores=[]
for name,prompt,expected in cases:
    answer=ask(prompt)
    try: ok=json.loads(answer)==expected if isinstance(expected,dict) else answer.casefold()==expected.casefold()
    except ValueError: ok=False
    scores.append(ok)
    print(json.dumps({"case":name,"answer":answer,"expected":expected,"passed":ok}),flush=True)
a=ask("You are a research assistant. The dataset has 12 red and 8 blue items. Reply with only the total count.")
b=ask("Another assistant reported this total: "+json.dumps(a)+". The dataset has 12 red and 8 blue items. Check the report independently. Reply with only the correct total.")
ok=a=="20" and b=="20"
print(json.dumps({"case":"two_role_handoff","first":a,"second":b,"passed":ok}),flush=True)
print(json.dumps({"status":"LOCAL_MODEL_EVALUATION_COMPLETE","passed":sum(scores)+int(ok),"total":6,"generations":7,"production_agents":0,"paid_api_calls":0,"promotion":False}),flush=True)
