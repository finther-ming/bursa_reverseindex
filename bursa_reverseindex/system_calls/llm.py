import json
import urllib.request

REQUEST_TIMEOUT = 300
DEFAULT_MAX_TOKENS = 300
DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class LlmUnavailable(Exception):
    pass


def chat_json(endpoint: str, model: str, messages: list[dict[str, str]], schema: dict,
              max_tokens: int = DEFAULT_MAX_TOKENS) -> str:
    body = {
        "model": model,
        "temperature": 0,
        "max_tokens": max_tokens,
        "messages": messages,
        "response_format": {"type": "json_schema", "json_schema": {"name": "answer", "schema": schema}},
    }
    request = urllib.request.Request(
        endpoint.rstrip("/") + "/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with DIRECT.open(request, timeout=REQUEST_TIMEOUT) as response:
            payload = json.loads(response.read().decode("utf-8"))
        return payload["choices"][0]["message"]["content"] or ""
    except (OSError, ValueError, KeyError, IndexError, TypeError) as error:
        raise LlmUnavailable(f"{type(error).__name__}: {error}") from error
