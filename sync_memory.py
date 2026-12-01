"""Mirror Pip's saved-item text and journal to Supermemory Local on this PC."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import time
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from memory import default_home
from saved_items import SavedItems


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None


def post_local(namespace, key, document, remote):
    url="http://127.0.0.1:6767/ns/"+quote(namespace,safe="")+"/document"
    body=dict(document)
    if remote:
        url+="/"+quote(remote,safe="")
        body.pop("id")
    req=Request(url,data=json.dumps(body).encode(),method="PATCH" if remote else "POST",
                headers={"Authorization":"Bearer "+key,"Content-Type":"application/json"})
    try:
        with build_opener(ProxyHandler({}),NoRedirect()).open(req,timeout=12) as result:
            reply=json.load(result)
    except HTTPError as exc:
        if remote and exc.code==404:
            return post_local(namespace,key,document,None)
        raise RuntimeError(f"Local Supermemory returned HTTP {exc.code}.") from None
    if not isinstance(reply,dict) or reply.get("status")=="failed" or not reply.get("id"):
        raise RuntimeError("Local Supermemory did not accept this document.")
    return str(reply["id"])


def documents(db):
    for row in db.execute("SELECT * FROM events ORDER BY seq"):
        yield {"id":"pip-event-"+row["uid"],"content":row["body"],"date":row["time"],
               "metadata":{"kind":row["kind"],"project":row["project"]}}
    for row in db.execute("SELECT * FROM saves ORDER BY rowid"):
        parts=[row["title"],row["note"],row["ocr"],row["analysis"]]
        if row["kind"] in ("Link","Note"):
            parts.append(row["source"])
        yield {"id":"pip-save-"+row["id"],"content":"\n".join(filter(None,parts)),"date":row["added"],
               "metadata":{"kind":row["kind"],"project":row["project"]}}


def sync(library,namespace,key,send=post_local,dry=False):
    with library.connection() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS supermemory_local_sync(
            namespace TEXT, doc TEXT, digest TEXT, remote TEXT, PRIMARY KEY(namespace,doc))""")
        known={r["doc"]:r for r in db.execute("SELECT * FROM supermemory_local_sync WHERE namespace=?",(namespace,))}
        records=list(documents(db))
    count=0
    for record in records:
        digest=hashlib.sha256(json.dumps(record,sort_keys=True).encode()).hexdigest()
        old=known.get(record["id"])
        if old and old["digest"]==digest:
            continue
        if not dry:
            remote=send(namespace,key,record,old["remote"] if old else None)
            with library.connection() as db:
                db.execute("INSERT OR REPLACE INTO supermemory_local_sync VALUES(?,?,?,?)",
                           (namespace,record["id"],digest,remote))
        count+=1
    return count


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run",action="store_true",help="Count changes without contacting a server.")
    mode.add_argument("--watch",action="store_true",help="Check for changes every minute; Ctrl+C to stop.")
    args=parser.parse_args()
    home=Path(default_home())
    if not (home/"journal.sqlite").is_file():
        parser.exit(1,"Open Pip once to create the library.\n")
    key=os.getenv("PIP_LOCAL_MEMORY_KEY","")
    namespace=os.getenv("PIP_LOCAL_MEMORY_NAMESPACE","desk-buddy")
    if not args.dry_run and not key:
        parser.exit(1,"Set PIP_LOCAL_MEMORY_KEY to the local server's first-boot key.\n")
    try:
        while True:
            try:
                print(sync(SavedItems(home),namespace,key,dry=args.dry_run),
                      "pending" if args.dry_run else "accepted",flush=True)
            except (OSError,RuntimeError,ValueError) as exc:
                if not args.watch:
                    parser.exit(1,str(exc)+"\n")
                print("Retrying in 60 seconds:",exc,flush=True)
            if not args.watch:
                break
            time.sleep(60)
    except KeyboardInterrupt:
        pass
