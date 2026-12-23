"""Export a deterministic 150-review sample for independent human labeling."""

import os
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import URL, create_engine

FOLDER = Path(__file__).resolve().parent
ROOT = FOLDER.parent
SAMPLE_PER_SCORE = 50
QUERY = """
    select order_id, review_id, review_score, review_comment_message
    from staging.stg_order_reviews
    where review_score in (1, 2, 3) and length(review_comment_message) >= 15
    order by order_id
"""


def main():
    load_dotenv(ROOT / ".env")
    engine = create_engine(URL.create(
        "postgresql+psycopg2",
        username=os.environ["PG_USER"],
        password=os.environ["PG_PASSWORD"],
        host=os.environ.get("PG_HOST", "127.0.0.1"),
        port=int(os.environ.get("PG_PORT", "55432")),
        database=os.environ.get("PG_DB", "olist_bi"),
    ))
    with engine.connect() as connection:
        eligible = pd.read_sql_query(QUERY, connection)

    by_score = eligible.groupby("review_score")
    sizes = by_score.size().reindex([1, 2, 3], fill_value=0)
    if (sizes < SAMPLE_PER_SCORE).any():
        raise SystemExit(f"Each rating needs {SAMPLE_PER_SCORE} eligible reviews. Found {sizes.to_dict()}.")
    sample = by_score.sample(n=SAMPLE_PER_SCORE, random_state=42)
    sample = sample.sort_values(["review_score", "order_id"]).assign(true_root_cause="")
    output = FOLDER / "ground_truth_150_raw.csv"
    sample.to_csv(output, index=False, encoding="utf-8-sig")
    print(f"Wrote {len(sample)} reviews to {output.name}: {sample.groupby('review_score').size().to_dict()}")


if __name__ == "__main__":
    main()
