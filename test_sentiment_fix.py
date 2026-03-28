import os
import asyncio
import logging
from dotenv import load_dotenv

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("test-sentiment")

load_dotenv()

async def test_sentiment():
    transcript_text = "[USER] Hello, I am very happy with the service!\n[ASSISTANT] Thank you! How else can I help?"
    
    print("\n--- Testing Sentiment Analysis Fix ---")
    
    # Simulate logic from agent.py
    try:
        import openai as _oai  # type: ignore

        # Determine model and API key based on available environment variables
        sentiment_api_key = os.environ.get("OPENROUTER_API_KEY")
        sentiment_base_url = "https://openrouter.ai/api/v1"
        sentiment_model = "meta-llama/llama-3.1-8b-instruct"

        if not sentiment_api_key:
            sentiment_api_key = os.environ.get("GROQ_API_KEY")
            sentiment_base_url = "https://api.groq.com/openai/v1"
            sentiment_model = "llama-3.3-70b-versatile"
        
        if not sentiment_api_key:
            sentiment_api_key = os.environ.get("OPENAI_API_KEY")
            sentiment_base_url = None
            sentiment_model = "gpt-4o-mini"
            if sentiment_api_key and (sentiment_api_key.startswith("sk-or-") or "openrouter" in sentiment_api_key.lower()):
                sentiment_base_url = "https://openrouter.ai/api/v1"

        print(f"Using Key: {sentiment_api_key[:10]}... (if any)")
        print(f"Using Base URL: {sentiment_base_url}")
        print(f"Using Model: {sentiment_model}")

        if sentiment_api_key:
            _client = _oai.AsyncOpenAI(api_key=sentiment_api_key, base_url=sentiment_base_url)
            resp = await _client.chat.completions.create(
                model=sentiment_model,
                max_tokens=5,
                messages=[
                    {
                        "role": "user",
                        "content": f"Classify this call as one word: positive, neutral, negative, or frustrated.\n\n{str(transcript_text)[:800]}",
                    }
                ],
            )
            sentiment = resp.choices[0].message.content.strip().lower()
            print(f"SUCCESS! Sentiment detected: {sentiment}")
        else:
            print("FAILED: No API key available for sentiment analysis")
            
    except Exception as e:
        print(f"FAILED with error: {e}")

if __name__ == "__main__":
    asyncio.run(test_sentiment())
