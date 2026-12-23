"""Validate and import colab_shards.zip into the canonical checkpoint directory."""

import argparse
from collections import Counter
from contextlib import closing
import csv
import importlib.util
from pathlib import Path
import sys
import tempfile
import zipfile

from dotenv import load_dotenv
from pydantic import ValidationError

FOLDER = Path(__file__).resolve().parents[1]
ROOT = FOLDER.parent
sys.path.insert(0, str(FOLDER))

from review_classifier import Usage

_spec = importlib.util.spec_from_file_location("batch_enrich", FOLDER / "04_batch_enrich_reviews.py")
batch_enrich = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(batch_enrich)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "zip_path",
        type=Path,
        help="Path to downloaded colab_shards.zip (or folder containing 00xxx.csv shards).",
    )
    parser.add_argument("--output-dir", type=Path, default=FOLDER / "outputs")
    parser.add_argument("--checkpoint-dir", type=Path, default=None)
    args = parser.parse_args()

    load_dotenv(ROOT / ".env", encoding="utf-8-sig")

    with closing(batch_enrich.connect()) as connection, connection.cursor() as cursor:
        reviews = batch_enrich.eligible_reviews(cursor)

    canonical_list = [
        reviews[start : start + batch_enrich.BATCH_SIZE]
        for start in range(0, len(reviews), batch_enrich.BATCH_SIZE)
    ]
    canonical_batches = {index: batch for index, batch in enumerate(canonical_list, start=1)}
    signature = batch_enrich.batch_signature(reviews)
    checkpoint_dir = args.checkpoint_dir or (args.output_dir / "batch_v2_checkpoint" / signature)
    checkpoint_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        source_dir = Path(tmp)
        if args.zip_path.is_dir():
            csv_files = sorted(args.zip_path.glob("*.csv"))
        else:
            if not args.zip_path.is_file():
                raise SystemExit(f"File not found: {args.zip_path}")
            with zipfile.ZipFile(args.zip_path) as archive:
                archive.extractall(source_dir)
            csv_files = sorted(source_dir.rglob("*.csv"))

        imported = 0
        skipped_existing = 0
        rejected = []

        for shard_file in csv_files:
            stem = shard_file.stem
            if not stem.isdigit():
                continue
            index = int(stem)
            if index not in canonical_batches:
                rejected.append((shard_file.name, f"Out-of-range batch index {index}"))
                continue
            target_path = checkpoint_dir / f"{index:05d}.csv"
            if target_path.exists():
                skipped_existing += 1
                continue
            try:
                preds, usage = batch_enrich.read_batch(shard_file, canonical_batches[index])
            except (ValueError, KeyError, ValidationError) as error:
                rejected.append((shard_file.name, str(error)))
                continue
            batch_enrich.save_batch(target_path, preds, usage)
            imported += 1

    # Full integrity audit across all 959 shards
    completed = 0
    missing = []
    model_counts = Counter()
    seen_ids = set()
    for index, batch in canonical_batches.items():
        shard_path = checkpoint_dir / f"{index:05d}.csv"
        if not shard_path.exists():
            missing.append(f"{index:05d}.csv")
            continue
        preds, usage = batch_enrich.read_batch(shard_path, batch)
        completed += len(preds)
        model_counts[usage.response_model] += len(preds)
        seen_ids.update(p.order_id for p in preds)

    print(f"Imported new shards: {imported} | skipped existing: {skipped_existing} | rejected: {len(rejected)}")
    for name, reason in rejected:
        print(f"  [REJECTED] {name}: {reason}")
    print(f"Checkpoint status: {completed:,} / {len(reviews):,} reviews ({len(seen_ids):,} unique IDs)")
    print(f"Model breakdown: {dict(model_counts)}")

    if missing:
        print(f"Still missing {len(missing)} shards: {', '.join(missing[:10])}")
        raise SystemExit(1)

    assert seen_ids == {r["order_id"] for r in reviews}, "ID set mismatch!"
    print("\nALL 14,375 REVIEWS VALIDATED! Ready to publish to PostgreSQL and rebuild dbt:")
    print(r"  .\.venv\Scripts\python.exe ai_enrichment\04_batch_enrich_reviews.py --publish-only")
    print(r"  .\.venv\Scripts\python.exe scripts\run_dbt.py run")
    print(r"  .\.venv\Scripts\python.exe scripts\run_dbt.py test")


if __name__ == "__main__":
    main()
