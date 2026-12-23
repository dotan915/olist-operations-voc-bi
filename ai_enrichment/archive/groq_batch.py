"""Groq Cloud structured completions for the VoC batch classifier."""

import json
import os
from pathlib import Path
from typing import get_args

from dotenv import dotenv_values
from openai import OpenAI

from review_classifier import PrimaryLabel

GROQ_MODEL = "openai/gpt-oss-120b"
GROQ_QWEN_MODEL = "qwen/qwen3.8-27b"
GROQ_GPT_20B = "openai/gpt-oss-20b"
GROQ_MODELS = (GROQ_MODEL, GROQ_QWEN_MODEL, GROQ_GPT_20B)
GROQ_BASE_URL = "https://api.groq.com/openai/v1"

labels = list(get_args(PrimaryLabel))
fields = {
    "order_id": {"type": "string"},
    "primary_root_cause": {"type": "string", "enum": labels},
    "secondary_root_cause": {"type": "string", "enum": [*labels, "none"]},
    "sentiment": {"type": "string", "enum": ["negative", "neutral", "mixed"]},
    "severity_score": {"type": "integer", "enum": [1, 2, 3, 4, 5]},
    "short_english_summary": {"type": "string"},
}
RESPONSE_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "olist_voc_batch",
        "strict": True,
        "schema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["predictions"],
            "properties": {
                "predictions": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": list(fields),
                        "properties": fields,
                    },
                },
            },
        },
    },
}


def open_groq_client(env_file: Path) -> OpenAI:
    configured = dotenv_values(env_file, encoding="utf-8-sig").get("GROQ_API_KEY")
    api_key = (os.getenv("GROQ_API_KEY") or configured or "").strip()
    if not api_key:
        raise SystemExit(f"GROQ_API_KEY is missing from the environment and {env_file}.")
    return OpenAI(api_key=api_key, base_url=GROQ_BASE_URL, timeout=60, max_retries=2)


def complete_batch(client: OpenAI, prompt: str, payload: dict, model: str = GROQ_MODEL, *, strict: bool = True):
    raw = client.chat.completions.with_raw_response.create(
        model=model,
        reasoning_effort="none" if model == GROQ_QWEN_MODEL else "low",
        temperature=0,
        max_completion_tokens=1800 if model == GROQ_QWEN_MODEL else 2500,
        response_format=RESPONSE_FORMAT if strict else {"type": "json_object"},
        messages=[
            {"role": "system", "content": prompt},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
        ],
    )
    return raw.parse(), raw.headers
