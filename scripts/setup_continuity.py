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


def start(role, install=False):
    root=data_dir();name,rev,size,sha,port=MODELS[role]
    model=name+"-Q8_0.gguf"
    binary=executable(root)
    if not binary:
        raise RuntimeError("Run Set up Pip.cmd first.")
    if install:
        base=f"https://huggingface.co/Qwen/{name}-GGUF/resolve/{rev}/"
        download(root,model,{model:(base,size,sha)})
    if not (root/model).is_file() or (root/model).stat().st_size!=size:
        raise RuntimeError("Install this model from the Saves tab first.")
    alias="pip-"+role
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
        threads=str(min(8,os.cpu_count() or 1))
        command += ["--threads",threads,"--threads-batch",threads,"--flash-attn","on","--embedding","--pooling","last"]
    else:
        command += ["--threads-batch",str(min(6,os.cpu_count() or 1)),"--no-repack","--flash-attn","off","--reasoning","off"]
    with (root/(role+"-startup.log")).open("wb") as log:
        proc=subprocess.Popen(command,cwd=root,stdin=subprocess.DEVNULL,stdout=log,stderr=log,
                              creationflags=subprocess.CREATE_NO_WINDOW)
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
