"""Quick test script to verify google-genai integration"""
import os
import asyncio
from dotenv import load_dotenv

load_dotenv()

async def test_genai():
    try:
        from google import genai
        from google.genai import types
        
        api_key = os.getenv('GEMINI_API_KEY')
        model_name = os.getenv('MODEL_NAME', 'gemini-1.5-flash')
        
        print(f"Testing with model: {model_name}")
        print(f"API key present: {bool(api_key)}")
        
        client = genai.Client(api_key=api_key)
        
        response = client.models.generate_content(
            model=model_name,
            contents="Say hello in one sentence",
            config=types.GenerateContentConfig(
                temperature=1.0,
                max_output_tokens=50,
            )
        )
        
        print(f"Response: {response.text}")
        print("✅ Test successful!")
        
    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(test_genai())
