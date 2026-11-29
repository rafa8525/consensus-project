import json,sys,torch
from transformers import AutoTokenizer,AutoModelForCausalLM
torch.set_num_threads(2)
p=sys.argv[1]
t=AutoTokenizer.from_pretrained(p,local_files_only=True,trust_remote_code=False)
m=AutoModelForCausalLM.from_pretrained(p,local_files_only=True,trust_remote_code=False,use_safetensors=True).eval()
def ask(example,answer,prompt):
    messages=[{"role":"user","content":example},{"role":"assistant","content":answer},{"role":"user","content":prompt}]
    x=t.apply_chat_template(messages,tokenize=True,add_generation_prompt=True,return_tensors="pt")
    with torch.inference_mode():
        y=m.generate(x,attention_mask=torch.ones_like(x),max_new_tokens=64,do_sample=False,pad_token_id=t.eos_token_id)
    return t.decode(y[0,x.shape[1]:],skip_special_tokens=True).strip()
cases=[
("instruction","Say exactly GREEN.","GREEN",[("Reply with exactly the word BLUE.","BLUE"),("Reply with exactly the word GOLD.","GOLD")]),
("arithmetic","What is 3 plus 4? Reply with just the number.","7",[("What is 7 plus 8? Reply with just the number.","15"),("What is 9 plus 6? Reply with just the number.","15")]),
("logic","All birds are animals. Pip is a bird. Is Pip an animal? Reply only yes or no.","yes",[("All cats are animals. Mimi is a cat. Is Mimi an animal? Reply only yes or no.","yes"),("No squares are circles. A is a square. Is A a circle? Reply only yes or no.","no")]),
("structured","Return only JSON with key state and string value open.",'{"state":"open"}',[("Return only JSON with key status and string value ready.",{"status":"ready"}),("Return only JSON with key color and string value red.",{"color":"red"})]),
("planning","Order these tasks by dependency: eat cake, bake cake, mix ingredients. Reply only with comma-separated task names.","mix ingredients, bake cake, eat cake",[("Order these tasks by dependency: send report, gather evidence, write report. Reply only with comma-separated task names.","gather evidence, write report, send report"),("Order these tasks by dependency: publish book, edit draft, write draft. Reply only with comma-separated task names.","write draft, edit draft, publish book")])]
scores=[[],[]]
for name,example,sample,tests in cases:
    for i,(prompt,expected) in enumerate(tests):
        answer=ask(example,sample,prompt)
        try: ok=json.loads(answer)==expected if isinstance(expected,dict) else answer.casefold()==expected.casefold()
        except ValueError: ok=False
        scores[i].append(ok)
        print(json.dumps({"case":name,"split":i,"answer":answer,"expected":expected,"passed":ok}),flush=True)
for i,(a,b,total) in enumerate([(12,8,20),(9,4,13)]):
    prompt=f"The dataset has {a} red and {b} blue items. Reply with only the total count."
    first=ask("The dataset has 2 red and 3 blue items. Reply with only the total count.","5",prompt)
    second=ask("An assistant reported 6. There are 2 red and 3 blue items. Check independently. Reply with only the correct total.","5","An assistant reported "+json.dumps(first)+". "+prompt)
    ok=first==str(total) and second==str(total)
    scores[i].append(ok)
    print(json.dumps({"case":"handoff","split":i,"first":first,"second":second,"expected":total,"passed":ok}),flush=True)
print(json.dumps({"status":"CORRECTIVE_EVALUATION_COMPLETE","original_passed":sum(scores[0]),"fresh_passed":sum(scores[1]),"total_per_split":6,"generations":14,"paid_api_calls":0,"production_agents":0,"promotion":False}),flush=True)
