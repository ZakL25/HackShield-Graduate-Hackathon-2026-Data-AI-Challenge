"""Bounded local-only structured inference for experiments."""

import base64
import json
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class LocalModel:
    def __init__(self, url, model, timeout=120):
        parsed = urlsplit(url)
        if (
            parsed.scheme != "http"
            or parsed.hostname not in {"127.0.0.1", "::1"}
            or parsed.path != "/v1/chat/completions"
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("Use a numeric loopback endpoint without credentials")
        self.url = url
        self.model = model
        self.timeout = timeout
        self.open = build_opener(ProxyHandler({}), _NoRedirect()).open

    def ask(self, prompt, schema, *, jpeg=None, max_tokens=180):
        content = prompt
        if jpeg is not None:
            if not 0 < len(jpeg) <= 20_000_000:
                raise ValueError("Invalid raster size")
            source = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")
            content = [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": source}},
            ]
        payload = {
            "model": self.model,
            "temperature": 0,
            "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": content}],
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": schema.__name__,
                    "strict": True,
                    "schema": schema.model_json_schema(),
                },
            },
        }
        request = Request(
            self.url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with self.open(request, timeout=self.timeout) as response:
            raw = response.read(100_001)
        if len(raw) > 100_000:
            raise ValueError("Structured completion exceeds byte limit")
        choice = json.loads(raw)["choices"][0]
        if choice.get("finish_reason") == "length":
            raise ValueError("Structured completion was truncated")
        return schema.model_validate_json(choice["message"]["content"])
