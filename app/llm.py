import os
import json
from groq import Groq

def generate_ad_captions(brand: str, product: str, highlights: str, vibe: str) -> list:
    client = Groq(api_key=os.getenv("GROQ_API_KEY"))
    prompt = f"""You are a top-tier digital marketing copywriter. Write 3 DISTINCT Instagram ad variations.
    Brand: {brand}
    Product: {product}
    Key Highlights: {highlights}
    Target Vibe/Tone: {vibe}
    
    Return the output in strict JSON format matching this structure:
    {{
      "variations": [
        {{"headline": "Catchy text", "body": "Caption with emojis", "hashtags": ["#tag1", "#tag2"]}},
        {{"headline": "...", "body": "...", "hashtags": [...]}},
        {{"headline": "...", "body": "...", "hashtags": [...]}}
      ]
    }}"""
    
    try:
        completion = client.chat.completions.create(
            model="llama-3.1-8b-instant",
            messages=[
                {"role": "system", "content": "You output valid JSON only. No markdown formatting."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.7,
            response_format={"type": "json_object"}
        )
        response_data = json.loads(completion.choices[0].message.content)
        return response_data.get("variations", [])
    except Exception as e:
        print(f"LLM Error: {e}")
        return [{"headline": f"Discover {product}", "body": f"Experience {brand}.", "hashtags": ["#ad"]}] * 3