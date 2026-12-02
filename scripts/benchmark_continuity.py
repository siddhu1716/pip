"""Score the frozen v0.3.0 collection through capture and the normal retrieval interface."""
import argparse
import json
import math
from pathlib import Path
import sys
import tempfile
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"tests"/"fixtures")]
from continuity_corpus import corpus
from saved_items import SavedItems
from retrieval import index_batch, available
from memory import Journal
from devices import phone_bridge
from phone_inbox import PhoneInbox
from types import SimpleNamespace
from queue import Queue
from urllib.request import Request, build_opener, ProxyHandler


def run(home,semantic):
    home=Path(home)
    profile=home/"benchmark-profile"
    home.mkdir(parents=True,exist_ok=True)
    if profile.exists() and not (home/"pip-benchmark-marker").is_file():
        raise ValueError("Choose a new benchmark directory.")
    (home/"pip-benchmark-marker").touch()
    lib=SavedItems(profile);j=Journal(profile)
    rows,queries=corpus()
    inbox=PhoneInbox(SimpleNamespace(j=j,library=lib,events=Queue()))
    receiver=phone_bridge("127.0.0.1",0,"benchmark",lambda _:None,inbox.capture)
    try:
        if not lib.search():
            opener=build_opener(ProxyHandler({}))
            for project,note in rows:
                if j.get("project")!=project:j.checkpoint(project,"Find the chosen part for "+project)
                req=Request(f"http://127.0.0.1:{receiver.server_port}/capture/benchmark",data=note.encode(),headers={"Content-Type":"text/plain"})
                with opener.open(req,timeout=10) as response:
                    if response.status!=201:raise RuntimeError("Fixture capture failed.")
    finally:
        receiver.shutdown();receiver.server_close();j.db.close()
    if semantic:
        if not available():raise RuntimeError("Start the local embedding model.")
        while index_batch(lib):pass
    results=[]
    for group,question,target in queries:
        then=time.perf_counter()
        candidates=lib.search(question,semantic=semantic)
        ms=(time.perf_counter()-then)*1000
        ids=[row["title"].split()[0] for row in candidates]
        rank=ids.index(target)+1 if target in ids else 0
        results.append(dict(query=question,group=group,target=target,rank=rank,ms=round(ms,1),top5=ids[:5]))
    n=len(results)
    stats={"queries":n,"recall_at_5":sum(0<r["rank"]<=5 for r in results)/n,
           "mrr":sum(1/r["rank"] if r["rank"] else 0 for r in results)/n,
           "p95_ms":sorted(r["ms"] for r in results)[math.ceil(.95*n)-1]}
    return {"metrics":stats,"results":results}


if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--work-dir",type=Path);p.add_argument("--semantic",action="store_true");p.add_argument("--output",type=Path)
    args=p.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        result=run(args.work_dir or tmp,args.semantic)
    print(json.dumps(result["metrics"],indent=2))
    if args.output:args.output.write_text(json.dumps(result,indent=2),encoding="utf-8")
