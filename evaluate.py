"""Compare both methods. The model is always tested on sentences it has not seen."""
from sklearn.metrics import accuracy_score, classification_report
from sklearn.model_selection import StratifiedKFold, cross_val_predict

from classifier import build_model, classify_by_keywords, load_data


def evaluate():
    data = load_data()
    folds = StratifiedKFold(n_splits=5, shuffle=True, random_state=0)
    model_guess = cross_val_predict(build_model(), data["text"], data["label"], cv=folds)
    keyword_guess = data["text"].apply(classify_by_keywords)
    return data["label"], keyword_guess, model_guess


if __name__ == "__main__":
    truth, keywords, model = evaluate()
    print(f"Keywords: {accuracy_score(truth, keywords):.0%}")
    print(f"Model:    {accuracy_score(truth, model):.0%}")
    print(classification_report(truth, model))
