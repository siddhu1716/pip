"""A local read-only intent router for free-form desktop questions."""
import json
from urllib.request import Request,build_opener,ProxyHandler


def intent(question):
    prompt=("Classify the current request. Return exactly one label: search, checkpoint, chat. "
            "Use search only when the user wants a previously saved item. Use checkpoint only to resume the current project. "
            "General questions and all requests to take action are chat.\nRequest: "+question[:1200])
    req=Request("http://127.0.0.1:8099/v1/chat/completions",data=json.dumps({
        "model":"pip-router","messages":[{"role":"user","content":prompt}],"temperature":0,
        "max_tokens":8,"chat_template_kwargs":{"enable_thinking":False}}).encode(),
        headers={"Content-Type":"application/json"})
    try:
        with build_opener(ProxyHandler({})).open(req,timeout=4) as resp:
            label=json.load(resp)["choices"][0]["message"]["content"].strip().lower().rstrip(".")
            return label if label in ("search","checkpoint") else "chat"
    except (OSError,ValueError,KeyError,IndexError):
        return "chat"
