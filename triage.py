"""Decide a new ticket's category and priority."""
from classifier import clean, predict

UNSURE = "غير مصنف"
# Below this confidence a person picks the category.
MIN_CONFIDENCE = 0.45

PRIORITIES = ["عالية", "متوسطة", "منخفضة"]
URGENT_WORDS = ["عاجل", "ضروري", "مستعجل", "اليوم اخر", "موقوف", "اختراق", "مخترق", "احتيال"]
BASE_PRIORITY = {
    "تسجيل الدخول": "متوسطة",
    "العقود": "متوسطة",
    "الرواتب": "متوسطة",
    "شكوى": "عالية",
    "استفسار عام": "منخفضة",
    UNSURE: "متوسطة",
}


def choose_category(model, message):
    label, confidence = predict(model, message)
    return (label if confidence >= MIN_CONFIDENCE else UNSURE), confidence


def choose_priority(message, category):
    text = clean(message)
    if any(clean(word) in text for word in URGENT_WORDS):
        return "عالية"
    return BASE_PRIORITY[category]
