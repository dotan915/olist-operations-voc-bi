"""Score a fixed Portuguese keyword baseline against the labeled reference sample."""

import argparse
import re
import unicodedata
from pathlib import Path

import pandas as pd
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score

FOLDER = Path(__file__).resolve().parent
OTHER = "other_or_generic_negative"

# Check more specific events before general shipping or support terms.
RULES = (
    ("cancellation_or_refund", re.compile(r"\b(?:cancel|estorn|reembols|ressarc|devoluc|devolvi)")),
    ("wrong_or_missing_item", re.compile(
        r"\b(?:errad|incomplet|falt(?:a|ou|ando)\b|outro produto\b|outra cor\b)"
        r"|\b(?:veio|enviaram|mandaram|recebi)\s+(?:um\s+)?(?:produto\s+)?diferent"
    )),
    ("damaged_or_packaging", re.compile(
        r"\b(?:quebr|danific|amass|rachad|embalag|caixa\s+rasgad|vidro\s+partid)"
    )),
    ("delivery_delay", re.compile(
        r"\b(?:atras|demor|prazo|correio|extravi)"
        r"|\bnao\s+(?:cheg|receb|entreg)|\bainda\s+(?:nao\s+)?recebi"
    )),
    ("product_quality_mismatch", re.compile(
        r"\b(?:qualidade|defeit|falsific|fragil|descasc|mal feit|nao funciona)"
        r"|\b(?:diferente|distinto)\s+d[ao]\s+(?:anuncio|foto|descric)"
    )),
    ("seller_or_cs_issue", re.compile(
        r"\b(?:atendimento|suporte|vendedor|respost|nao respond|nao retorn|sem contato)"
    )),
)
LABELS = [label for label, _ in RULES] + [OTHER]


def classify(comment):
    folded = unicodedata.normalize("NFKD", comment.casefold())
    normalized = "".join(char for char in folded if not unicodedata.combining(char))
    for label, pattern in RULES:
        if pattern.search(normalized):
            return label
    return OTHER


def read_ground_truth(path):
    if not path.is_file():
        raise SystemExit(f"Labeled reference CSV required: {path}")
    data = pd.read_csv(path, encoding="utf-8-sig", keep_default_na=False, dtype={"order_id": str})
    required = {"order_id", "review_score", "review_comment_message", "true_root_cause"}
    if missing := required.difference(data.columns):
        raise SystemExit(f"Missing columns: {', '.join(sorted(missing))}")
    if data["order_id"].nunique() != 150 or data["review_score"].value_counts().to_dict() != {1: 50, 2: 50, 3: 50}:
        raise SystemExit("Expected 150 distinct sampled orders with 50 reviews at each rating.")
    data["true_root_cause"] = data["true_root_cause"].str.strip()
    invalid = ~data["true_root_cause"].isin(LABELS)
    if invalid.any():
        raise SystemExit(f"{invalid.sum()} rows contain blank or unknown reference labels.")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input", type=Path, default=FOLDER / "ground_truth_150_labeled.csv",
        help="CSV containing the 150 reference root-cause labels.",
    )
    data = read_ground_truth(parser.parse_args().input)
    true_labels = data["true_root_cause"]
    predicted = data["review_comment_message"].map(classify)
    print(f"Accuracy: {accuracy_score(true_labels, predicted):.4%}")
    print(f"Macro-F1: {f1_score(true_labels, predicted, labels=LABELS, average='macro', zero_division=0):.4%}")
    print(classification_report(true_labels, predicted, labels=LABELS, zero_division=0))
    matrix = confusion_matrix(true_labels, predicted, labels=LABELS)
    print("Confusion matrix (rows = reference labels, columns = predicted labels)")
    print(pd.DataFrame(matrix, index=LABELS, columns=LABELS).to_string())


if __name__ == "__main__":
    main()
