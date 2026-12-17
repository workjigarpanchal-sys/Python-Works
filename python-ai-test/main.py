from fastapi import FastAPI
from textblob import TextBlob

app = FastAPI(title="Magento AI Assistant Demo")

@app.get("/")
def read_root():
    return {
        "status": "Online",
        "message": "Welcome to your first Python AI API!",
        "docs": "/docs"
    }

@app.get("/analyze/review")
def analyze_review(text: str):
    """
    AI Logic: Analyzing if a customer review is positive or negative.
    """
    analysis = TextBlob(text)
    # Polarity: -1 (Negative) to 1 (Positive)
    score = analysis.sentiment.polarity
    
    if score > 0:
        sentiment = "Positive"
    elif score < 0:
        sentiment = "Negative"
    else:
        sentiment = "Neutral"

    return {
        "review_text": text,
        "ai_sentiment": sentiment,
        "confidence_score": round(score, 2)
    }
