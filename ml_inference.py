"""
ml_inference.py
---------------
Loads and wraps all 3 local ML models:
  1. SentimentModel   — positive / neutral / negative
  2. RegressionModel  — severity score 0-1 (only for negative text)
  3. AutoReplyModel   — suggests an appropriate reply based on detected intent
"""

import os
import joblib
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).parent / "models"

# ──────────────────────────────────────────────────────────────────────────────
# Sentiment Model
# ──────────────────────────────────────────────────────────────────────────────
class SentimentModel:
    """
    Logistic Regression model trained on balanced GoEmotions data.
    Labels: 1 = positive, 0 = neutral, -1 = negative
    """

    LABEL_MAP = {1: "positive", 0: "neutral", -1: "negative"}

    def __init__(self):
        model_dir = BASE_DIR / "sentiment_analysis"
        self.model = joblib.load(model_dir / "sentiment_model.pkl")
        self.vectorizer = joblib.load(model_dir / "tfidf_vectorizer.pkl")
        logger.info("✅ SentimentModel loaded.")

    def predict(self, text: str) -> str:
        """Returns 'positive', 'neutral', or 'negative'."""
        try:
            vec = self.vectorizer.transform([text])
            label_int = self.model.predict(vec)[0]
            return self.LABEL_MAP.get(int(label_int), "neutral")
        except Exception as e:
            logger.warning(f"SentimentModel.predict error: {e}")
            return "neutral"


# ──────────────────────────────────────────────────────────────────────────────
# Negativity Severity Regression Model
# ──────────────────────────────────────────────────────────────────────────────
class RegressionModel:
    """
    LinearSVR model – only activated when sentiment is 'negative'.
    Outputs a float severity score (clipped to 0-1).
    """

    def __init__(self):
        model_dir = BASE_DIR / "negative_regression"
        self.model = joblib.load(model_dir / "severity_model.pkl")
        self.vectorizer = joblib.load(model_dir / "vectorizer.pkl")
        logger.info("✅ RegressionModel loaded.")

    def predict_severity(self, text: str) -> float:
        """Returns severity score between 0.0 and 1.0."""
        try:
            vec = self.vectorizer.transform([text])
            score = float(self.model.predict(vec)[0])
            # Clip to [0, 1]
            return min(1.0, max(0.0, score))
        except Exception as e:
            logger.warning(f"RegressionModel.predict_severity error: {e}")
            return 0.5


# ──────────────────────────────────────────────────────────────────────────────
# Auto Reply Model
# ──────────────────────────────────────────────────────────────────────────────
class AutoReplyModel:
    """
    Intent classifier + response map.
    Given a post text, detects the intent and returns a pre-built reply.
    """

    def __init__(self):
        model_dir = BASE_DIR / "auto_reply"
        self.model = joblib.load(model_dir / "intent_model.pkl")
        self.vectorizer = joblib.load(model_dir / "vectorizer.pkl")
        self.responses: dict = joblib.load(model_dir / "intent_to_responses.pkl")
        logger.info("✅ AutoReplyModel loaded.")

    def get_reply(self, text: str) -> str:
        """Returns a suggested auto-reply string."""
        try:
            vec = self.vectorizer.transform([text])
            intent = self.model.predict(vec)[0]
            options = self.responses.get(intent, [])
            if options:
                # Pick first response (deterministic)
                reply = options[0] if isinstance(options, list) else str(options)
                return str(reply)[:300]  # cap length
            return "Thank you for your feedback!"
        except Exception as e:
            logger.warning(f"AutoReplyModel.get_reply error: {e}")
            return "Thank you for your feedback!"


# ──────────────────────────────────────────────────────────────────────────────
# Unified Inference Interface
# ──────────────────────────────────────────────────────────────────────────────
class MLInference:
    """
    Single entry point that runs all 3 models on a given text.
    """

    def __init__(self):
        self.sentiment_model = SentimentModel()
        self.regression_model = RegressionModel()
        self.auto_reply_model = AutoReplyModel()

    def analyze(self, text: str) -> dict:
        """
        Full analysis pipeline:
          - sentiment:      'positive' | 'neutral' | 'negative'
          - negative_score: float 0-1 (only meaningful when sentiment == 'negative')
          - auto_reply:     suggested reply string
        """
        if not text or not text.strip():
            return {
                "sentiment": "neutral",
                "negative_score": 0.0,
                "auto_reply": "",
            }

        sentiment = self.sentiment_model.predict(text)

        # Only run regression for negative text (saves time + matches model purpose)
        if sentiment == "negative":
            negative_score = self.regression_model.predict_severity(text)
        else:
            negative_score = 0.0

        auto_reply = self.auto_reply_model.get_reply(text)

        return {
            "sentiment": sentiment,
            "negative_score": round(negative_score, 4),
            "auto_reply": auto_reply,
        }


# Singleton — import this everywhere
inference = MLInference()
