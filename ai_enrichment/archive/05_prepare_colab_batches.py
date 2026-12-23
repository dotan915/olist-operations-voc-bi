"""Validate sub-agent shards, merge valid batches into checkpoint, and export Colab batches."""

import argparse
from collections import Counter
from contextlib import closing
import csv
import json
from pathlib import Path
import sys
import shutil

from dotenv import load_dotenv
from pydantic import ValidationError

# Reuse exact canonical query, batching, validation, and shard I/O from 04_batch_enrich_reviews.py
import importlib.util

FOLDER = Path(__file__).resolve().parents[1]
ROOT = FOLDER.parent
sys.path.insert(0, str(FOLDER))

from review_classifier import Usage

_spec = importlib.util.spec_from_file_location("batch_enrich", FOLDER / "04_batch_enrich_reviews.py")
batch_enrich = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(batch_enrich)

SUBAGENT_MODEL_LABEL = "subagent_manual_v2"


def discover_subagent_csvs(outputs_dir: Path) -> list[Path]:
    """Find production sub-agent shard CSVs while excluding eval/reference files."""
    candidates: list[Path] = []
    for folder_name in ("chat_agent_production", "chat_agent_production_720_839"):
        folder = outputs_dir / folder_name
        if folder.is_dir():
            candidates.extend(sorted(folder.glob("*.csv")))
    candidates.extend(sorted(outputs_dir.glob("chat_agent_shard_*.csv")))
    return candidates


def parse_and_validate_subagent_file(
    path: Path,
    id_to_batch_index: dict[str, int],
    canonical_batches: dict[int, list[dict]],
) -> tuple[int | None, list | None, str | None]:
    """Validate every row of a sub-agent CSV against Pydantic and canonical batch IDs."""
    try:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
    except Exception as error:
        return None, None, f"CSV read error: {error}"

    if not rows:
        return None, None, "Empty CSV"

    missing_cols = set(batch_enrich.FIELDS).difference(rows[0].keys())
    if missing_cols:
        return None, None, f"Missing columns: {sorted(missing_cols)}"

    order_ids = [row["order_id"].strip() for row in rows]
    if len(set(order_ids)) != len(order_ids):
        return None, None, "Duplicate order_id inside file"

    unknown_ids = [oid for oid in order_ids if oid not in id_to_batch_index]
    if unknown_ids:
        return None, None, f"{len(unknown_ids)} order_id(s) not in eligible staging snapshot"

    batch_indices = {id_to_batch_index[oid] for oid in order_ids}
    if len(batch_indices) != 1:
        return None, None, f"Rows span multiple canonical batches: {sorted(batch_indices)}"

    batch_index = next(iter(batch_indices))
    expected_ids = [item["order_id"] for item in canonical_batches[batch_index]]
    if set(order_ids) != set(expected_ids):
        return (
            batch_index,
            None,
            f"Incomplete batch {batch_index:05d}: got {len(order_ids)}/{len(expected_ids)} IDs",
        )

    validated_by_id = {}
    for row_num, row in enumerate(rows, start=2):
        try:
            fields = {name: row[name].strip() for name in batch_enrich.FIELDS}
            fields["severity_score"] = int(fields["severity_score"])
            pred = batch_enrich.BatchPrediction.model_validate(fields)
        except (ValueError, ValidationError) as error:
            return batch_index, None, f"Row {row_num} ({row.get('order_id')}): {error}"
        validated_by_id[pred.order_id] = pred

    # Reorder strictly to canonical batch order
    ordered_predictions = [validated_by_id[oid] for oid in expected_ids]
    return batch_index, ordered_predictions, None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=FOLDER / "outputs")
    parser.add_argument("--checkpoint-dir", type=Path, default=None)
    parser.add_argument("--dry-run", action="store_true", help="Validate without writing merged shards.")
    args = parser.parse_args()

    load_dotenv(ROOT / ".env", encoding="utf-8-sig")

    with closing(batch_enrich.connect()) as connection, connection.cursor() as cursor:
        reviews = batch_enrich.eligible_reviews(cursor)

    if not reviews:
        raise SystemExit("No eligible reviews found in staging.stg_order_reviews.")

    canonical_list = [
        reviews[start : start + batch_enrich.BATCH_SIZE]
        for start in range(0, len(reviews), batch_enrich.BATCH_SIZE)
    ]
    canonical_batches = {index: batch for index, batch in enumerate(canonical_list, start=1)}
    id_to_batch_index = {
        row["order_id"]: index
        for index, batch in canonical_batches.items()
        for row in batch
    }

    signature = batch_enrich.batch_signature(reviews)
    checkpoint_dir = args.checkpoint_dir or (args.output_dir / "batch_v2_checkpoint" / signature)
    checkpoint_dir.mkdir(parents=True, exist_ok=True)

    # 1. Load & verify existing checkpoint shards
    existing_models = Counter()
    existing_batches = {}
    for index, batch in canonical_batches.items():
        shard_path = checkpoint_dir / f"{index:05d}.csv"
        if shard_path.exists():
            preds, usage = batch_enrich.read_batch(shard_path, batch)
            existing_batches[index] = (preds, usage)
            existing_models[usage.response_model or "unknown"] += len(preds)

    existing_reviews = sum(len(preds) for preds, _ in existing_batches.values())
    print(f"Eligible reviews in PostgreSQL: {len(reviews):,} ({len(canonical_batches):,} batches)")
    print(f"Checkpoint dir: {checkpoint_dir}")
    print(f"Existing valid checkpoint: {existing_reviews:,} reviews across {len(existing_batches):,} shards")
    print(f"Existing model breakdown: {dict(existing_models)}")

    # 2. Validate & merge sub-agent shards
    subagent_files = discover_subagent_csvs(args.output_dir)
    merged_count = 0
    merged_rows = 0
    skipped_existing = 0
    rejected = []

    for csv_path in subagent_files:
        batch_index, preds, error = parse_and_validate_subagent_file(
            csv_path, id_to_batch_index, canonical_batches
        )
        if error is not None:
            rejected.append({"file": str(csv_path.relative_to(args.output_dir)), "reason": error})
            continue

        if batch_index in existing_batches:
            skipped_existing += 1
            continue

        usage = Usage(
            response_model=SUBAGENT_MODEL_LABEL,
            api_responses=0,
            input_tokens=0,
            cached_input_tokens=0,
            output_tokens=0,
        )
        shard_path = checkpoint_dir / f"{batch_index:05d}.csv"
        if not args.dry_run:
            batch_enrich.save_batch(shard_path, preds, usage)
        existing_batches[batch_index] = (preds, usage)
        existing_models[SUBAGENT_MODEL_LABEL] += len(preds)
        merged_count += 1
        merged_rows += len(preds)

    print(
        f"\nSub-agent scan: {len(subagent_files)} files found | "
        f"merged: {merged_count} shards ({merged_rows:,} reviews) | "
        f"already in checkpoint: {skipped_existing} | "
        f"rejected: {len(rejected)}"
    )
    for item in rejected:
        print(f"  [REJECTED] {item['file']}: {item['reason']}")

    # 3. Export remaining batches for Colab
    remaining_batches = []
    remaining_review_count = 0
    for index, batch in canonical_batches.items():
        if index not in existing_batches:
            remaining_batches.append(
                {
                    "batch_index": index,
                    "shard_name": f"{index:05d}.csv",
                    "reviews": batch,
                }
            )
            remaining_review_count += len(batch)

    total_done = sum(len(preds) for preds, _ in existing_batches.values())
    assert total_done + remaining_review_count == len(reviews), "Count reconciliation failed!"

    export_payload = {
        "checkpoint_dir_name": checkpoint_dir.name,
        "batch_size": batch_enrich.BATCH_SIZE,
        "total_eligible_reviews": len(reviews),
        "completed_reviews": total_done,
        "completed_shards": len(existing_batches),
        "remaining_reviews": remaining_review_count,
        "remaining_batches_count": len(remaining_batches),
        "completed_model_breakdown": dict(existing_models),
        "batches": remaining_batches,
    }

    export_path = args.output_dir / "colab_remaining_batches.json"
    if not args.dry_run:
        export_path.write_text(
            json.dumps(export_payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        # Also copy convenience upload bundle
        upload_dir = args.output_dir / "colab_upload"
        upload_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(export_path, upload_dir / export_path.name)
        gt_path = FOLDER / "ground_truth_150_labeled.csv"
        if gt_path.exists():
            shutil.copy2(gt_path, upload_dir / gt_path.name)

    print(f"\nUpdated checkpoint total: {total_done:,} / {len(reviews):,} reviews ({len(existing_batches):,} / {len(canonical_batches):,} shards)")
    print(f"Updated model breakdown: {dict(existing_models)}")
    print(f"Remaining for Colab: {remaining_review_count:,} reviews across {len(remaining_batches):,} batches")
    if not args.dry_run:
        print(f"Exported Colab input JSON -> {export_path}")


if __name__ == "__main__":
    main()
