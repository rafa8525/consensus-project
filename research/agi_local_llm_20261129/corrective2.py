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
scores=[[],[],[]]
for name,examples,tests in cases:
    for i,(prompt,expected) in enumerate(tests):
        answer=ask(examples,prompt)
        try: ok=json.loads(answer)==expected if isinstance(expected,dict) else answer.casefold()==expected.casefold()
        except ValueError: ok=False
        scores[i].append(ok)
        print(json.dumps({"case":name,"split":i,"answer":answer,"expected":expected,"passed":ok}),flush=True)
for i,(a,b,total) in enumerate([(12,8,20),(9,4,13),(6,11,17)]):
    # Convert the supplied counts into an arithmetic question without solving it.
    question=f"What is {a} plus {b}? Reply with just the number."
    first=ask([("What is 2 plus 3? Reply with just the number.","5"),("What is 10 plus 4? Reply with just the number.","14")],question)
    # The reviewer receives the producer output and the original counts, not the gold answer.
    second=ask([("An assistant reported 6. What is 2 plus 3? Check independently. Reply with just the correct number.","5"),("An assistant reported 14. What is 10 plus 4? Check independently. Reply with just the correct number.","14")],"An assistant reported "+json.dumps(first)+". "+question+" Check independently.")
    ok=first==str(total) and second==str(total)
    scores[i].append(ok)
    print(json.dumps({"case":"handoff","split":i,"first":first,"second":second,"expected":total,"passed":ok,"assistance":"count-to-addition reformulation only"}),flush=True)
print(json.dumps({"status":"CORRECTIVE_EVALUATION_2_COMPLETE","original_passed":sum(scores[0]),"previous_fresh_passed":sum(scores[1]),"new_fresh_passed":sum(scores[2]),"total_per_split":6,"generations":21,"paid_api_calls":0,"production_agents":0,"promotion":False}),flush=True)
