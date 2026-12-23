"""Evaluate and resume Olist Prompt v2 batch enrichment using a single GEMINI_API_KEY."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
import csv
import importlib.util
import json
import os
from pathlib import Path
import random
import sys
from threading import Lock
from time import monotonic, sleep
from typing import get_args

from dotenv import load_dotenv
from pydantic import ValidationError
import requests
from sklearn.metrics import accuracy_score, classification_report, f1_score

FOLDER = Path(__file__).resolve().parent
ROOT = FOLDER.parent
sys.path.insert(0, str(FOLDER))

from review_classifier import PrimaryLabel, Usage

_spec = importlib.util.spec_from_file_location("batch_enrich", FOLDER / "04_batch_enrich_reviews.py")
batch_enrich = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(batch_enrich)

API_ROOT = "https://generativelanguage.googleapis.com/v1beta/models"
LABELS = list(get_args(PrimaryLabel))
RESPONSE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "predictions": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "order_id": {"type": "STRING"},
                    "primary_root_cause": {"type": "STRING", "enum": LABELS},
                    "secondary_root_cause": {"type": "STRING", "enum": [*LABELS, "none"]},
                    "sentiment": {"type": "STRING", "enum": ["negative", "neutral", "mixed"]},
                    "severity_score": {"type": "INTEGER"},
                    "short_english_summary": {"type": "STRING"},
                },
                "required": list(batch_enrich.FIELDS),
            },
        }
    },
    "required": ["predictions"],
}

_pace_lock = Lock()
_last_call = 0.0


def _pace(min_interval: float) -> None:
    global _last_call
    if min_interval <= 0:
        return
    with _pace_lock:
        now = monotonic()
        wait = (_last_call + min_interval) - now
        if wait > 0:
            sleep(wait)
        _last_call = monotonic()


def configured_keys() -> list[str]:
    prefix = "GEMINI_API_KEY_"
    numbered_names = [name for name in os.environ if name.startswith(prefix) and name.removeprefix(prefix).isdigit()]
    names = ["GEMINI_API_KEY", *sorted(numbered_names, key=lambda name: int(name.removeprefix(prefix)))]
    return list(dict.fromkeys(key for name in names if (key := os.getenv(name, "").strip())))


class DailyQuotaExhausted(RuntimeError):
    pass


def call_gemini(
    api_key: str,
    model: str,
    payload: dict,
    *,
    thinking_level: str | None = None,
    min_interval: float = 0.0,
    timeout: int = 120,
) -> dict:
    url = f"{API_ROOT}/{model}:generateContent"
    gen_cfg: dict = {
        "temperature": 0,
        "maxOutputTokens": 4096,
        "responseMimeType": "application/json",
        "responseSchema": RESPONSE_SCHEMA,
    }
    if thinking_level:
        gen_cfg["thinkingConfig"] = {"thinkingLevel": thinking_level}

    body = {
        "systemInstruction": {"parts": [{"text": batch_enrich.BATCH_PROMPT}]},
        "contents": [{"role": "user", "parts": [{"text": json.dumps(payload, ensure_ascii=False)}]}],
        "generationConfig": gen_cfg,
    }

    delays = iter((4, 10, 20, 40, 65))
    while True:
        _pace(min_interval)
        try:
            resp = requests.post(url, headers={"x-goog-api-key": api_key}, json=body, timeout=timeout)
        except requests.RequestException as err:
            delay = next(delays, None)
            if delay is None:
                raise RuntimeError(f"Gemini connection failed after retries: {err}") from None
            sleep(delay + random.uniform(0, 2))
            continue

        if resp.status_code == 200:
            return resp.json()

        snippet = resp.text[:350]
        if resp.status_code == 429:
            try:
                details = resp.json().get("error", {}).get("details", [])
            except ValueError:
                details = []
            quota_ids = [
                str(violation.get("quotaId", "")).lower()
                for detail in details for violation in detail.get("violations", [])
            ]
            lower = snippet.lower()
            if any("perday" in quota for quota in quota_ids) or "perday" in lower or "per day" in lower or "rpd" in lower:
                raise DailyQuotaExhausted(f"Daily quota reached for {model}: {snippet}")
            delay = next(delays, None)
            if delay is None:
                raise RuntimeError(f"Gemini HTTP 429 persisted for {model}: {snippet}")
            print(f"  [429] {model} rate limited; retrying in {delay}s...", flush=True)
            sleep(delay + random.uniform(0, 3))
            continue

        if resp.status_code in (500, 502, 503, 504):
            delay = next(delays, None)
            if delay is None:
                raise RuntimeError(f"Gemini HTTP {resp.status_code} persisted for {model}: {snippet}")
            sleep(delay + random.uniform(0, 2))
            continue

        raise RuntimeError(f"Gemini HTTP {resp.status_code} for {model}: {snippet}")


def classify_batch_gemini(
    api_key: str,
    reviews: list[dict],
    model: str,
    *,
    thinking_level: str | None = None,
    min_interval: float = 0.0,
) -> tuple[list, Usage]:
    usage = Usage(response_model=f"gemini/{model}")
    pending = {row["order_id"]: row for row in reviews}
    predictions = {}

    for attempt in range(4):
        payload = {"reviews": list(pending.values())}
        if attempt:
            payload["format_reminder"] = (
                "Include every input order_id exactly once. "
                "Keep short_english_summary between 3 and 12 English words. "
                "severity_score must be an integer 1..5."
            )
        data = call_gemini(
            api_key, model, payload, thinking_level=thinking_level, min_interval=min_interval
        )
        usage.api_responses += 1
        meta = data.get("usageMetadata") or {}
        usage.input_tokens += int(meta.get("promptTokenCount") or 0)
        usage.cached_input_tokens += int(meta.get("cachedContentTokenCount") or 0)
        usage.output_tokens += int(meta.get("candidatesTokenCount") or 0)

        candidates = data.get("candidates") or []
        parts = (candidates[0].get("content") or {}).get("parts") or [] if candidates else []
        content = "".join(p.get("text", "") for p in parts if not p.get("thought"))

        accepted = batch_enrich.collect_valid(content, set(pending))
        predictions.update(accepted)
        for oid in accepted:
            del pending[oid]
        if not pending:
            return [predictions[r["order_id"]] for r in reviews], usage

        if attempt == 1 and len(pending) > 1:
            rem = list(pending.values())
            mid = len(rem) // 2
            for group in (rem[:mid], rem[mid:]):
                sub_preds, sub_usage = classify_batch_gemini(
                    api_key, group, model, thinking_level=thinking_level, min_interval=min_interval
                )
                for p in sub_preds:
                    predictions[p.order_id] = p
                for field in batch_enrich.USAGE_FIELDS:
                    setattr(usage, field, getattr(usage, field) + getattr(sub_usage, field))
            return [predictions[r["order_id"]] for r in reviews], usage

    raise RuntimeError(f"{len(pending)} reviews failed Pydantic validation for {model}: {list(pending)}")


def evaluate(args, keys: list[str]) -> None:
    source = FOLDER / "ground_truth_150_labeled.csv"
    with source.open(encoding="utf-8-sig", newline="") as stream:
        original = list(csv.DictReader(stream))
    reviews = [{"order_id": r["order_id"], "review_comment_message": r["review_comment_message"]} for r in original]
    batches = [reviews[i : i + batch_enrich.BATCH_SIZE] for i in range(0, len(reviews), batch_enrich.BATCH_SIZE)]

    slug = args.model.replace("-", "_").replace(".", "_")
    t0 = monotonic()
    preds_by_id = {}
    totals = Counter()
    def predict(item):
        index, batch = item
        return classify_batch_gemini(
            keys[index % len(keys)], batch, args.model,
            thinking_level=args.thinking_level, min_interval=args.min_interval,
        )

    with ThreadPoolExecutor(max_workers=min(len(keys), len(batches))) as pool:
        futures = [pool.submit(predict, item) for item in enumerate(batches)]
        for idx, future in enumerate(as_completed(futures), 1):
            preds, usage = future.result()
            for p in preds:
                preds_by_id[p.order_id] = p
            for f in batch_enrich.USAGE_FIELDS:
                totals[f] += getattr(usage, f)
            print(f"  Eval batch {idx}/{len(batches)} done ({len(preds_by_id)}/{len(reviews)})", flush=True)

    elapsed = monotonic() - t0
    y_true = [r["true_root_cause"].strip() for r in original]
    y_pred = [preds_by_id[r["order_id"]].primary_root_cause for r in original]
    acc = accuracy_score(y_true, y_pred)
    macro_f1 = f1_score(y_true, y_pred, labels=LABELS, average="macro", zero_division=0)
    cls_rep = classification_report(y_true, y_pred, labels=LABELS, zero_division=0, output_dict=True)

    rows = []
    errors = []
    for idx, r in enumerate(original, 1):
        p = preds_by_id[r["order_id"]]
        ok = p.primary_root_cause == r["true_root_cause"].strip()
        rec = {
            "review_index": idx,
            **p.model_dump(),
            "response_model": f"gemini/{args.model}",
            "review_score": r["review_score"],
            "review_comment_message": r["review_comment_message"],
            "true_root_cause": r["true_root_cause"].strip(),
            "is_correct": ok,
        }
        rows.append(rec)
        if not ok:
            errors.append(rec)

    out_dir = args.output_dir
    fields = tuple(rows[0].keys())
    batch_enrich.write_csv(out_dir / f"eval_v2_gemini_{slug}_predictions.csv", fields, rows)
    batch_enrich.write_csv(out_dir / f"errors_v2_gemini_{slug}.csv", fields, errors)
    report = {
        "provider": "gemini",
        "models": {f"gemini/{args.model}": 150},
        "thinking_level": args.thinking_level,
        "sample_count": 150,
        "accuracy": acc,
        "macro_f1": macro_f1,
        "error_count": len(errors),
        "elapsed_seconds": round(elapsed, 2),
        "usage": dict(totals),
        "classification_report": cls_rep,
    }
    (out_dir / f"eval_v2_gemini_{slug}_metrics.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print(
        f"\n[EVAL DONE] gemini/{args.model} | Accuracy={acc:.4%} | Macro-F1={macro_f1:.4%} | "
        f"Errors={len(errors)}/150 | Time={elapsed:.1f}s | Usage={dict(totals)}",
        flush=True,
    )
    print(classification_report(y_true, y_pred, labels=LABELS, zero_division=0), flush=True)


def run_production(args, api_key: str) -> None:
    with closing(batch_enrich.connect()) as conn, conn.cursor() as cur:
        reviews = batch_enrich.eligible_reviews(cur)

    signature = batch_enrich.batch_signature(reviews)
    checkpoint_dir = args.checkpoint_dir or (args.output_dir / "batch_v2_checkpoint" / signature)
    checkpoint_dir.mkdir(parents=True, exist_ok=True)

    canonical = [
        reviews[i : i + batch_enrich.BATCH_SIZE]
        for i in range(0, len(reviews), batch_enrich.BATCH_SIZE)
    ]
    todo = []
    done_reviews = 0
    for idx, batch in enumerate(canonical, 1):
        path = checkpoint_dir / f"{idx:05d}.csv"
        if path.exists():
            preds, _ = batch_enrich.read_batch(path, batch)
            done_reviews += len(preds)
        else:
            todo.append((idx, path, batch))

    print(
        f"Eligible: {len(reviews):,} | Already completed: {done_reviews:,} | "
        f"Remaining: {len(reviews) - done_reviews:,} ({len(todo)} shards)",
        flush=True,
    )
    if args.max_batches:
        todo = todo[: args.max_batches]

    t0 = monotonic()
    completed_this_run = 0
    for run_idx, (idx, path, batch) in enumerate(todo, 1):
        try:
            preds, usage = classify_batch_gemini(
                api_key, batch, args.model, thinking_level=args.thinking_level, min_interval=args.min_interval
            )
        except DailyQuotaExhausted as err:
            print(f"\n[STOP - DAILY QUOTA] {err}", flush=True)
            print(f"Completed this run: {completed_this_run:,} reviews ({run_idx - 1}/{len(todo)} shards). Checkpoint saved safely.", flush=True)
            raise SystemExit(2)

        batch_enrich.save_batch(path, preds, usage)
        done_reviews += len(preds)
        completed_this_run += len(preds)
        if run_idx == 1 or run_idx % 10 == 0 or run_idx == len(todo):
            elapsed = monotonic() - t0
            rate = run_idx / max(elapsed, 0.001)
            eta_min = (len(todo) - run_idx) / max(rate, 0.001) / 60
            print(
                f"  [{run_idx}/{len(todo)}] shard {idx:05d}.csv saved | "
                f"Total {done_reviews:,}/{len(reviews):,} | Elapsed {elapsed/60:.1f}m | ETA {eta_min:.1f}m",
                flush=True,
            )

    print(f"\n[RUN COMPLETE] Completed {completed_this_run:,} reviews in {(monotonic()-t0)/60:.1f}m. Total in checkpoint: {done_reviews:,}/{len(reviews):,}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="gemini-4-hydrogen")
    parser.add_argument("--thinking-level", default=None)
    parser.add_argument("--min-interval", type=float, default=0.5, help="Minimum seconds between API calls.")
    parser.add_argument("--evaluate", action="store_true")
    parser.add_argument("--max-batches", type=int, default=0)
    parser.add_argument("--output-dir", type=Path, default=FOLDER / "outputs")
    parser.add_argument("--checkpoint-dir", type=Path, default=None)
    args = parser.parse_args()

    load_dotenv(ROOT / ".env", encoding="utf-8-sig")
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise SystemExit("GEMINI_API_KEY is missing from .env")

    if args.evaluate:
        evaluate(args, configured_keys())
    else:
        run_production(args, api_key)


if __name__ == "__main__":
    main()
