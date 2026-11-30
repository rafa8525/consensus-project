"""Internal synthetic experiment, not external validation or general planning."""
import itertools,json,random
from pathlib import Path
import numpy as np
from sklearn.feature_extraction import DictVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.metrics import accuracy_score
# Train on action sequences, never on the held-out object phrases.
TRAIN=[('create','review','archive'),('gather','write','send'),('write','edit','publish'),('cook','eat','wash'),('raise','remove','install'),('write','seal','mail'),('chop','cook','serve'),('fill','sign','submit')]
TEST=[('send report','gather evidence','write report'),('publish book','edit draft','write draft'),('wash dishes','eat dinner','cook dinner'),('archive file','review file','create file'),('install tire','remove flat tire','raise car'),('mail letter','seal envelope','write letter'),('serve soup','chop vegetables','cook soup'),('submit form','sign form','fill form')]
FRESH=[('archive invoice','create invoice','review invoice'),('send memo','write memo','gather notes'),('serve stew','cook stew','chop onions'),('submit application','fill application','sign application')]
NOVEL=[('pack parcel','attach label','ship parcel'),('plant seed','water seed','harvest crop')]
def features(a,b):
    return {'left='+a.split()[0]:1,'right='+b.split()[0]:1}
def fit():
    X=[];y=[]
    for seq in TRAIN:
        for a,b in itertools.combinations(seq,2):
            X.extend([features(a,b),features(b,a)]);y.extend([1,0])
    return make_pipeline(DictVectorizer(),LogisticRegression(C=10,random_state=42)).fit(X,y)
def order(model,tasks):
    if len(tasks)!=3 or len(set(tasks))!=3:return None
    known={v for seq in TRAIN for v in seq}
    if any(t.split()[0] not in known for t in tasks):return None
    edges=[]
    for a,b in itertools.combinations(tasks,2):
        p,q=model.predict([features(a,b),features(b,a)])
        if p==q:return None
        edges.append((a,b) if p else (b,a))
    result=[];remaining=set(tasks)
    while remaining:
        ready=[a for a in remaining if not any(y==a and x in remaining for x,y in edges)]
        if len(ready)!=1:return None
        result.append(ready[0]);remaining.remove(ready[0])
    return tuple(result)
def main():
    model=fit(); results={}
    for name,data,indices in [('known',TEST,[1,2,3,0,4,5,6,7]),('fresh_objects',FRESH,[0,1,6,7])]:
        hits=0;total=0;abstain=0
        for tasks,i in zip(data,indices):
            rank={v:j for j,v in enumerate(TRAIN[i])};gold=tuple(sorted(tasks,key=lambda t:rank[t.split()[0]]))
            for perm in itertools.permutations(tasks):
                answer=order(model,perm);hits+=answer==gold;total+=1;abstain+=answer is None
        results[name]={'correct':hits,'total':total,'abstain':abstain}
    results['novel_verbs']={'abstentions':sum(order(model,p) is None for t in NOVEL for p in itertools.permutations(t)),'total':12}
    results['train_pairs']=48;results['limitations']='Training uses same action sequences as known/fresh-object evaluation; no unseen action relationship claim.'
    print(json.dumps(results,indent=2));Path('planning_results.json').write_text(json.dumps(results,indent=2)+'\n')
if __name__=='__main__':main()
