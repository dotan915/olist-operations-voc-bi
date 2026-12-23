"""Rerun selected Olist labels using the configured Gemini credentials."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
from queue import Empty, Queue
import shutil

from dotenv import load_dotenv
from gemini_enrich import ROOT, FOLDER, batch_enrich, classify_batch_gemini, configured_keys

TARGET_MODELS = {"openai/gpt-oss-120b", "openai/gpt-oss-20b", "subagent_manual_v2"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--model", default="gemini-3.5-flash-lite")
    parser.add_argument("--fallback-model", action="append", default=[])
    parser.add_argument("--thinking-level", choices=("minimal", "low", "medium", "high"))
    parser.add_argument("--min-interval", type=float, default=0.8)
    parser.add_argument("--workers-per-key", type=int, choices=(1, 2, 3), default=1)
    args = parser.parse_args()
    load_dotenv(ROOT / ".env", encoding="utf-8-sig")
    output = FOLDER / "outputs"
    summary = json.loads((output / "batch_v2_summary.json").read_text(encoding="utf-8"))
    source = Path(summary["checkpoint_dir"])
    with closing(batch_enrich.connect()) as connection, connection.cursor() as cursor:
        reviews = batch_enrich.eligible_reviews(cursor)
    if source.name != batch_enrich.batch_signature(reviews):
        raise SystemExit("Current source snapshot differs from the published checkpoint.")
    batches = [
        reviews[i:i + batch_enrich.BATCH_SIZE]
        for i in range(0, len(reviews), batch_enrich.BATCH_SIZE)
    ]
    jobs = Queue()
    retained = []
    review_count = 0
    for index, batch in enumerate(batches, 1):
        name = f"{index:05d}.csv"
        predictions, usage = batch_enrich.read_batch(source / name, batch)
        if usage.response_model in TARGET_MODELS:
            jobs.put((name, batch))
            review_count += len(predictions)
        else:
            retained.append(name)

    print(f"Selected {review_count:,} reviews across {jobs.qsize():,} shards for {args.model}.", flush=True)
    if args.dry_run:
        return
    keys = configured_keys()
    if not keys:
        raise SystemExit("Configure GEMINI_API_KEY and optional numbered Gemini keys in .env.")

    destination = output / "model_rerun" / args.model / source.name
    destination.mkdir(parents=True, exist_ok=True)
    for name in retained:
        if not (destination / name).exists():
            shutil.copyfile(source / name, destination / name)

    available_models = list(dict.fromkeys([args.model, *args.fallback_model]))

    def worker(number, key):
        models = iter(available_models)
        model = next(models)
        while True:
            try:
                name, batch = jobs.get_nowait()
            except Empty:
                return
            path = destination / name
            if path.exists():
                batch_enrich.read_batch(path, batch)
                continue
            while model is not None:
                thinking_level = args.thinking_level if model != "gemini-3.5-flash-lite" else None
                try:
                    predictions, usage = classify_batch_gemini(
                        key, batch, model, thinking_level=thinking_level, min_interval=args.min_interval
                    )
                    break
                except RuntimeError as error:
                    reason = str(error).split(":", 1)[0]
                    model = next(models, None)
                    print(f"Worker {number} on shard {name}: {reason}. Next model: {model}.", flush=True)
            if model is None:
                jobs.put((name, batch))
                return
            batch_enrich.save_batch(path, predictions, usage)
            print(f"Worker {number} saved shard {name} with {model}.", flush=True)

    worker_keys = keys * args.workers_per_key
    print(f"Checking {jobs.qsize()} shards with {len(worker_keys)} workers and {len(keys)} keys.", flush=True)
    with ThreadPoolExecutor(max_workers=len(worker_keys)) as pool:
        futures = [pool.submit(worker, index, key) for index, key in enumerate(worker_keys, 1)]
        for future in futures:
            future.result()
    if not jobs.empty():
        raise SystemExit(f"{jobs.qsize()} shards still need processing. Completed shards are saved in {destination}.")
    models = Counter()
    for index, batch in enumerate(batches, 1):
        predictions, usage = batch_enrich.read_batch(destination / f"{index:05d}.csv", batch)
        models[usage.response_model] += len(predictions)
    print(f"Validated complete replacement checkpoint: {destination}")
    print(json.dumps(models), flush=True)


if __name__ == "__main__":
    main()
