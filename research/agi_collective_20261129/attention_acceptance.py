"""Compare pinned CPU checkpoint before/after normalization in separate processes."""
import gc, hashlib, json, logging, os, subprocess, sys, tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from attention_repair import normalize
from types import SimpleNamespace

def worker(mode, model, output):
    import torch
    from transformers import AutoConfig, AutoTokenizer, AutoModelForCausalLM
    torch.set_num_threads(2)
    torch.manual_seed(43)
    cfg=AutoConfig.from_pretrained(model,local_files_only=True,trust_remote_code=False)
    assert cfg.model_type=="qwen2" and cfg.use_sliding_window is False
    if mode=="repaired": normalize(cfg)
    t=AutoTokenizer.from_pretrained(model,local_files_only=True,trust_remote_code=False,padding_side="left")
    m=AutoModelForCausalLM.from_pretrained(model,config=cfg,local_files_only=True,trust_remote_code=False,use_safetensors=True,attn_implementation="sdpa").eval()
    assert m.config._attn_implementation=="sdpa"
    prompts=["Review my calendar.","Check bills and packages.","Do not send email.","Summarize my appointments for tomorrow.","A synthetic test of attention and padding."]
    x=t(prompts,padding=True,return_tensors="pt")
    with torch.inference_mode():
        logits=m(**x).logits[:,-1,:].float()
        ids=m.generate(**x,max_new_tokens=12,do_sample=False,pad_token_id=t.eos_token_id,use_cache=True)
    assert torch.isfinite(logits).all()
    torch.save({"logits":logits,"ids":ids},output)
    print("ATTENTION_WORKER",mode,"window",m.config.sliding_window,flush=True)

def main(model):
    import torch
    for cfg in [SimpleNamespace(model_type="other",use_sliding_window=False),SimpleNamespace(model_type="qwen2",use_sliding_window=True),SimpleNamespace(model_type="qwen2")]:
        try: normalize(cfg)
        except ValueError: pass
        else: raise AssertionError("unsafe configuration accepted")
    original=Path(model)/"config.json"
    digest=hashlib.sha256(original.read_bytes()).hexdigest()
    with tempfile.TemporaryDirectory() as tmp:
        logs={}
        for mode in ("baseline","repaired"):
            p=subprocess.run([sys.executable,"-I",__file__,"worker",mode,model,str(Path(tmp)/mode)],capture_output=True,text=True,timeout=180)
            print(p.stdout,p.stderr,flush=True)
            assert p.returncode==0
            logs[mode]=p.stdout+p.stderr
        warning="Sliding Window Attention is enabled but not implemented"
        assert warning in logs["baseline"],"baseline warning not reproduced"
        assert warning not in logs["repaired"],"repair still warns"
        a,b=[torch.load(Path(tmp)/mode,weights_only=True) for mode in ("baseline","repaired")]
        assert torch.equal(a["ids"],b["ids"]),"greedy generation differs"
        torch.testing.assert_close(a["logits"],b["logits"],rtol=1e-4,atol=1e-4)
        assert hashlib.sha256(original.read_bytes()).hexdigest()==digest
        print(json.dumps({"status":"ATTENTION_REPAIR_PASSED","prompts":5,"negative_checks":3,"generated_ids_equal":True,"max_logit_delta":float((a["logits"]-b["logits"]).abs().max()),"baseline_warning":True,"repaired_warning":False,"checkpoint_config_unchanged":True}),flush=True)
if __name__=="__main__":
    if len(sys.argv)==5 and sys.argv[1]=="worker": worker(*sys.argv[2:])
    else: main(sys.argv[1])
