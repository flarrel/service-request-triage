"""Train a router and compare it with deterministic routing baselines."""
import re
from collections import Counter

from sklearn.feature_extraction import DictVectorizer
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report, f1_score
from sklearn.naive_bayes import MultinomialNB
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.preprocessing import FunctionTransformer

from .data import quality, tickets

KEYWORDS = {
    "access": {"password", "account", "login", "permission", "authentication"},
    "device": {"laptop", "workstation", "hardware", "printer", "charger"},
    "software": {"application", "software", "installation", "license", "plugin"},
    "network": {"wifi", "network", "internet", "ethernet", "vpn"},
}
MIN_CONFIDENCE = 0.60


def texts(rows):
    return [row["text"] for row in rows]


def metadata(rows):
    return [{"channel": row["channel"], "site": row["site"]} for row in rows]


def keyword_route(text):
    words = set(re.findall(r"\w+", text.lower()))
    counts = {queue: len(words & keywords) for queue, keywords in KEYWORDS.items()}
    return max(counts, key=counts.get)


def make_model(estimator):
    features = FeatureUnion([
        ("text", Pipeline([
            ("select", FunctionTransformer(texts)),
            ("vectorize", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)),
        ])),
        ("metadata", Pipeline([
            ("select", FunctionTransformer(metadata)),
            ("encode", DictVectorizer()),
        ])),
    ])
    return Pipeline([("features", features), ("classifier", estimator)])


def train():
    rows = tickets()
    profile = quality(rows)
    train_rows, validation, test = ([row for row in rows if row["split"] == split]
                                    for split in ("train", "validation", "test"))
    labels = [row["queue"] for row in train_rows]
    validation_labels = [row["queue"] for row in validation]
    candidates = {
        "naive_bayes": MultinomialNB(alpha=0.3),
        "logistic_c1": LogisticRegression(C=1, random_state=41),
        "logistic_c8": LogisticRegression(C=8, random_state=41),
    }
    models = {name: make_model(estimator).fit(train_rows, labels) for name, estimator in candidates.items()}
    scores = {name: f1_score(validation_labels, model.predict(validation), average="macro")
              for name, model in models.items()}
    selected = max(scores, key=scores.get)
    model = models[selected]
    expected = [row["queue"] for row in test]
    predicted = model.predict(test)
    majority = Counter(labels).most_common(1)[0][0]
    report = {
        "data": profile,
        "selected": selected,
        "validation_macro_f1": scores,
        "test_macro_f1": {
            "majority": f1_score(expected, [majority] * len(test), average="macro"),
            "keyword": f1_score(expected, [keyword_route(row["text"]) for row in test], average="macro"),
            "model": f1_score(expected, predicted, average="macro"),
        },
        "test_per_class": classification_report(expected, predicted, output_dict=True, zero_division=0),
        "test_errors": [
            {"text": row["text"], "expected": label, "predicted": str(guess)}
            for row, label, guess in zip(test, expected, predicted) if label != guess
        ],
        "test_manual_review": int((model.predict_proba(test).max(axis=1) < MIN_CONFIDENCE).sum()),
    }
    return model, report


def suggest(model, row):
    scores = model.predict_proba([row])[0]
    winner = int(scores.argmax())
    confidence = float(scores[winner])
    text_features = dict(model.named_steps["features"].transformer_list)["text"]
    has_signal = text_features.transform([row]).nnz > 0
    return str(model.classes_[winner]) if has_signal and confidence >= MIN_CONFIDENCE else "manual", confidence
