"""Indexed keyword search and optional loopback Qwen embeddings for saved artefacts."""
from array import array
from functools import lru_cache
from threading import Lock
import json
import math
import re
import sqlite3
import time
from urllib.request import build_opener, ProxyHandler, Request

MODEL = "pip-embedding"
URL = "http://127.0.0.1:8098/v1/embeddings"
COLUMNS = ("title","note","project","ocr","analysis","source")
FIELDS = ",".join(COLUMNS)
_probe_at = 0
_available = False
_probe_lock = Lock()


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS save_vector(
        id TEXT PRIMARY KEY REFERENCES saves(id) ON DELETE CASCADE, model TEXT NOT NULL, vector BLOB NOT NULL)""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS invalidate_save_vector AFTER UPDATE OF title,note,source,project,ocr,analysis ON saves
        BEGIN DELETE FROM save_vector WHERE id=new.id; END""")
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='saves_fts'").fetchone():
        return
    db.execute("CREATE VIRTUAL TABLE saves_fts USING fts5("+FIELDS+",content='saves',content_rowid='rowid',tokenize='unicode61')")
    new=",".join("new."+c for c in COLUMNS);old=",".join("old."+c for c in COLUMNS)
    insert=f"INSERT INTO saves_fts(rowid,{FIELDS}) VALUES(new.rowid,{new});"
    delete=f"INSERT INTO saves_fts(saves_fts,rowid,{FIELDS}) VALUES('delete',old.rowid,{old});"
    db.execute("CREATE TRIGGER saves_fts_insert AFTER INSERT ON saves BEGIN "+insert+" END")
    db.execute("CREATE TRIGGER saves_fts_delete AFTER DELETE ON saves BEGIN "+delete+" END")
    db.execute("CREATE TRIGGER saves_fts_update AFTER UPDATE OF "+FIELDS+" ON saves BEGIN "+delete+insert+" END")
    db.execute("INSERT INTO saves_fts(saves_fts) VALUES('rebuild')")
    if sqlite3.sqlite_version_info >= (3,42,0):
        db.execute("INSERT INTO saves_fts(saves_fts,rank) VALUES('secure-delete',1)")


def available():
    global _probe_at, _available
    now=time.monotonic()
    with _probe_lock:
        if now >= _probe_at:
            try:
                with build_opener(ProxyHandler({})).open("http://127.0.0.1:8098/v1/models",timeout=.35) as resp:
                    _available = any(m.get("id")==MODEL for m in json.load(resp).get("data",[]))
            except (OSError,ValueError):
                _available=False
            _probe_at=time.monotonic()+(20 if _available else 4)
    return _available


def embed(texts):
    req = Request(URL, data=json.dumps({"model":MODEL,"input":texts,"encoding_format":"float"}).encode(),
                  headers={"Content-Type":"application/json"})
    with build_opener(ProxyHandler({})).open(req, timeout=45) as response:
        records=sorted(json.load(response)["data"],key=lambda r:r["index"])
    if len(records)!=len(texts):
        raise ValueError("The embedding model returned a partial batch.")
    vectors=[]
    for r in records:
        values=r["embedding"]
        norm=math.sqrt(sum(x*x for x in values))
        if len(values)!=1024 or not norm or not math.isfinite(norm):
            raise ValueError("The embedding model returned an invalid vector.")
        vectors.append(array("f",(x/norm for x in values)).tobytes())
    return vectors


def document(row):
    parts=[row["project"],row["title"],row["note"]]
    if row["kind"] in ("Note","Link"):parts.append(row["source"])
    parts.extend((row["analysis"],row["ocr"]))
    return "\n".join(dict.fromkeys(p[:1600] for p in parts if p))[:4800]


def index_batch(lib, size=8):
    if not available():
        return 0
    with lib.connection() as db:
        rows=db.execute("""SELECT s.* FROM saves s LEFT JOIN save_vector v ON s.id=v.id
            WHERE v.id IS NULL OR v.model!=? ORDER BY s.rowid LIMIT ?""",(MODEL,size)).fetchall()
    if not rows:return 0
    texts=[document(row) for row in rows]
    vectors=embed(texts)
    with lib.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        for row,original,vec in zip(rows,texts,vectors):
            current=db.execute("SELECT * FROM saves WHERE id=?",(row["id"],)).fetchone()
            if current and document(current)==original:
                db.execute("INSERT OR REPLACE INTO save_vector VALUES(?,?,?)",(row["id"],MODEL,vec))
    return len(rows)


@lru_cache(maxsize=96)
def query_vector(query):
    return embed(["Instruct: Retrieve the relevant saved item.\nQuery: "+query])[0]


def search(lib, query, limit, project="", kind="", since="", semantic=False):
    from saved_items import tokens
    terms=sorted(tokens(query))[:32]
    filters=[];params=[]
    if project: filters.append("s.project=?");params.append(project)
    if kind: filters.append("s.kind=?");params.append(kind)
    if since: filters.append("date(s.added)>=date(?)");params.append(since)
    where=" WHERE "+" AND ".join(filters) if filters else ""
    with lib.connection() as db:
        if not query.strip():
            return [dict(r) for r in db.execute("SELECT s.* FROM saves s"+where+" ORDER BY s.added DESC,s.rowid DESC LIMIT ?",(*params,limit))]
        match=" OR ".join('"'+t+'"' for t in terms)
        kw={}
        if match:
            sql = ("SELECT s.id FROM saves_fts JOIN saves s ON s.rowid=saves_fts.rowid WHERE saves_fts MATCH ?"
                   + (" AND "+" AND ".join(filters) if filters else "")
                   + " ORDER BY bm25(saves_fts,4,5,2,2,3,1),s.rowid DESC LIMIT ?")
            kw={r[0]:idx for idx,r in enumerate(db.execute(sql,(match,*params,max(120,limit))),1)}
        scores={i:1/(20+rank) for i,rank in kw.items()}
        sv={}
        if semantic and available():
            try:
                query_data = array("f",query_vector(query.strip()[:1600]))
                vecs=db.execute("SELECT v.id,v.vector FROM save_vector v JOIN saves s ON s.id=v.id"+
                    where+(" AND " if filters else " WHERE ")+"v.model=?",(*params,MODEL)).fetchall()
                import numpy as np
                if vecs:
                    matrix=np.frombuffer(b"".join(row[1] for row in vecs),dtype=np.float32).reshape(len(vecs),-1)
                    sims=np.einsum("ij,j->i",matrix,np.asarray(query_data),optimize=False)
                    sv={row[0]:float(sim) for row,sim in zip(vecs,sims) if sim>=.22}
            except (OSError,ValueError,KeyError,ImportError):
                sv={}
        if sv:
            for ident,sim in sv.items():
                scores[ident]=sim+.052*(1-(min(kw.get(ident,121),121)-1)/120) if ident in kw else sim
            for ident in kw.keys()-sv.keys():
                scores[ident]=.22+scores[ident]
        ids=sorted(scores,key=scores.get,reverse=True)[:limit]
        if not ids:return []
        rows={r["id"]:dict(r) for r in db.execute("SELECT * FROM saves WHERE id IN ("+",".join("?" for _ in ids)+")",ids)}
        for ident,item in rows.items():
            shared = sorted(set(terms) & tokens(" ".join(item[k] for k in COLUMNS)))
            details = []
            if shared:details.append("words: "+", ".join(shared[:8]))
            if ident in sv:details.append("similar meaning in the saved content")
            item["why_matched"] = " and ".join(details)
        return [rows[i] for i in ids if i in rows]
