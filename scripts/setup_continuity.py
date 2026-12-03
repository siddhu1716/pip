"""Install or start optional, checksum-pinned local retrieval and routing models."""
import argparse
import json
import os
import socket
import subprocess
import time
from urllib.request import build_opener, ProxyHandler

from setup_local import data_dir, download, executable

MODELS = {
    "embedding": ("Qwen3-Embedding-0.6B", "370f27d7550e0def9b39c1f16d3fbaa13aa67728", 639150592,
                  "06507c7b42688469c4e7298b0a1e16deff06caf291cf0a5b278c308249c3e439",8098),
    "router": ("Qwen3-0.6B","23749fefcc72300e3a2ad315e1317431b06b590a",639446688,
               "9465e63a22add5354d9bb4b99e90117043c7124007664907259bd16d043bb031",8099),
}


FAST_MODEL = "bge-small-en-v1.5-q8_0.gguf"
FAST_BASE = "https://huggingface.co/ggml-org/bge-small-en-v1.5-Q8_0-GGUF/resolve/f2068edd9b54f2a369549ccc71f70ed273a2a801/"
RANK_BASE = "https://huggingface.co/cross-encoder/ms-marco-MiniLM-L6-v2/resolve/233902d25c440f23af6f7d6e94d2946bac0bee0a/"
FAST_ASSETS = {FAST_MODEL:(FAST_BASE,36685152,"f046db1dc724cf4f6f0a0c5917e922823b73eb1d27b8f9a9c2797f7866974804")}
RANK_ASSETS = {
    "model_quint8_avx2.onnx":(RANK_BASE+"onnx/",23200716,"c80a8b34256ea453093d612e3ac48d3d965a0c0a48c7906709af8b8e28461bf9"),
    "tokenizer.json":(RANK_BASE,711396,"d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66")}

def start(role, install=False):
    root=data_dir();name,rev,size,sha,port=MODELS[role]
    model=name+"-Q8_0.gguf"
    binary=executable(root)
    if not binary:
        raise RuntimeError("Run Set up Pip.cmd first.")
    alias="pip-"+role
    fast = role=="embedding" and (install or (root/"search-ranker"/"model_quint8_avx2.onnx").is_file())
    if fast:
        model=FAST_MODEL
        size=FAST_ASSETS[model][1]
        port=8100
        alias="pip-bge-small-en-v1.5"
        if install:
            download(root,model,FAST_ASSETS)
            rank_dir=root/"search-ranker"
            rank_dir.mkdir(exist_ok=True)
            for filename in RANK_ASSETS:
                download(rank_dir,filename,RANK_ASSETS)
    elif install:
        base=f"https://huggingface.co/Qwen/{name}-GGUF/resolve/{rev}/"
        download(root,model,{model:(base,size,sha)})
    if not (root/model).is_file() or (root/model).stat().st_size!=size:
        raise RuntimeError("Install this model from the Saves tab first.")
    opener=build_opener(ProxyHandler({}))
    def ready():
        try:
            with opener.open(f"http://127.0.0.1:{port}/v1/models",timeout=1) as resp:
                return any(m["id"]==alias for m in json.load(resp)["data"])
        except (OSError,ValueError,KeyError):return False
    if ready():return
    with socket.socket() as sock:
        if sock.connect_ex(("127.0.0.1",port))==0:
            for _ in range(10):
                if ready():return
                time.sleep(.2)
            raise RuntimeError(f"Port {port} is in use.")
    command=[str(binary),"-m",str(root/model),"--alias",alias,"--host","127.0.0.1","--port",str(port),
             "-c","4096","-b","512","-ub","512","-t",str(min(6,os.cpu_count() or 1)),
             "--parallel","1","--no-webui","--offline","--log-disable"]
    if role=="embedding":
        threads=str(min(4 if fast else 8,os.cpu_count() or 1))
        command += ["--threads",threads,"--threads-batch",threads,"--flash-attn","on","--embedding","--pooling","cls" if fast else "last"]
    else:
        command += ["--threads-batch",str(min(6,os.cpu_count() or 1)),"--no-repack","--flash-attn","off","--reasoning","off"]
    with (root/(role+"-startup.log")).open("wb") as log:
        proc=subprocess.Popen(command,cwd=root,stdin=subprocess.DEVNULL,stdout=log,stderr=log,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    for _ in range(140):
        if ready():return
        if proc.poll() is not None:break
        time.sleep(.4)
    if proc.poll() is None:proc.terminate()
    raise RuntimeError(f"Local {role} startup failed. See {role}-startup.log.")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("role",choices=MODELS)
    p.add_argument("--install",action="store_true");args=p.parse_args()
    start(args.role,args.install)
    print(f"Local {args.role} model ready.")
