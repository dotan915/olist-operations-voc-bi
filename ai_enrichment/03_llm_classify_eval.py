"""Evaluate DeepSeek zero-shot classifications on the stratified Olist sample."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
import hashlib
import json
from pathlib import Path
import runpy
import sqlite3
from tempfile import NamedTemporaryFile

from openai import APIConnectionError, APIStatusError, OpenAI
import pandas as pd
from pydantic import ValidationError
from review_classifier import (
    Classification, MAX_TOKENS, MODEL, PROMPT_V1, PROMPT_V2, Usage, complete_json, open_client,
)
from sklearn.metrics import accuracy_score, classification_report, f1_score

FOLDER = Path(__file__).resolve().parent
PROMPTS = {"v1": PROMPT_V1, "v2": PROMPT_V2}


class Evaluation(Usage):
    prediction: Classification | None = None
    error: str | None = None


def evaluate_review(client: OpenAI, comment: str, result: Evaluation, prompt: str) -> Evaluation:
    result.error = None
    for attempt in range(3):
        payload = {"review_comment_message": comment}
        if attempt:
            payload["format_reminder"] = "Return the complete JSON object with exactly the five fields."
        try:
            response = complete_json(client, prompt, payload)
        except APIStatusError as error:
            result.error = f"DeepSeek returned HTTP {error.status_code}."
            return result
        except APIConnectionError:
            result.error = "DeepSeek connection or timeout error after SDK retries."
            return result

        result.response_model = response.model
        try:
            result.add_usage(response)
        except ValueError as error:
            result.error = str(error)
            return result
        try:
            content = response.choices[0].message.content if response.choices else None
            result.prediction = Classification.model_validate_json(content or "")
            return result
        except ValidationError:
            continue

    result.error = "DeepSeek returned invalid JSON or fields after three attempts."
    return result


def request_key(row: dict, prompt: str) -> str:
    values = [MODEL, prompt, MAX_TOKENS, row["order_id"], row["review_comment_message"]]
    return hashlib.sha256(json.dumps(values, ensure_ascii=False).encode("utf-8")).hexdigest()


def populate_checkpoint(rows, evaluations, keys, connection, env_file, workers, prompt):
    pending = [index for index, result in enumerate(evaluations) if result.prediction is None]
    if not pending:
        return

    def classify(index):
        return evaluate_review(client, rows[index]["review_comment_message"], evaluations[index], prompt)

    def save(index, evaluation):
        evaluations[index] = evaluation
        with connection:
            connection.execute(
                "insert or replace into evaluations (request_key, payload) values (?, ?)",
                (keys[index], evaluation.model_dump_json()),
            )

    with open_client(env_file) as client:
        first, *remaining = pending
        result = classify(first)
        save(first, result)
        if result.error:
            raise SystemExit(f"Review {first + 1}: {result.error} Checkpoint saved.")
        completed = len(rows) - len(remaining)
        print(f"Validated {completed}/{len(rows)} reviews.", flush=True)

        with ThreadPoolExecutor(max_workers=workers) as pool:
            tasks = {pool.submit(classify, index): index for index in remaining}
            for task in as_completed(tasks):
                index = tasks[task]
                result = task.result()
                save(index, result)
                if result.error:
                    print(f"Review {index + 1}: {result.error}", flush=True)
                else:
                    completed += 1
                    if completed % 10 == 0 or completed == len(rows):
                        print(f"Validated {completed}/{len(rows)} reviews.", flush=True)

    if any(item.prediction is None for item in evaluations):
        raise SystemExit("Evaluation incomplete. Rerun the command to resume the checkpoint.")


def score(expected, predicted, labels):
    return {
        "accuracy": accuracy_score(expected, predicted),
        "macro_f1": f1_score(expected, predicted, labels=labels, average="macro", zero_division=0),
        "classification_report": classification_report(
            expected, predicted, labels=labels, zero_division=0, output_dict=True
        ),
    }


def publish_csv(frame, path):
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        frame.to_csv(temporary, index=False, encoding="utf-8-sig")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def write_results(rows, evaluations, baseline, destination, version):
    output_rows = []
    for index, (row, result) in enumerate(zip(rows, evaluations, strict=True), 1):
        classification = result.prediction.model_dump()
        output_rows.append({
            "review_index": index,
            "order_id": row["order_id"],
            "review_id": row.get("review_id", ""),
            "review_score": row["review_score"],
            "review_comment_message": row["review_comment_message"],
            "true_root_cause": row["true_root_cause"],
            **classification,
            "is_correct": classification["primary_root_cause"] == row["true_root_cause"],
            "response_model": result.response_model,
            "api_responses": result.api_responses,
            "input_tokens": result.input_tokens,
            "cached_input_tokens": result.cached_input_tokens,
            "output_tokens": result.output_tokens,
        })

    predictions = pd.DataFrame(output_rows)
    errors = predictions.loc[~predictions["is_correct"]]
    labels = baseline["LABELS"]
    regex_predictions = predictions["review_comment_message"].map(baseline["classify"])
    totals = {
        field: int(predictions[field].sum())
        for field in ("api_responses", "input_tokens", "cached_input_tokens", "output_tokens")
    }
    totals["uncached_input_tokens"] = totals["input_tokens"] - totals["cached_input_tokens"]
    totals["total_tokens"] = totals["input_tokens"] + totals["output_tokens"]
    report = {
        "sample_count": len(predictions),
        "misclassified_count": len(errors),
        "requested_model": MODEL,
        "response_models": sorted(set(predictions["response_model"])),
        "prompt_version": version,
        "thinking": "disabled",
        "baseline_regex": score(predictions["true_root_cause"], regex_predictions, labels),
        f"llm_{version}": score(predictions["true_root_cause"], predictions["primary_root_cause"], labels),
        "usage": totals,
    }
    publish_csv(predictions, destination / f"eval_{version}_predictions.csv")
    publish_csv(errors, destination / f"errors_{version}.csv")
    (destination / f"eval_{version}_metrics.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    for name in ("baseline_regex", f"llm_{version}"):
        print(f"{name}: Accuracy {report[name]['accuracy']:.4%}, Macro-F1 {report[name]['macro_f1']:.4%}")
    print(f"Errors: {len(errors)} of {len(predictions)}")
    print("Usage:", json.dumps(totals))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prompt-version", required=True, choices=PROMPTS)
    parser.add_argument("--input", type=Path, default=FOLDER / "ground_truth_150_labeled.csv")
    parser.add_argument("--output-dir", type=Path, default=FOLDER / "outputs")
    parser.add_argument("--env-file", type=Path, default=FOLDER.parent / ".env")
    parser.add_argument("--workers", type=int, choices=range(1, 17), default=8)
    arguments = parser.parse_args()

    baseline = runpy.run_path(str(FOLDER / "02_baseline_regex.py"))
    sample = baseline["read_ground_truth"](arguments.input)
    if not sample["review_comment_message"].map(lambda text: isinstance(text, str) and bool(text.strip())).all():
        raise SystemExit("Every sampled order must have a nonempty review comment.")
    rows = sample.to_dict("records")
    version = arguments.prompt_version
    prompt = PROMPTS[version]
    keys = [request_key(row, prompt) for row in rows]
    arguments.output_dir.mkdir(parents=True, exist_ok=True)
    checkpoint = arguments.output_dir / f"eval_{version}_checkpoint.sqlite3"
    with closing(sqlite3.connect(checkpoint)) as connection:
        connection.execute(
            "create table if not exists evaluations (request_key text primary key, payload text not null)"
        )
        evaluations = []
        for key in keys:
            cached = connection.execute(
                "select payload from evaluations where request_key = ?", (key,)
            ).fetchone()
            evaluations.append(Evaluation.model_validate_json(cached[0]) if cached else Evaluation())
        populate_checkpoint(rows, evaluations, keys, connection, arguments.env_file, arguments.workers, prompt)
        write_results(rows, evaluations, baseline, arguments.output_dir, version)


if __name__ == "__main__":
    main()
