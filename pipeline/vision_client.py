"""Talk to a vision model on OpenRouter.

usage: python vision_client.py <image> ["what does this show?"]      -> the model's answer

The key is read from ~/.claude/.env (OPENROUTER_KEY) or the environment, so it never lands in the
repository. The model is read from OPENROUTER_MODEL and defaults to the DeepSeek vision model this
project reads floor plans with.

Images are sent as base64 data URLs. OpenRouter prices an image by its pixel count, so the caller
decides how large the image is.

Every answer is cached on disk under the hash of the prompt and the image, so an interrupted run
never pays twice for the same read, and the parse can be changed without spending anything again.
"""
import base64
import hashlib
import json
import os
import pathlib
import re
import time
import urllib.error
import urllib.request

URL = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_MODEL = "deepseek/deepseek-v4-flash-vision-exp"
TIMEOUT = 300
CACHE = pathlib.Path(__file__).parent / "cache" / "vision"

# The model is a reasoning model: left on, it spends the whole token budget thinking and returns
# an empty answer. It is off by default here, and the budget is large enough for a full page.
EXTRA = {"reasoning": {"enabled": False}}


def key():
    k = os.environ.get("OPENROUTER_KEY")
    if k:
        return k.strip()
    env = pathlib.Path.home() / ".claude" / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.startswith("OPENROUTER_KEY="):
                return line.split("=", 1)[1].strip().strip('"')
    raise SystemExit("OPENROUTER_KEY not found in ~/.claude/.env or the environment")


def model():
    return os.environ.get("OPENROUTER_MODEL", DEFAULT_MODEL).strip()


def data_url(image_bytes, mime="image/png"):
    return f"data:{mime};base64," + base64.b64encode(image_bytes).decode()


def ask(prompt, image_bytes=None, mime="image/png", temperature=0.0, max_tokens=3000,
        model_name=None, retries=4, extra=None):
    """Send a prompt, with an optional image, and return the model's text."""
    text, _ = ask_usage(prompt, image_bytes, mime, temperature, max_tokens, model_name, retries, extra)
    return text


def ask_usage(prompt, image_bytes=None, mime="image/png", temperature=0.0, max_tokens=3000,
              model_name=None, retries=4, extra=None):
    """Like ask(), but also return the token usage the API reported, so a run can be costed."""
    content = [{"type": "text", "text": prompt}]
    if image_bytes:
        content.append({"type": "image_url", "image_url": {"url": data_url(image_bytes, mime)}})
    body = {"model": model_name or model(), "messages": [{"role": "user", "content": content}],
            "temperature": temperature, "max_tokens": max_tokens}
    body.update(EXTRA)
    if extra:
        body.update(extra)
    err = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(URL, data=json.dumps(body).encode(), headers={
                "Authorization": f"Bearer {key()}", "Content-Type": "application/json",
                "HTTP-Referer": "https://github.com/Deepkundu98/FindYourHome", "X-Title": "Find Your Home"})
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                data = json.loads(r.read())
            msg = data["choices"][0]["message"]
            text = msg.get("content")
            if isinstance(text, list):  # some providers return content parts
                text = "".join(p.get("text", "") for p in text if isinstance(p, dict))
            if not text:
                raise RuntimeError(f"empty answer: {json.dumps(data)[:200]}")
            return text, data.get("usage") or {}
        except urllib.error.HTTPError as e:
            err = f"{e.code} {e.read()[:200]!r}"
            if e.code < 500 and e.code != 429:
                break
        except Exception as e:
            err = str(e)
        time.sleep(2 * (attempt + 1))
    raise RuntimeError(err)


def _cache_file(prompt, image_bytes, model_name=None):
    h = hashlib.sha256()
    h.update((model_name or model()).encode())
    h.update(prompt.encode())
    h.update(image_bytes or b"")
    return CACHE / (h.hexdigest() + ".json")


def ask_cached(prompt, image_bytes=None, mime="image/png", temperature=0.0, max_tokens=3000,
               model_name=None, extra=None):
    """Ask the model, but only once per (model, prompt, image). Returns {"text", "usage", "cached"}."""
    f = _cache_file(prompt, image_bytes, model_name)
    if f.exists():
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            d["cached"] = True
            return d
        except Exception:
            pass
    text, usage = ask_usage(prompt, image_bytes, mime, temperature, max_tokens, model_name, extra=extra)
    d = {"text": text, "usage": usage}
    try:
        CACHE.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(d), encoding="utf-8")
    except OSError:
        pass
    return d


def ask_json(prompt, image_bytes=None, mime="image/png", temperature=0.0, max_tokens=3000, **kw):
    """Ask for JSON and parse it. Models like to wrap JSON in prose, so the braces are dug out."""
    text = ask(prompt, image_bytes, mime, temperature, max_tokens, **kw)
    return parse_json(text)


def ask_json_cached(prompt, image_bytes=None, mime="image/png", temperature=0.0, max_tokens=3000, **kw):
    """ask_json(), but cached on disk."""
    d = ask_cached(prompt, image_bytes, mime, temperature, max_tokens, **kw)
    d["data"] = parse_json(d["text"])
    return d


def parse_json(text):
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise RuntimeError(f"no JSON in the answer: {text[:200]!r}")
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        try:
            return json.loads(m.group(0).replace("\n", "").replace(",}", "}").replace(",]", "]"))
        except json.JSONDecodeError:
            raise RuntimeError(f"unreadable JSON: {m.group(0)[:200]!r}")


def cost(usage, prompt_price=0.0000002156, completion_price=0.0000006468):
    """Rough cost in dollars of one call, from the token usage the API reported."""
    u = usage or {}
    p = u.get("prompt_tokens") or 0
    c = u.get("completion_tokens") or 0
    return p * prompt_price + c * completion_price


if __name__ == "__main__":
    import sys
    path = pathlib.Path(sys.argv[1])
    q = sys.argv[2] if len(sys.argv) > 2 else "Describe this image."
    print(ask(q, path.read_bytes(), mime="image/" + (path.suffix.lstrip(".") or "png")))
