"""Streaming text and image responses for the small desktop composer."""

import base64
from io import BytesIO
import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen, build_opener, ProxyHandler

LOCAL = "http://127.0.0.1:8097/v1/chat/completions"
CLOUD = "https://api.openai.com/v1/chat/completions"


def encode_image(image):
    image = image.convert("RGB")
    image.thumbnail((1120, 1120))
    output = BytesIO()
    image.save(output, format="JPEG", quality=88)
    return "data:image/jpeg;base64," + base64.b64encode(output.getvalue()).decode(
        "ascii"
    )


def stream_reply(prompt, mode="local", image=None, on_text=None, *, max_tokens=384):
    headers = {"Content-Type": "application/json", "Accept": "text/event-stream"}
    if mode == "openai":
        key = os.getenv("OPENAI_API_KEY", "").strip()
        if not key:
            raise ValueError(
                "Set OPENAI_API_KEY on your PC, then restart Pip to use OpenAI."
            )
        headers["Authorization"] = "Bearer " + key
        url, model = CLOUD, os.getenv("PIP_OPENAI_MODEL", "gpt-4.1-mini")
    elif mode == "local":
        url, model = LOCAL, "pip-local"
    else:
        raise ValueError("Unknown reply provider.")
    content = [{"type": "text", "text": prompt}]
    if image is not None:
        content.append({"type": "image_url", "image_url": {"url": encode_image(image)}})
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": content}],
        "stream": True,
        "max_tokens": max_tokens,
    }
    if mode == "local":
        payload["chat_template_kwargs"] = {"enable_thinking": False}
    req = Request(url, data=json.dumps(payload).encode(), headers=headers)
    result = ""
    complete = False
    try:
        open_request = (
            build_opener(ProxyHandler({})).open if mode == "local" else urlopen
        )
        with open_request(req, timeout=120) as response:
            for line in response:
                if not line.startswith(b"data:"):
                    continue
                chunk = line[5:].strip()
                if chunk == b"[DONE]":
                    complete = True
                    break
                if not chunk:
                    continue
                event = json.loads(chunk)
                if event.get("error"):
                    raise ValueError("The model stopped before completing this reply.")
                choices = event.get("choices", [])
                if choices:
                    piece = choices[0].get("delta", {}).get("content") or ""
                    if piece:
                        result += piece
                        if on_text:
                            on_text(result)
    except HTTPError as exc:
        raise ValueError(
            f"{mode} returned HTTP {exc.code}. Check the model and credentials."
        ) from exc
    except (URLError, TimeoutError) as exc:
        detail = (
            "Start local AI from Pip’s + menu."
            if mode == "local"
            else "Check your network and API key."
        )
        raise ValueError(detail) from exc
    if not complete or not result.strip():
        raise ValueError("The reply was interrupted or empty. Try the question again.")
    return result.strip()
