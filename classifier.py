"""Two ways to classify an Arabic customer inquiry: keywords and a trained model."""
import re

import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline

KEYWORDS = {
    "تسجيل الدخول": ["دخول", "كلمه المرور", "رمز", "حسابي"],
    "العقود": ["عقد", "توثيق"],
    "الرواتب": ["راتب", "رواتب", "خصم"],
    "شكوى": ["شكوى", "بلاغ", "مشكله"],
}
DEFAULT = "استفسار عام"


def clean(text):
    """Make different spellings of the same Arabic word look the same."""
    text = re.sub(r"[\u064B-\u0652\u0640]", "", text)  # diacritics and tatweel
    text = re.sub("[أإآ]", "ا", text)
    return text.replace("ة", "ه").replace("ى", "ي").strip()


def classify_by_keywords(text):
    text = clean(text)
    for label, words in KEYWORDS.items():
        if any(clean(word) in text for word in words):
            return label
    return DEFAULT


def load_data(path="data.csv"):
    return pd.read_csv(path, encoding="utf-8-sig")


def build_model():
    """Turn pieces of words into numbers, then learn which pieces point to which label."""
    return make_pipeline(
        TfidfVectorizer(preprocessor=clean, analyzer="char_wb", ngram_range=(3, 5)),
        LogisticRegression(C=10, max_iter=1000),
    )


def train(data):
    return build_model().fit(data["text"], data["label"])


def predict(model, text):
    """Return the most likely label and how sure the model is (0 to 1)."""
    scores = model.predict_proba([text])[0]
    best = scores.argmax()
    return model.classes_[best], float(scores[best])
