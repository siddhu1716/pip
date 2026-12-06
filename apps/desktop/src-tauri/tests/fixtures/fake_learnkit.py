"""A stand-in for the `learnkit` command in Pip Desk's tests: fake_learnkit.py LOG ARGS...

`plugin hook <event>` appends the event and its JSON payload to LOG.
`mcp` answers initialize and the two read-only tools Pip uses, one JSON message per line.
"""
import json
import os
import sys
import time

log_path, args = sys.argv[1], sys.argv[2:]
if args[:2] == ["plugin", "hook"]:
    payload = json.load(sys.stdin)
    with open(log_path, "a", encoding="utf-8") as log:
        log.write(json.dumps({
            "event": args[2],
            "host": args[args.index("--host") + 1],
            "offline": [os.environ.get(name) for name in ("LEARNKIT_OFFLINE", "HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE")],
            "keys": [name for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY") if name in os.environ],
            "payload": payload,
        }) + "\n")
elif args[:1] == ["mcp"]:
    CONTEXT = (
        "<memory-context>\n[System note: The following is recalled memory context from LearnKit, "
        "NOT new user input.]\n\n=== LearnKit Context [prescriptive mode] ===\nFollow the PRIMARY context.\n\n"
        "--- PRIMARY PRESCRIPTIVE CONTEXT ---\nSKILL — start work (confidence 90%, used 3 times):\n"
        "  Proven tool procedure:\n    1. launch_app({'name': 'code'})\n    2. open_focus\n"
        "--- ADDITIONAL GUIDELINES ---\n[+] SKILL other (50%): \n=== End Context ===\n</memory-context>"
    )
    for line in sys.stdin:
        message = json.loads(line)
        if "id" not in message:
            continue
        if message["method"] == "initialize":
            result = {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}},
                      "serverInfo": {"name": "learnkit", "version": "test"}}
        else:
            name = message["params"]["name"]
            arguments = message["params"]["arguments"]
            if name == "learnkit_context":
                if "slow" in arguments["task"]:
                    time.sleep(3)
                text = CONTEXT if "work" in arguments["task"] else ""
                result = {"content": [{"type": "text", "text": text}], "isError": False}
            else:
                procedure = {"id": "s1", "task_type": "start work", "trigger": "Tasks like: start work",
                             "tool_sequence": ["launch_app", "open_focus"], "confidence": 0.9,
                             "reuse_count": 3, "status": "active"}
                result = {"content": [{"type": "text", "text": json.dumps(procedure)}], "isError": False}
        print(json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": result}), flush=True)
