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

# Each profile uses one embedding space at a time. Reindex on a model change.
FAST = "pip-bge-small-en-v1.5"
QWEN = "pip-embedding"
SERVERS = {FAST: (8100, 384), QWEN: (8098, 1024)}
COLUMNS = ("title","note","project","ocr","analysis","source")
FIELDS = ",".join(COLUMNS)
MEDIA_INDEX_SUFFIX = ":media-v2"
RERANK_CANDIDATES = 8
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


def backend():
    global _probe_at, _available
    now=time.monotonic()
    with _probe_lock:
        if now >= _probe_at:
            _available = None
            for model, (port, _) in SERVERS.items():
                try:
                    with build_opener(ProxyHandler({})).open(f"http://127.0.0.1:{port}/v1/models",timeout=.35) as resp:
                        if any(m.get("id")==model for m in json.load(resp).get("data",[])):
                            _available = model
                            break
                except (OSError,ValueError):
                    continue
            _probe_at=time.monotonic()+(20 if _available else 4)
    return _available


def available():
    return bool(backend())

def embed(texts, model):
    port, dimensions = SERVERS[model]
    opener = build_opener(ProxyHandler({}))
    def local_json(route, data):
        req = Request(f"http://127.0.0.1:{port}/"+route,data=json.dumps(data).encode(),
                      headers={"Content-Type":"application/json"})
        with opener.open(req,timeout=15) as response:
            return json.load(response)
    def fit(text):
        if len(text.encode("utf-8"))<=480:
            return text
        tokens=local_json("tokenize",{"content":text,"add_special":False})["tokens"]
        if len(tokens)<=480:
            return text
        return local_json("detokenize",{"tokens":tokens[:480]})["content"]
    texts=[fit(text) for text in texts]
    req = Request(f"http://127.0.0.1:{port}/v1/embeddings", data=json.dumps({"model":model,"input":texts,"encoding_format":"float"}).encode(),
                  headers={"Content-Type":"application/json"})
    with opener.open(req, timeout=45) as response:
        records=sorted(json.load(response)["data"],key=lambda r:r["index"])
    if len(records)!=len(texts):
        raise ValueError("The embedding model returned a partial batch.")
    vectors=[]
    for r in records:
        values=r["embedding"]
        norm=math.sqrt(sum(x*x for x in values))
        if len(values)!=dimensions or not norm or not math.isfinite(norm):
            raise ValueError("The embedding model returned an invalid vector.")
        vectors.append(array("f",(x/norm for x in values)).tobytes())
    return vectors


def document(row):
    if row["kind"] == "Note":
        parts = [row["project"], row["title"], row["note"], row["source"], row["analysis"], row["ocr"]]
    else:
        parts = [row["note"], row["ocr"], row["analysis"]]
        if not any(text.strip() for text in parts):
            parts = [row["title"], row["source"] if row["kind"] == "Link" else ""]
        project = row["project"]
        if project and not any(project.casefold() in text.casefold() for text in parts):
            parts.append(project)
    return "\n".join(dict.fromkeys(p[:1600] for p in parts if p))[:4800]


def index_batch(lib, size=8):
    model = backend()
    if not model:
        return 0
    with lib.connection() as db:
        rows=db.execute("""SELECT s.*, CASE WHEN s.kind='Note' THEN ? ELSE ? END AS index_key
            FROM saves s LEFT JOIN save_vector v ON s.id=v.id
            WHERE v.id IS NULL OR v.model != index_key ORDER BY s.rowid LIMIT ?""",
            (model, model + MEDIA_INDEX_SUFFIX, size)).fetchall()
    if not rows:return 0
    texts=[document(row) for row in rows]
    vectors=embed(texts,model)
    with lib.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        for row,original,vec in zip(rows,texts,vectors):
            current=db.execute("SELECT * FROM saves WHERE id=?",(row["id"],)).fetchone()
            if current and current["kind"] == row["kind"] and document(current)==original:
                db.execute("INSERT OR REPLACE INTO save_vector VALUES(?,?,?)",(row["id"],row["index_key"],vec))
    return len(rows)


@lru_cache(maxsize=96)
def query_vector(query, model):
    instruction = "Represent this sentence for searching relevant passages: " if model == FAST else "Instruct: Retrieve the relevant saved item.\nQuery: "
    return embed([instruction + query], model)[0]


def search(lib, query, limit, project="", kind="", since="", semantic=False, origin="", *, unassigned_only=False, topic=None, phone_only=False):
    from saved_items import IMAGES, VIDEOS, PRESENTATIONS, tokens
    terms=sorted(tokens(query))[:32]
    filters=[];params=[]
    if project: filters.append("s.project=?");params.append(project)
    if unassigned_only: filters.append("s.project=''")
    if kind: filters.append("s.kind=?");params.append(kind)
    if topic:
        filters.append("s.id IN (SELECT save_id FROM phone_topic WHERE topic=?)");params.append(topic)
    if phone_only:
        filters.append("s.id IN (SELECT save_id FROM phone_work)")
    if origin:
        filters.append("EXISTS (SELECT 1 FROM source_event e WHERE e.artefact=s.id AND e.origin=?)")
        params.append(origin)
    if since: filters.append("date(s.added)>=date(?)");params.append(since)
    where=" WHERE "+" AND ".join(filters) if filters else ""
    with lib.connection() as db:
        if not query.strip():
            return [dict(r) for r in db.execute("SELECT s.* FROM saves s"+where+" ORDER BY s.added DESC,s.rowid DESC LIMIT ?",(*params,limit))]
        lookup = query.strip()
        exact = []
        if lookup.lower().startswith(("https://","http://")):
            selector = "s.kind='Link' AND s.source=?"
        elif lookup.lower().endswith(tuple(IMAGES | VIDEOS | PRESENTATIONS)):
            selector = "s.kind IN ('Image','Video','Presentation') AND s.title=? COLLATE NOCASE"
        else:
            selector = ""
        if selector:
            sql = ("SELECT s.id FROM saves s" + where + (" AND " if filters else " WHERE ") +
                   selector + " ORDER BY s.added DESC,s.rowid DESC LIMIT ?")
            exact = [r[0] for r in db.execute(sql, (*params, lookup, limit))]
        match=" OR ".join('"'+t+'"' for t in terms)
        kw={}
        if match:
            sql = ("SELECT s.id FROM saves_fts JOIN saves s ON s.rowid=saves_fts.rowid WHERE saves_fts MATCH ?"
                   + (" AND "+" AND ".join(filters) if filters else "")
                   + " ORDER BY bm25(saves_fts,4,5,2,2,3,1),s.rowid DESC LIMIT ?")
            kw={r[0]:idx for idx,r in enumerate(db.execute(sql,(match,*params,max(120,limit))),1)}
        scores={i:1/(20+rank) for i,rank in kw.items()}
        sv={}
        model = backend() if semantic else None
        if model:
            try:
                query_data = array("f",query_vector(query.strip()[:1600],model))
                vecs=db.execute("SELECT v.id,v.vector FROM save_vector v JOIN saves s ON s.id=v.id"+
                    where+(" AND " if filters else " WHERE ")+"v.model IN (?,?)",
                    (*params,model,model + MEDIA_INDEX_SUFFIX)).fetchall()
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
        exact_ids = set(exact)
        candidates = sorted((i for i in scores if i not in exact_ids), key=scores.get, reverse=True)
        ids = exact + candidates[:max(limit - len(exact), RERANK_CANDIDATES)]
        if not ids:return []
        rows={r["id"]:dict(r) for r in db.execute("SELECT * FROM saves WHERE id IN ("+",".join("?" for _ in ids)+")",ids)}
        if model == FAST and sv and len(ids) - len(exact) > 1:
            from local_rerank import rerank
            try:
                batch = slice(len(exact), len(exact) + RERANK_CANDIDATES)
                ids[batch] = rerank(query, ids[batch], rows)
            except (OSError, ImportError, RuntimeError, ValueError):
                pass
        for ident,item in rows.items():
            shared = sorted(set(terms) & tokens(" ".join(item[k] for k in COLUMNS)))
            details = []
            if ident in exact_ids:
                details.append("exact URL" if item["kind"] == "Link" else "exact filename")
            if shared:details.append("words: "+", ".join(shared[:8]))
            if ident in sv:details.append("similar meaning in the saved content")
            item["why_matched"] = " and ".join(details)
        return [rows[i] for i in ids[:limit] if i in rows]
