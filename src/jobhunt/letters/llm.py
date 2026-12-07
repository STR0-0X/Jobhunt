"""Optional language-model backends (Ollama, Anthropic, OpenAI-compatible)."""

import json
import os
import re
import sys
import urllib.error
import urllib.request

TIMEOUT = 180


# How far num_ctx may be raised automatically when a prompt needs more.
#
# The KV cache is what costs. On an 8B model with grouped-query attention
# (32 layers, 8 KV heads, 128 head dim, fp16) that is
#   2 x 32 x 8 x 128 x 2 bytes = 128 KiB per token
# so 8192 tokens is ~1.0 GiB, 12288 is ~1.5 GiB, 16384 is ~2.0 GiB. With
# llama3.1 8B at Q4 weighing ~4.9 GiB, 16384 lands near 7.4 GiB and still
# fits an 8GB card; past that Ollama spills the cache into system RAM and
# generation slows sharply. So 16384 is the last setting that is still fast
# on this machine, and the ceiling sits there rather than higher: a runaway
# posting should not be able to quietly make every draft crawl.
CTX_CEILING = int(os.environ.get("OLLAMA_CTX_CEILING", "16384"))


# ---------------------------------------------------------------- model


class ModelError(RuntimeError):
    pass


def _post(url, payload, headers):
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        raise ModelError(f"{exc.code} {exc.reason}: {exc.read()[:300].decode('utf-8', 'replace')}")
    except (urllib.error.URLError, OSError) as exc:
        raise ModelError(str(exc))


def call_model(
    prompt: str,
    system: str = "",
    max_tokens: int = 1600,
    json_mode: bool = True,
    temperature: float = 0.3,
) -> str:
    """json_mode=False for calls that want prose.

    Ollama's format:"json" constrains DECODING, so it is not a hint the model
    can decline — ask it for a plain paragraph with this on and it returns
    {"paragraph": "..."}, braces and all, which is exactly what ended up
    printed in a letter that went out.
    """
    backend = os.environ.get("MODEL_BACKEND", "ollama").lower()

    if backend == "ollama":
        host = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
        model = os.environ.get("MODEL_NAME", "llama3.1")
        # For JSON calls this is what stops small local models wrapping the
        # answer in chat ("Sure! Here's the JSON:"), the single most common
        # reason a local run produces nothing at all.
        # num_ctx MATTERS. Ollama's default is 2048 tokens and it silently
        # drops whatever does not fit, from the FRONT of the prompt — which is
        # exactly where facts.md sits. The draft prompt is around 4,800
        # tokens, so by default the model was answering having seen the JSON
        # instructions and the job posting but not most of the applicant's
        # record. That is a better explanation for generic letters than model
        # size is. Raising this costs VRAM for the KV cache: roughly 1GB at
        # 8192 on an 8B model, so lower it if the GPU is tight.
        ctx = int(os.environ.get("OLLAMA_NUM_CTX", "8192"))
        need = (len(system) + len(prompt)) // 4 + max_tokens // 4
        if need > ctx:
            # Do not warn and send it anyway. Ollama drops the overflow from
            # the FRONT, which is where facts.md sits, so the model answers
            # having read the instructions and the posting but not the
            # record - and a letter written without the record is exactly
            # the invented letter every guard in this file exists to stop.
            # These files have to be safe to send without reading them, so
            # the only acceptable outcome is the whole prompt or none of it.
            #
            # num_ctx is per request, so raise it for this call. The cost is
            # VRAM for the KV cache (~128 KiB per token on an 8B model, so
            # ~1GB at 8192). Past what the GPU holds, Ollama spills to system
            # RAM and slows down. Slow and correct beats fast and inventing.
            want = min(CTX_CEILING, ((need + 512) // 1024 + 1) * 1024)
            if want > ctx:
                if not getattr(call_model, "_ctx_said", False):
                    sys.stderr.write(
                        f"  prompt is ~{need} tokens, over the {ctx} context "
                        f"limit - raising it to {want} for this run so your "
                        f"facts are not cut off.\n"
                        f"  To make it permanent: set OLLAMA_NUM_CTX={want}\n"
                    )
                    call_model._ctx_said = True
                ctx = want
            else:
                # Already at the ceiling. Say so loudly rather than quietly
                # drafting from a truncated record.
                sys.stderr.write(
                    f"  ! prompt is ~{need} tokens and the ceiling is "
                    f"{CTX_CEILING}. Your facts WILL be cut off the front.\n"
                    f"  ! Shorten facts.md, or raise CTX_CEILING if the "
                    f"machine can take it.\n"
                )
        body = {
            "model": model,
            "stream": False,
            "options": {"temperature": temperature, "num_predict": max_tokens, "num_ctx": ctx},
            "messages": ([{"role": "system", "content": system}] if system else [])
            + [{"role": "user", "content": prompt}],
        }
        if json_mode:
            body["format"] = "json"
        data = _post(f"{host}/api/chat", body, {})
        return data["message"]["content"]

    if backend == "anthropic":
        key = os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            raise ModelError("ANTHROPIC_API_KEY is not set")
        data = _post(
            "https://api.anthropic.com/v1/messages",
            {
                "model": os.environ.get("MODEL_NAME", "claude-haiku-4-5"),
                "max_tokens": max_tokens,
                "temperature": temperature,
                "system": system or None,
                "messages": [{"role": "user", "content": prompt}],
            },
            {"x-api-key": key, "anthropic-version": "2023-06-01"},
        )
        return "".join(b.get("text", "") for b in data.get("content", []))

    if backend == "openai":
        key = os.environ.get("OPENAI_API_KEY")
        base = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1")
        if not key:
            raise ModelError("OPENAI_API_KEY is not set")
        data = _post(
            f"{base}/chat/completions",
            {
                "model": os.environ.get("MODEL_NAME", "gpt-4o-mini"),
                "max_tokens": max_tokens,
                "temperature": temperature,
                "messages": ([{"role": "system", "content": system}] if system else [])
                + [{"role": "user", "content": prompt}],
            },
            {"Authorization": f"Bearer {key}"},
        )
        return data["choices"][0]["message"]["content"]

    raise ModelError(f"unknown MODEL_BACKEND: {backend}")


# Reasoning models — the DeepSeek-R1 distills, Qwen3 in thinking mode — emit
# their working first, in tags, and only then the answer. Left in, the
# thinking's own braces get parsed as the JSON, and for prose calls the
# thinking IS the paragraph. Stripped here so such a model can be used at all.
_THINK = re.compile(r"<(think|thinking|reasoning)>.*?</\1>", re.S | re.I)


_THINK_OPEN = re.compile(r"<(?:think|thinking|reasoning)>.*\Z", re.S | re.I)


def strip_think(text):
    text = _THINK.sub(" ", str(text or ""))
    # An unclosed tag means the model ran out of tokens mid-thought: there is
    # no answer after it, so everything from the tag on is discarded.
    return _THINK_OPEN.sub(" ", text).strip()


def extract_json(text):
    """Models wrap JSON in prose or fences more often than not."""
    text = strip_think(text).strip()
    fence = re.search(r"```(?:json)?\s*(.+?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    for opener, closer in (("{", "}"), ("[", "]")):
        start, end = text.find(opener), text.rfind(closer)
        if start != -1 and end > start:
            try:
                return json.loads(text[start : end + 1])
            except json.JSONDecodeError:
                continue
    raise ModelError(f"model did not return JSON:\n{text[:400]}")
