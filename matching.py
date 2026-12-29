"""Parse one quantity per line and rank unit-compatible catalog entries."""
import csv
from difflib import SequenceMatcher
from pathlib import Path
import re

from sklearn.feature_extraction.text import TfidfVectorizer

ROOT = Path(__file__).parent
UNITS = {"bag": "bag", "bags": "bag", "pcs": "piece", "pieces": "piece",
         "piece": "piece", "pc": "piece", "rolls": "roll", "roll": "roll",
         "kg": "kg", "kgs": "kg"}
LINE = re.compile(r"^(?:(?:please |pls )?(?:need |send |issue )?)"
                  r"([1-9]\d{0,3})\s*([a-z]+)\s+(?:of\s+)?(.+)$", re.I)


def normalize(text):
    return " ".join(re.findall(r"[a-z]+|\d+", text.lower()))


def specs(text):
    return sorted(re.findall(r"\d+", text))


def consistent(description, product):
    """Unknown words must not disappear into a high score for a shared dimension."""
    words = set(re.findall(r"[a-z]+", description.lower()))
    vocabulary = set(re.findall(r"[a-z]+", (product["name"]+" "+product["aliases"]).lower()))
    if not words - {"mm"}:
        return False
    for term in words:
        if term in vocabulary:
            continue
        # Permit modest typos in product words but never fuzzy-match units or codes.
        if len(term) <= 2 or not any(
            SequenceMatcher(None, term, candidate).ratio() >= .75
            for candidate in vocabulary if len(candidate) >= 3
        ):
            return False
    return True


class Catalog:
    def __init__(self, path=ROOT / "catalog.csv", analyzer="char_wb"):
        with open(path, newline="", encoding="utf8") as f:
            products = list(csv.DictReader(f))
        self.products = {p["sku"]: p for p in products}
        if not products or len(self.products) != len(products):
            raise ValueError("Need distinct catalog identifiers")
        self.keys, descriptions = [], []
        for sku, product in self.products.items():
            if not re.fullmatch(r"[A-Z][A-Z0-9]{1,12}", sku) or int(product["stock"]) < 0:
                raise ValueError("Invalid catalog ID or stock")
            for desc in [product["name"], *product["aliases"].split("|")]:
                if specs(desc) != specs(product["name"]):
                    raise ValueError(f"Alias changes specification for {sku}")
                self.keys.append(sku)
                descriptions.append(normalize(desc))
        sizes = (3, 5) if analyzer == "char_wb" else (1, 1)
        self.vectorizer = TfidfVectorizer(analyzer=analyzer, ngram_range=sizes,
                                         token_pattern=None if analyzer=="char_wb" else r"\b\w+\b")
        self.matrix = self.vectorizer.fit_transform(descriptions)

    def rank(self, description, unit):
        query = self.vectorizer.transform([normalize(description)])
        scores = (self.matrix @ query.T).toarray().ravel()
        numbers = specs(description)
        best = {}
        allowed = {sku for sku, product in self.products.items()
                   if product["unit"] == unit and consistent(description, product)}
        for sku, score in zip(self.keys, scores):
            item = self.products[sku]
            if sku not in allowed:
                continue
            if numbers and numbers != specs(item["name"]):
                continue
            best[sku] = max(float(score), best.get(sku, 0))
        return [(k, v) for k, v in sorted(best.items(), key=lambda x: -x[1]) if v >= .20][:3]

    def parse(self, raw):
        result = dict(source=raw, quantity=None, unit=None, options=[], suggested=None)
        match = LINE.fullmatch(raw.strip())
        if not match or match[2].lower() not in UNITS:
            return dict(result, reason="Use a whole quantity, unit and item on each line.")
        qty, unit, text = int(match[1]), UNITS[match[2].lower()], match[3]
        result.update(quantity=qty, unit=unit)
        if re.search(r"[,;&+/]|\b(and|or|except|cancel|instead|not|no|minus)\b|\d\.\d", text, re.I):
            return dict(result, reason="Split or clarify this line before matching.")
        picks = self.rank(text, unit)
        if not picks:
            return dict(result, reason="No close match. Check the unit, item or size.")
        result["options"] = [sku for sku, _ in picks]
        top, score = picks[0]
        gap = score - (picks[1][1] if len(picks) > 1 else 0)
        if not specs(text) and specs(self.products[top]["name"]):
            return dict(result, reason="Confirm the missing size or grade with the site.")
        if score < .52 or gap < .14 or normalize(text) in {"cement", "tape", "wire", "pipe", "bar"}:
            return dict(result, reason="Check the item with the site before selecting.")
        return dict(result, suggested=top, reason="Suggested from catalog")
