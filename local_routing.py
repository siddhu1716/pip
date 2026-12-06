"""Choose a read-only answer source for an optional, local desktop question."""

import json
import re
from urllib.request import ProxyHandler, Request, build_opener


# A request to change something or get instructions belongs in ordinary chat.
_ACTION = re.compile(
    r"^(?:(?:can|could|would) you\s+)?(?:please\s+)?"
    r"(?:save|delete|erase|move|send|create|start|draft|make|write|edit|"
    r"resize|suggest|turn on|turn off|how (?:do|can|should|to))\b",
    re.I,
)
_PROVENANCE = re.compile(
    r"\b(?:i (?:saved|kept|shared|bookmarked|sent|filed)|did i (?:save|keep|bookmark))\b",
    re.I,
)
_COLLECTION = re.compile(r"\bmy (?:saves|bookmarks|library|saved \w+)\b", re.I)
_ITEM = re.compile(
    r"\b(?:notes?|links?|photos?|images?|pictures?|reels?|screenshots?|receipts?|"
    r"references?|manuals?|files?|tickets?|bookmarks?)\b", re.I,
)
# A mistaken checkpoint answer exposes the active project in an unrelated conversation.
# Require a clue that the person is returning to, or asking about, earlier work.
_CONTINUITY = re.compile(
    r"\b(?:resume|continue|checkpoint|next|planned|paused?|stopp(?:ed|ing)|last|"
    r"unfinished|yesterday|was|were|had|left|leave|return(?:ed)?|pick up|about to|break)\b", re.I,
)
_GUIDE = (
    "Classify a message to a personal desktop assistant. A = asking to resume unfinished "
    "work, retrieve its stopping point or recall a next action previously planned. "
    "B = asking to retrieve something already saved, such as a reference, link, image, "
    "receipt or note. C = anything else, including creating new content, editing things, "
    "deleting things, requesting new advice or answering a general question. Answer only A, B or C."
)
_EXAMPLES = (
    ("Which step of my mural was I on yesterday?", "A"),
    ("Find my screenshot of the reserve prices.", "B"),
    ("What should I learn to become a designer?", "C"),
    ("What task did I put aside during the last session?", "A"),
    ("What's in that receipt I sent you last month?", "B"),
    ("List some ideas for a new workshop.", "C"),
    ("What had I decided to work on after the break?", "A"),
    ("Do I have an image of the model I kept?", "B"),
    ("Erase an old photo.", "C"),
)


def explicit_search(question):
    if _ACTION.match(question):
        return False
    return bool(_COLLECTION.search(question) or (_PROVENANCE.search(question) and _ITEM.search(question)))


def intent(question):
    question = question.strip()[:1200]
    if not question or _ACTION.match(question):
        return "chat"
    # A complete checkpoint request is independent of the language model.
    # Extra qualifiers can change the subject and still go through the router.
    if question.casefold().rstrip("?.!").strip() in {
        "where did i leave off", "where was i", "resume my work", "resume my project",
        "what was i working on", "show my last checkpoint",
    }:
        return "checkpoint"
    if explicit_search(question):
        return "search"

    messages = [{"role": "system", "content": _GUIDE}]
    for example, label in _EXAMPLES:
        messages.append({"role": "user", "content": example})
        messages.append({"role": "assistant", "content": label})
    messages.append({"role": "user", "content": question})
    payload = {
        "model": "pip-router",
        "messages": messages,
        "temperature": 0,
        "max_tokens": 1,
        "cache_prompt": True,
        "grammar": 'root ::= "A" | "B" | "C"',
        "chat_template_kwargs": {"enable_thinking": False},
    }
    request = Request(
        "http://127.0.0.1:8099/v1/chat/completions",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with build_opener(ProxyHandler({})).open(request, timeout=4) as response:
            label = json.load(response)["choices"][0]["message"]["content"]
        label = label.strip()
        if label == "A" and _CONTINUITY.search(question):
            return "checkpoint"
        return "search" if label == "B" else "chat"
    except (OSError, ValueError, IndexError, KeyError, TypeError, AttributeError):
        return "chat"
