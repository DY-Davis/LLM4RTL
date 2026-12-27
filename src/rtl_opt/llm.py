import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from .models import PipelineError


def request_completion(prompt, model, timeout):
    key = os.environ.get(model.api_key_env)
    if not key:
        raise PipelineError("MODEL_CONFIG_ERROR", f"Missing environment variable {model.api_key_env}")
    body = {"model": model.model, "messages": [{"role": "user", "content": prompt}],
            "max_tokens": model.max_output_tokens, "stream": False}
    if model.thinking is not None:
        body["thinking"] = {"type": model.thinking}
    if model.temperature is not None:
        body["temperature"] = model.temperature
    request = urllib.request.Request(model.base_url.rstrip("/") + "/chat/completions",
                                     data=json.dumps(body).encode(),
                                     headers={"Authorization": "Bearer " + key,
                                              "Content-Type": "application/json"})
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None
    with urllib.request.build_opener(NoRedirect).open(request, timeout=timeout) as response:
        return json.load(response)


class ModelClient:
    def __init__(self, model, budget):
        self.model, self.budget, self.mock_index = model, budget, 0

    def complete(self, prompt):
        model = self.model
        if model.backend == "deepseek" and not os.environ.get(model.api_key_env):
            raise PipelineError("MODEL_CONFIG_ERROR", f"Set {model.api_key_env}")
        for attempt in range(model.max_retries + 1):
            reservation = self.budget.reserve(prompt, model.max_output_tokens, model)
            start = time.monotonic()
            record = {"backend": model.backend, "model": model.model, "attempt": attempt,
                      "status": "ERROR", "usage": None}
            retry = False
            try:
                if model.backend == "mock":
                    if not model.mock_responses:
                        raise PipelineError("MODEL_CONFIG_ERROR", "Mock response files required")
                    path = model.mock_responses[min(self.mock_index, len(model.mock_responses)-1)]
                    self.mock_index += 1
                    text = Path(path).read_text(encoding="utf-8")
                    record.update(status="MOCK")
                    return text
                data = request_completion(prompt, model, self.budget.timeout(model.timeout))
                record["usage"] = data.get("usage")
                choice = data["choices"][0]
                finish_reason = choice.get("finish_reason")
                record["finish_reason"] = finish_reason
                if finish_reason != "stop":
                    record["error"] = f"Response did not finish normally (finish_reason={finish_reason})"
                    raise PipelineError("MODEL_OUTPUT_ERROR", record["error"])
                text = choice["message"]["content"]
                if not isinstance(text, str) or not text.strip():
                    raise PipelineError("MODEL_OUTPUT_ERROR", "Empty model response")
                record["status"] = "OK"
                return text
            except urllib.error.HTTPError as exc:
                retry = exc.code in (429, 500, 502, 503, 504)
                record["error"] = f"HTTP {exc.code}"
                if not retry or attempt == model.max_retries:
                    raise PipelineError("MODEL_ERROR", record["error"]) from None
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                retry = True
                record["error"] = type(exc).__name__
                if attempt == model.max_retries:
                    raise PipelineError("MODEL_ERROR", record["error"]) from None
            except (KeyError, ValueError, TypeError, IndexError):
                raise PipelineError("MODEL_OUTPUT_ERROR", "Malformed endpoint response") from None
            finally:
                record["seconds"] = time.monotonic() - start
                self.budget.settle(reservation, record, model)
            if retry:
                delay = min(2 ** attempt, self.budget.remaining())
                if delay <= 0:
                    raise PipelineError("BUDGET_EXHAUSTED", "No retry time remains")
                time.sleep(delay)
