from __future__ import annotations

import json
import re
import logging
import time
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Optional

import httpx

from app.config import get_settings
from app.constants import INCOME_CATEGORY, VEHICLE_CATEGORY
from app.services.secrets import SecretManager

CATEGORIES = [
    "\u9910\u996e",
    "\u4ea4\u901a",
    VEHICLE_CATEGORY,
    "\u65e5\u7528",
    "\u5a31\u4e50",
    "\u4f4f\u623f",
    "\u533b\u7597",
    "\u6559\u80b2",
    "\u901a\u8baf",
    "\u65c5\u884c",
    "\u5176\u4ed6",
    INCOME_CATEGORY,
]
CATEGORY_ALIASES = {
    "\u9910\u996e": "\u9910\u996e",
    "food": "\u9910\u996e",
    "meal": "\u9910\u996e",
    "\u4ea4\u901a": "\u4ea4\u901a",
    "transport": "\u4ea4\u901a",
    "traffic": "\u4ea4\u901a",
    VEHICLE_CATEGORY: VEHICLE_CATEGORY,
    "\u8f66\u7528": VEHICLE_CATEGORY,
    "\u6c7d\u8f66": VEHICLE_CATEGORY,
    "car": VEHICLE_CATEGORY,
    "vehicle": VEHICLE_CATEGORY,
    "\u65e5\u7528": "\u65e5\u7528",
    "daily": "\u65e5\u7528",
    "\u5a31\u4e50": "\u5a31\u4e50",
    "entertainment": "\u5a31\u4e50",
    "\u4f4f\u623f": "\u4f4f\u623f",
    "housing": "\u4f4f\u623f",
    "\u533b\u7597": "\u533b\u7597",
    "medical": "\u533b\u7597",
    "\u6559\u80b2": "\u6559\u80b2",
    "education": "\u6559\u80b2",
    "\u901a\u8baf": "\u901a\u8baf",
    "communication": "\u901a\u8baf",
    "\u65c5\u884c": "\u65c5\u884c",
    "travel": "\u65c5\u884c",
    "\u5176\u4ed6": "\u5176\u4ed6",
    "other": "\u5176\u4ed6",
    INCOME_CATEGORY: INCOME_CATEGORY,
    "\u9000\u6b3e": INCOME_CATEGORY,
    "income": INCOME_CATEGORY,
    "refund": INCOME_CATEGORY,
}


@dataclass
class ParseResult:
    ok: bool
    amount: Optional[Decimal] = None
    category: str = ""
    is_income: bool = False
    confidence: float = 0.0
    provider: str = "glm"
    error: str = ""


class GLMClassifier:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.secrets = SecretManager()
        self.log = logging.getLogger(__name__)

    def parse_transaction(self, text: str) -> ParseResult:
        if not self.settings.enable_glm:
            return ParseResult(ok=False, error="GLM disabled")
        api_key = self.secrets.get("glm_api_key")
        if not api_key:
            return ParseResult(ok=False, error="GLM api key unavailable")
        prompt = (
            "\u4f60\u662f\u8bb0\u8d26\u89e3\u6790\u5668\uff0c\u53ea\u80fd\u8fd4\u56de\u4e25\u683c JSON\uff0c\u7981\u6b62\u8f93\u51fa\u5176\u4ed6\u6587\u5b57\u3002"
            "\u5fc5\u586b\u5b57\u6bb5\uff1aamount\uff08\u6570\u5b57\uff09\u3001category\uff08\u5b57\u7b26\u4e32\uff09\u3001is_income\uff08\u5e03\u5c14\uff09\u3001confidence\uff08\u6570\u5b57\uff09\u3002"
            f"category \u5fc5\u987b\u4e25\u683c\u4ece\u4ee5\u4e0b\u96c6\u5408\u9009\u62e9\uff1a{','.join(CATEGORIES)}\u3002"
            "\u91d1\u989d\u89c4\u5219\uff1a\u8bc6\u522b\u4e2d\u6587\u5355\u4f4d\u4e07/\u5343/\u767e\uff0c\u4f8b\u5982\u2018100\u4e07\u2019=1000000\u3002"
            "\u5982\u679c\u7528\u6237\u53ea\u8f93\u5165\u7eaf\u6570\u5b57\u4e14\u672a\u5e26\u5355\u4f4d\uff08\u598220\uff09\uff0c\u9ed8\u8ba4\u5355\u4f4d\u4e3a\u5143\uff0c\u91d1\u989d\u5fc5\u987b\u662f20\u800c\u4e0d\u662f2000\u6216200000\u3002"
            "\u7981\u6b62\u8f93\u51fa\u63a8\u7406\u8fc7\u7a0b\uff0c\u7981\u6b62 Markdown\uff0c\u7981\u6b62\u989d\u5916\u5b57\u6bb5\u3002"
            f"\u7528\u6237\u8f93\u5165\uff1a{text}"
        )
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        try:
            endpoint = self._normalize_glm_endpoint(self.settings.glm_base_url)
            timeout = httpx.Timeout(connect=10.0, read=45.0, write=20.0, pool=10.0)
            models = self._candidate_models()
            resp_data = None
            with httpx.Client(timeout=timeout) as client:
                for model in models:
                    payload = self._build_payload(model, prompt)
                    resp = self._post_with_retry(client, endpoint, headers, payload)
                    if resp is None:
                        continue
                    resp_data = resp.json()
                    self.log.warning("GLM response json: %s", self._shorten(json.dumps(resp_data, ensure_ascii=True)))
                    finish_reason = ""
                    try:
                        finish_reason = str(resp_data.get("choices", [{}])[0].get("finish_reason", ""))
                    except Exception:
                        finish_reason = ""
                    content = self._extract_content_text(resp_data)
                    if not content:
                        self.log.warning("GLM empty final content. model=%s finish_reason=%s", model, finish_reason)
                        continue
                    self.log.warning("GLM raw content: %s", self._shorten(content))
                    data = self._extract_json(content)
                    self.log.warning("GLM parsed json: %s", self._shorten(json.dumps(data, ensure_ascii=True)))
                    if data:
                        break
                else:
                    return ParseResult(ok=False, error="GLM returned no usable JSON")

            data = self._extract_json(self._extract_content_text(resp_data or {}))
            raw_category = str(data.get("category", "")).strip()
            category = self._normalize_category(raw_category)
            if category not in CATEGORIES:
                self.log.warning(
                    "GLM invalid category. raw=%s normalized=%s allowed=%s",
                    raw_category,
                    category,
                    ",".join(CATEGORIES),
                )
                return ParseResult(ok=False, error="invalid category from GLM")
            amount = self._parse_amount(data.get("amount"))
            if amount is None or amount <= 0:
                self.log.warning("GLM invalid amount: %s", data.get("amount"))
                return ParseResult(ok=False, error="invalid amount from GLM")
            amount = self._calibrate_amount_by_input(text, amount)
            return ParseResult(
                ok=True,
                amount=amount,
                category=category,
                confidence=float(data.get("confidence", 0.0)),
                is_income=bool(data.get("is_income", False)),
                provider="glm",
            )
        except Exception as exc:
            self.log.exception("GLM parse failed")
            return ParseResult(ok=False, error=str(exc))

    def _build_payload(self, model: str, prompt: str) -> dict:
        return {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.0,
            "max_tokens": 256,
            "response_format": {"type": "json_object"},
        }

    def _post_with_retry(self, client: httpx.Client, endpoint: str, headers: dict, payload: dict) -> Optional[httpx.Response]:
        for attempt in range(3):
            try:
                resp = client.post(endpoint, headers=headers, json=payload)
                if resp.status_code == 404 and not endpoint.endswith("/chat/completions"):
                    endpoint = endpoint.rstrip("/") + "/chat/completions"
                    resp = client.post(endpoint, headers=headers, json=payload)
                resp.raise_for_status()
                return resp
            except (httpx.ReadTimeout, httpx.ConnectTimeout, httpx.NetworkError) as exc:
                if attempt == 2:
                    self.log.warning("GLM request failed after retries: %s", type(exc).__name__)
                    return None
                wait = 0.8 * (attempt + 1)
                self.log.warning("GLM request timeout/network error, retrying in %.1fs: %s", wait, type(exc).__name__)
                time.sleep(wait)
        return None

    def _candidate_models(self) -> list[str]:
        models: list[str] = []
        for m in [self.settings.glm_parse_model, self.settings.glm_model, "glm-4-flash"]:
            m = (m or "").strip()
            if m and m not in models:
                models.append(m)
        return models

    @staticmethod
    def _extract_json(text: str) -> dict:
        match = re.search(r"\{[\s\S]*\}", text)
        if not match:
            return {}
        return json.loads(match.group(0))

    @staticmethod
    def _parse_amount(v) -> Optional[Decimal]:
        if v is None:
            return None
        try:
            amt = Decimal(str(v))
            return amt.quantize(Decimal("0.01"))
        except (InvalidOperation, ValueError):
            return None

    @staticmethod
    def _normalize_glm_endpoint(url: str) -> str:
        u = (url or "").strip().rstrip("/")
        if not u:
            return "https://open.bigmodel.cn/api/paas/v4/chat/completions"
        if u.endswith("/chat/completions"):
            return u
        # OpenAI-compatible endpoints (including coding package) require /chat/completions
        return u + "/chat/completions"

    @staticmethod
    def _extract_content_text(resp_data: dict) -> str:
        # OpenAI-compatible: choices[0].message.content
        choices = resp_data.get("choices")
        if isinstance(choices, list) and choices:
            message = (choices[0] or {}).get("message") or {}
            content = message.get("content")
            if isinstance(content, str) and content.strip():
                return content
            if isinstance(content, list):
                parts = []
                for item in content:
                    if isinstance(item, dict):
                        txt = item.get("text") or item.get("content")
                        if isinstance(txt, str):
                            parts.append(txt)
                joined = "\n".join(p for p in parts if p).strip()
                if joined:
                    return joined
            tool_calls = message.get("tool_calls")
            if isinstance(tool_calls, list) and tool_calls:
                fn = (tool_calls[0] or {}).get("function") or {}
                args = fn.get("arguments")
                if isinstance(args, str) and args.strip():
                    return args

        # Responses-like formats
        output = resp_data.get("output")
        if isinstance(output, list) and output:
            for block in output:
                content = (block or {}).get("content")
                if isinstance(content, list):
                    texts = []
                    for c in content:
                        if isinstance(c, dict):
                            txt = c.get("text") or c.get("output_text")
                            if isinstance(txt, str):
                                texts.append(txt)
                    joined = "\n".join(t for t in texts if t).strip()
                    if joined:
                        return joined
        output_text = resp_data.get("output_text")
        if isinstance(output_text, str) and output_text.strip():
            return output_text
        return ""

    @staticmethod
    def _normalize_category(raw: str) -> str:
        key = raw.strip()
        if not key:
            return ""
        lower = key.lower()
        if key in CATEGORY_ALIASES:
            return CATEGORY_ALIASES[key]
        if lower in CATEGORY_ALIASES:
            return CATEGORY_ALIASES[lower]
        # Fuzzy fallback by substring.
        for k, v in CATEGORY_ALIASES.items():
            if isinstance(k, str) and k and (k in lower or lower in k):
                return v
        return ""

    @staticmethod
    def _shorten(s: str, max_len: int = 800) -> str:
        if s is None:
            return ""
        s = str(s)
        return s if len(s) <= max_len else s[:max_len] + "...(truncated)"

    @staticmethod
    def _calibrate_amount_by_input(text: str, glm_amount: Decimal) -> Decimal:
        matches = re.findall(r"(\d+(?:\.\d+)?)\s*([万千百wWkKmM]?)", text)
        if len(matches) != 1:
            return glm_amount
        num_s, unit = matches[0]
        try:
            num = Decimal(num_s)
        except InvalidOperation:
            return glm_amount
        # single explicit amount without multiplier => force yuan
        if not unit:
            return num.quantize(Decimal("0.01"))
        # with multiplier, follow text amount deterministically
        mul_map = {
            "百": Decimal("100"),
            "千": Decimal("1000"),
            "万": Decimal("10000"),
            "w": Decimal("10000"),
            "W": Decimal("10000"),
            "k": Decimal("1000"),
            "K": Decimal("1000"),
            "m": Decimal("1000000"),
            "M": Decimal("1000000"),
        }
        mul = mul_map.get(unit)
        if not mul:
            return glm_amount
        return (num * mul).quantize(Decimal("0.01"))
