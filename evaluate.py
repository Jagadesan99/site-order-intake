"""Compare two rankers on a small, hand-labelled set of site messages."""
import csv
import json
from matching import Catalog, ROOT


def evaluate(analyzer):
    engine = Catalog(analyzer=analyzer)
    with (ROOT / "cases.csv").open() as f:
        rows = list(csv.DictReader(f))
    known = [r for r in rows if r["expected"] != "REVIEW"]
    picked, top3, errors, unsafe = 0, 0, [], []
    for row in rows:
        result = engine.parse(row["line"])
        label = row["expected"]
        if label == "REVIEW":
            if result["suggested"]:
                unsafe.append(row["line"])
            continue
        top3 += label in result["options"]
        picked += label == result["suggested"]
        if result["suggested"] != label:
            errors.append(dict(row, suggestion=result["suggested"]))
    return dict(known=len(known), correct_suggestions=picked, top_three=top3, misses=errors,
                review_cases=len(rows)-len(known), unsafe_suggestions=unsafe)


if __name__ == "__main__":
    print(json.dumps({kind: evaluate(kind) for kind in ("word", "char_wb")}, indent=2))
