"""Enrich eligible staged Olist reviews with the evaluated DeepSeek Prompt v2."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
import csv
import hashlib
import json
import os
import random
import re
from threading import Lock
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import monotonic, sleep
from typing import get_args

from dotenv import load_dotenv
from openai import APIConnectionError, APIStatusError
import psycopg2
from sklearn.metrics import accuracy_score, classification_report, f1_score
from psycopg2.extras import execute_values
from pydantic import Field, ValidationError

from review_classifier import Classification, MODEL, PROMPT_V2, PrimaryLabel, Usage, complete_json, open_client
from archive.groq_batch import GROQ_MODEL, GROQ_MODELS, complete_batch, open_groq_client

FOLDER = Path(__file__).resolve().parent
ROOT = FOLDER.parent
BATCH_SIZE = 15
MAX_TOKENS = 4096
BATCH_PROMPT = PROMPT_V2 + """

Batch response format: apply the taxonomy and decision rules to each review independently.
Return one JSON object with the key "predictions". Its value is an array with one
object per input review. Include the exact input order_id and the same five classification
fields on each object. Each order_id must occur exactly once.
JSON structure: {"predictions":[{"order_id":"<input order_id>", "primary_root_cause":"<label>",
"secondary_root_cause":"<label or none>", "sentiment":"<sentiment>",
"severity_score":1, "short_english_summary":"<English summary>"}]}
"""
FIELDS = (
    "order_id", "primary_root_cause", "secondary_root_cause", "sentiment", "severity_score",
    "short_english_summary",
)
PUBLISH_FIELDS = (*FIELDS, "response_model")
USAGE_FIELDS = ("api_responses", "input_tokens", "cached_input_tokens", "output_tokens")


class BatchOutputRejected(RuntimeError):
    pass


class ModelQuota(RuntimeError):
    def __init__(self, model: str, seconds: int):
        self.model = model
        self.seconds = seconds
        super().__init__(f'{model} quota is available again in about {seconds:,} seconds.')


class BatchPrediction(Classification):
    order_id: str = Field(min_length=1)


_groq_header_lock = Lock()
_groq_limits = {}


def connect():
    return psycopg2.connect(
        host=os.environ["PG_HOST"],
        port=os.environ["PG_PORT"],
        dbname=os.environ["PG_DB"],
        user=os.environ["PG_USER"],
        password=os.environ["PG_PASSWORD"],
        connect_timeout=10,
    )


def eligible_reviews(cursor):
    cursor.execute("""
        select order_id, review_comment_message
        from staging.stg_order_reviews
        where review_score in (1, 2, 3) and review_comment_message is not null
        order by order_id
    """)
    return [dict(order_id=order_id, review_comment_message=comment)
            for order_id, comment in cursor.fetchall()]


def batch_signature(rows):
    identity = [MODEL, BATCH_PROMPT, BATCH_SIZE, MAX_TOKENS, rows]
    return hashlib.sha256(json.dumps(identity, ensure_ascii=False).encode("utf-8")).hexdigest()[:20]


def collect_valid(content, expected):
    """Return valid, unambiguous records for IDs requested in this response."""
    try:
        document = json.loads(content or "")
    except json.JSONDecodeError:
        return {}
    if not isinstance(document, dict) or not isinstance(document.get("predictions"), list):
        return {}

    validated = {}
    duplicates = set()
    seen = set()
    for raw in document["predictions"]:
        identifier = raw.get("order_id") if isinstance(raw, dict) else None
        if not isinstance(identifier, str) or identifier not in expected:
            continue
        if identifier in seen:
            duplicates.add(identifier)
            continue
        seen.add(identifier)
        try:
            prediction = BatchPrediction.model_validate(raw)
        except ValidationError:
            continue
        validated[identifier] = prediction
    return {key: value for key, value in validated.items() if key not in duplicates}


def request_with_backoff(client, payload, provider, wait_for_quota, groq_model, *, strict=True):
    # SDK retries handle short limits first. Longer waits spread a sustained throttle.
    delays = iter((10, 20, 40))
    while True:
        try:
            if provider == "deepseek":
                return complete_json(client, BATCH_PROMPT, payload, max_tokens=MAX_TOKENS)
            response, headers = complete_batch(client, BATCH_PROMPT, payload, groq_model, strict=strict)
            with _groq_header_lock:
                if not _groq_limits:
                    for field in ("x-ratelimit-limit-tokens", "x-ratelimit-limit-requests",
                                  "x-ratelimit-remaining-tokens", "x-ratelimit-remaining-requests"):
                        if field in headers:
                            _groq_limits[field] = headers[field]
                    print(f"Groq rate limits for {groq_model}: {_groq_limits}", flush=True)
            return response
        except APIStatusError as error:
            body = error.body if isinstance(error.body, dict) else {}
            detail = body.get("error", body)
            message = str(detail.get("message", "")) if isinstance(detail, dict) else ""
            error_code = error.code or (detail.get("code") if isinstance(detail, dict) else None)
            if error.status_code == 400 and (
                error_code in {"json_validate_failed", "json_validation_failed", "context_length_exceeded"}
                or re.search(r"failed to generate (?:valid )?json|validate (?:the )?json|completion.*truncat", message, re.I)
            ):
                raise BatchOutputRejected(f"{provider} rejected the generated batch JSON ({error_code or 400}).") from None
            if error.status_code == 429 and re.search(r"request too large", message, re.I):
                raise BatchOutputRejected(f"{provider} rejected the size of this batch for its token limit.") from None
            if error.status_code != 429:
                raise RuntimeError(f"{provider} returned HTTP {error.status_code} ({error_code or 'no error code'}).") from None
            retry_after = error.response.headers.get("retry-after", "").strip()
            retry_seconds = int(float(retry_after)) if retry_after.replace(".", "", 1).isdigit() else 0
            if provider == "groq":
                scope = re.search(r"(?:tokens|requests) per (?:day|minute|second)|capacity", message, re.I)
                retry_hint = re.search(r"try again in ((?:[0-9]+(?:[.][0-9]+)?(?:ms|[dhms])[ ]*)+)", message, re.I)
                if retry_hint and not retry_seconds:
                    seconds_per_unit = {"d": 86400, "h": 3600, "m": 60, "s": 1, "ms": 0.001}
                    retry_seconds = int(sum(
                        float(value) * seconds_per_unit[unit]
                        for value, unit in re.findall(r"([0-9]+(?:[.][0-9]+)?)(ms|[dhms])", retry_hint[1])
                    ))
                if not retry_seconds and scope and scope[0].lower() == "tokens per minute":
                    reset = error.response.headers.get("x-ratelimit-reset-tokens", "")
                    if re.fullmatch(r"[0-9]+(?:[.][0-9]+)?s", reset):
                        retry_seconds = int(float(reset[:-1])) + 1
                print(
                    f"{groq_model} HTTP 429, code={error_code or 'unavailable'}, "
                    f"scope={scope[0] if scope else 'unavailable'}, retry={retry_seconds} seconds, "
                    f"token reset={error.response.headers.get('x-ratelimit-reset-tokens', 'unavailable')}.",
                    flush=True,
                )
            if provider == "groq" and retry_seconds >= 90 and not wait_for_quota:
                raise ModelQuota(groq_model, retry_seconds) from None
            if retry_seconds > 1800:
                message = f"{provider} quota resets in about {retry_seconds:,} seconds."
                if not wait_for_quota:
                    raise RuntimeError(message) from None
                print(f"{message} Waiting before resuming the same batch.", flush=True)
                end = monotonic() + retry_seconds + 5
                while (remaining := end - monotonic()) > 0:
                    sleep(min(remaining, 60))
                delays = iter((10, 20, 40))
                continue
            delay = next(delays, None)
            if delay is None:
                raise RuntimeError(f"{provider} continued to rate-limit this batch after retries.") from None
            if retry_seconds >= 60:
                print(f"{provider} rate limit. Next retry in about {retry_seconds:,} seconds.", flush=True)
            sleep(max(delay, retry_seconds) + random.uniform(0, 5))
        except APIConnectionError:
            raise RuntimeError(f"{provider} could not be reached after SDK retries.") from None


def classify_batch(client, reviews, provider, wait_for_quota, groq_model):
    """Retry missing or invalid records and retain each validated classification."""
    usage = Usage()
    pending = {row["order_id"]: row for row in reviews}
    predictions = {}
    for attempt in range(4):
        payload = {"reviews": list(pending.values())}
        if attempt:
            payload["format_reminder"] = "Include every input order_id once and use strict JSON."
        try:
            response = request_with_backoff(client, payload, provider, wait_for_quota, groq_model)
        except BatchOutputRejected as error:
            remaining = list(pending.values())
            if len(remaining) == 1:
                if provider != "groq":
                    raise RuntimeError(f"{error} Single review {remaining[0]['order_id']} still needs validation.") from None
                original = remaining[0]
                alias = "1"
                single_payload = {
                    "reviews": [dict(original, order_id=alias)],
                    "format_reminder": "Return one prediction for order ID 1 with an English summary of at most 10 words.",
                }
                retry = request_with_backoff(
                    client, single_payload, provider, wait_for_quota, groq_model, strict=False
                )
                usage.response_model = retry.model
                usage.add_usage(retry, cached_field_optional=True)
                body = retry.choices[0].message.content if retry.choices else None
                accepted = collect_valid(body, {alias})
                if alias not in accepted:
                    raise RuntimeError(f"Single review {original['order_id']} returned an invalid prediction.") from None
                result = BatchPrediction.model_validate(dict(accepted[alias].model_dump(), order_id=original["order_id"]))
                predictions[original["order_id"]] = result
                print("Recovered a strict-output rejection using JSON mode and local schema validation.", flush=True)
                return [predictions[review["order_id"]] for review in reviews], usage
            print(f"{error} Retrying {len(remaining)} pending reviews in smaller groups.", flush=True)
            midpoint = len(remaining) // 2
            for group in (remaining[:midpoint], remaining[midpoint:]):
                recovered, extra_usage = classify_batch(client, group, provider, wait_for_quota, groq_model)
                predictions.update((record.order_id, record) for record in recovered)
                usage.response_model = extra_usage.response_model
                for field in USAGE_FIELDS:
                    setattr(usage, field, getattr(usage, field) + getattr(extra_usage, field))
            return [predictions[row["order_id"]] for row in reviews], usage
        usage.response_model = response.model
        usage.add_usage(response, cached_field_optional=provider == "groq")
        content = response.choices[0].message.content if response.choices else None
        accepted = collect_valid(content, set(pending))
        predictions.update(accepted)
        for order_id in accepted:
            del pending[order_id]
        if not pending:
            return [predictions[row["order_id"]] for row in reviews], usage
    raise RuntimeError(f"{len(pending)} predictions failed validation after four attempts.")


def write_csv(path, fields, rows):
    with NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8-sig", newline="") as stream:
        temporary = Path(stream.name)
        try:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
        except BaseException:
            stream.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def save_batch(path, predictions, usage):
    rows = [record.model_dump() for record in predictions]
    fields = (*FIELDS, "response_model", *USAGE_FIELDS)
    recorded = usage.model_dump()
    rows[0].update({name: recorded[name] for name in fields if name not in FIELDS})
    write_csv(path, fields, rows)


def read_batch(path, reviews):
    """Validate a checkpoint shard against the exact eligible review IDs."""
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    expected = [record["order_id"] for record in reviews]
    if [row["order_id"] for row in rows] != expected:
        raise ValueError(f"Checkpoint shard has mismatched review IDs: {path.name}")
    predictions = []
    for row in rows:
        fields = {name: row[name] for name in FIELDS}
        fields["severity_score"] = int(fields["severity_score"])
        predictions.append(BatchPrediction.model_validate(fields))
    response_model = (rows[0].get("response_model") or "").strip()
    if not response_model:
        raise ValueError(f"Checkpoint shard is missing response_model: {path.name}")
    usage = Usage(
        response_model=response_model,
        **{name: int(rows[0][name]) for name in USAGE_FIELDS},
    )
    return predictions, usage


def classify_with_available_model(client, batch, models, cooldowns, wait_for_quota):
    while True:
        now = monotonic()
        available = next((model for model in models if cooldowns.get(model, 0) <= now), None)
        if available is None:
            seconds = max(1, int(min(cooldowns[model] for model in models) - now) + 1)
            if not wait_for_quota:
                raise RuntimeError(f"All approved Groq models are rate limited. Earliest reset in {seconds:,} seconds.")
            print(f"All eligible Groq models are throttled. Waiting {seconds:,} seconds for the next quota window.", flush=True)
            deadline = now + seconds
            while (remaining := deadline - monotonic()) > 0:
                sleep(min(remaining, 60))
            continue
        try:
            return classify_batch(client, batch, "groq", False, available)
        except ModelQuota as error:
            cooldowns[available] = monotonic() + error.seconds + 5
            print(f"{error} Checking the next evaluated model.", flush=True)


def process_batches(
    reviews, checkpoint, env_file, workers, provider, wait_for_quota, groq_model, fallbacks=(), *, publish_only=False
):
    batches = [reviews[start:start + BATCH_SIZE] for start in range(0, len(reviews), BATCH_SIZE)]
    stored = {}
    remaining = {}
    for index, batch in enumerate(batches, 1):
        path = checkpoint / f"{index:05d}.csv"
        if path.exists():
            stored[index] = read_batch(path, batch)
        else:
            remaining[index] = (path, batch)
    processed = sum(len(predictions) for predictions, _ in stored.values())
    print(f"Eligible reviews: {len(reviews):,}. Checkpoint: {processed:,} completed.", flush=True)

    if remaining and publish_only:
        missing_shards = [f"{idx:05d}.csv" for idx in sorted(remaining)]
        preview = ", ".join(missing_shards[:10])
        suffix = f" ... (+{len(missing_shards) - 10} more)" if len(missing_shards) > 10 else ""
        raise SystemExit(
            f"Cannot publish yet: {len(remaining):,} shards ({len(reviews) - processed:,} reviews) "
            f"are still missing from {checkpoint}: {preview}{suffix}"
        )

    if remaining:
        jobs = list(remaining.items())
        # The SDK applies exponential backoff to transient responses such as HTTP 429.
        session = open_groq_client(env_file) if provider == "groq" else open_client(
            env_file, timeout=90, max_retries=4
        )
        with session as client:
            models = tuple(dict.fromkeys((groq_model, *fallbacks)))
            cooldowns = {}
            if fallbacks and (provider != "groq" or workers != 1):
                raise ValueError("Groq fallbacks require one worker so daily quota state and checkpoint writes remain ordered.")

            def evaluate_batch(reviews):
                if fallbacks:
                    return classify_with_available_model(client, reviews, models, cooldowns, wait_for_quota)
                return classify_batch(client, reviews, provider, wait_for_quota, groq_model)

            index, (path, batch) = jobs.pop(0)
            result = evaluate_batch(batch)
            save_batch(path, *result)
            stored[index] = result
            processed += len(batch)
            print(f"Validated {processed:,}/{len(reviews):,} reviews.", flush=True)

            with ThreadPoolExecutor(max_workers=workers) as pool:
                for start in range(0, len(jobs), workers):
                    submitted = {
                        pool.submit(evaluate_batch, batch): (index, path, batch)
                        for index, (path, batch) in jobs[start:start + workers]
                    }
                    failures = []
                    for task in as_completed(submitted):
                        index, path, batch = submitted[task]
                        try:
                            result = task.result()
                        except (RuntimeError, ValueError) as error:
                            failures.append(f"Batch {index}: {error}")
                            continue
                        save_batch(path, *result)
                        stored[index] = result
                        processed += len(batch)
                    print(f"Validated {processed:,}/{len(reviews):,} reviews.", flush=True)
                    if failures:
                        raise RuntimeError("Rerun to resume. " + " ".join(failures))

    return [stored[index] for index in sorted(stored)]


def publish_to_postgres(reviews, output_rows):
    ids = [row["order_id"] for row in reviews]
    if [row["order_id"] for row in output_rows] != ids or len(set(ids)) != len(ids):
        raise ValueError("Prediction order IDs do not match the complete eligible snapshot.")
    missing_models = [row["order_id"] for row in output_rows if not str(row.get("response_model", "")).strip()]
    if missing_models:
        raise ValueError(f"{len(missing_models)} predictions are missing response_model.")
    with closing(connect()) as connection, connection, connection.cursor() as cursor:
        cursor.execute("lock table raw.order_reviews in share mode")
        if eligible_reviews(cursor) != reviews:
            raise RuntimeError("The staged input changed during enrichment. Rerun on the new snapshot.")
        cursor.execute("""
            alter table raw.ai_review_enrichment
                add column if not exists response_model text not null default 'unknown'
        """)
        cursor.execute("""
            create temporary table ai_review_enrichment_load
                (like raw.ai_review_enrichment including constraints including indexes) on commit drop
        """)
        fields = ", ".join(PUBLISH_FIELDS)
        execute_values(
            cursor,
            f"insert into ai_review_enrichment_load ({fields}) values %s",
            [tuple(row[name] for name in PUBLISH_FIELDS) for row in output_rows],
            page_size=1000,
        )
        cursor.execute("select count(*) from ai_review_enrichment_load")
        if cursor.fetchone()[0] != len(reviews):
            raise RuntimeError("The staged PostgreSQL insert has an unexpected row count.")
        cursor.execute("truncate raw.ai_review_enrichment")
        cursor.execute(f"""
            insert into raw.ai_review_enrichment ({fields})
            select {fields} from ai_review_enrichment_load
        """)
        cursor.execute("select count(*) from raw.ai_review_enrichment")
        if cursor.fetchone()[0] != len(reviews):
            raise RuntimeError("The enrichment table has an unexpected row count.")


def evaluate_reference(args):
    source = FOLDER / "ground_truth_150_labeled.csv"
    with source.open(encoding="utf-8-sig", newline="") as stream:
        original = list(csv.DictReader(stream))
    labels = list(get_args(PrimaryLabel))
    if (len(original) != 150 or len({row["order_id"] for row in original}) != 150
            or any(row["true_root_cause"] not in labels for row in original)):
        raise ValueError("Expected the existing labeled sample of 150 distinct reviews.")
    reviews = [{key: row[key] for key in ("order_id", "review_comment_message")} for row in original]
    destination = args.output_dir
    version = f"v2_{args.provider}"
    if args.provider == "groq" and args.groq_model != GROQ_MODEL:
        version += "_" + args.groq_model.split("/")[-1].replace(".", "_").replace("-", "_")
    checkpoint = destination / f"eval_{version}_checkpoint" / batch_signature(reviews)
    checkpoint.mkdir(parents=True, exist_ok=True)
    batches = process_batches(
        reviews, checkpoint, args.env_file, args.workers, args.provider, args.wait_for_quota, args.groq_model
    )
    predictions = []
    model_counts = Counter()
    for rows, usage in batches:
        model_counts[usage.response_model] += len(rows)
        predictions.extend(dict(row.model_dump(), response_model=usage.response_model) for row in rows)
    result = []
    for index, (prediction, reference) in enumerate(zip(predictions, original, strict=True), 1):
        if prediction["order_id"] != reference["order_id"]:
            raise ValueError("Evaluation output order does not match reference IDs.")
        result.append(dict(
            prediction,
            review_index=index,
            review_score=reference["review_score"],
            review_comment_message=reference["review_comment_message"],
            true_root_cause=reference["true_root_cause"],
            is_correct=prediction["primary_root_cause"] == reference["true_root_cause"],
        ))
    fields = ("review_index", *FIELDS, "response_model", "review_score",
              "review_comment_message", "true_root_cause", "is_correct")
    errors = [row for row in result if not row["is_correct"]]
    actual = [row["true_root_cause"] for row in result]
    predicted = [row["primary_root_cause"] for row in result]
    report = {
        "provider": args.provider,
        "models": dict(model_counts),
        "sample_count": len(result),
        "accuracy": accuracy_score(actual, predicted),
        "macro_f1": f1_score(actual, predicted, labels=labels, average="macro", zero_division=0),
        "classification_report": classification_report(
            actual, predicted, labels=labels, zero_division=0, output_dict=True
        ),
        "error_count": len(errors),
        "usage": {key: sum(getattr(usage, key) for _, usage in batches) for key in USAGE_FIELDS},
    }
    write_csv(destination / f"eval_{version}_predictions.csv", fields, result)
    write_csv(destination / f"errors_{version}.csv", fields, errors)
    (destination / f"eval_{version}_metrics.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")
    print(f"Accuracy {report['accuracy']:.4%}; Macro-F1 {report['macro_f1']:.4%}.")
    print(json.dumps({"models": report["models"], "errors": len(errors), "usage": report["usage"]}), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=FOLDER / "outputs")
    parser.add_argument("--checkpoint-dir", type=Path, default=None, help="Explicit checkpoint folder containing 00xxx.csv shards.")
    parser.add_argument("--env-file", type=Path, default=ROOT / ".env")
    parser.add_argument("--provider", choices=("deepseek", "groq"), default="deepseek")
    parser.add_argument("--groq-model", choices=GROQ_MODELS, default=GROQ_MODEL)
    parser.add_argument("--groq-fallback", choices=GROQ_MODELS, action="append", default=[])
    parser.add_argument("--evaluate", action="store_true", help="Score the labeled sample without publishing.")
    parser.add_argument("--publish-only", action="store_true", help="Validate all shards in checkpoint and publish to PostgreSQL without API calls.")
    parser.add_argument("--wait-for-quota", action="store_true", help="Resume automatically when the provider quota resets.")
    parser.add_argument("--workers", type=int, choices=range(1, 65), default=24)
    args = parser.parse_args()

    load_dotenv(ROOT / ".env", encoding="utf-8-sig")
    if args.evaluate:
        evaluate_reference(args)
        return
    with closing(connect()) as connection, connection.cursor() as cursor:
        reviews = eligible_reviews(cursor)
    if not reviews:
        raise SystemExit("No eligible reviews in staging.")
    destination = args.output_dir
    checkpoint = args.checkpoint_dir or (destination / "batch_v2_checkpoint" / batch_signature(reviews))
    checkpoint.mkdir(parents=True, exist_ok=True)
    batches = process_batches(
        reviews, checkpoint, args.env_file, args.workers, args.provider, args.wait_for_quota,
        args.groq_model, args.groq_fallback, publish_only=args.publish_only,
    )
    models = Counter()
    output_rows = []
    for records, usage in batches:
        models[usage.response_model] += len(records)
        output_rows.extend(dict(record.model_dump(), response_model=usage.response_model) for record in records)
    publish_to_postgres(reviews, output_rows)
    write_csv(destination / "batch_v2_predictions.csv", PUBLISH_FIELDS, output_rows)

    totals = {name: sum(getattr(usage, name) for _, usage in batches) for name in USAGE_FIELDS}
    totals["uncached_input_tokens"] = totals["input_tokens"] - totals["cached_input_tokens"]
    totals["total_tokens"] = totals["input_tokens"] + totals["output_tokens"]
    summary = {
        "resumed_provider": "checkpoint_publish_only" if args.publish_only else args.provider,
        "checkpoint_dir": str(checkpoint),
        "reviews_by_response_model": dict(models),
        "prompt_version": "v2",
        "batch_size": BATCH_SIZE,
        "eligible_reviews": len(reviews),
        "loaded_reviews": len(output_rows),
        "batches": len(batches),
        "usage": totals,
    }
    (destination / "batch_v2_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary), flush=True)


if __name__ == "__main__":
    main()
