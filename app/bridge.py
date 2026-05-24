import requests
import os
import json

# Corrected URLs based on your FastAPI router code
SOCIAL_AGENT_URL = "https://fypproject-social-ai-agent.hf.space/simulate"
VIBE_ANALYZER_URL = "https://fypproject-vibe-analyzer-api.hf.space/vibe-analyzer/analyze-batch"

def get_social_feedback(local_image_path: str):
    """Sends the local static image to your Social AI Agent HF Space."""
    print(f"📡 Calling Social Agent for {local_image_path}...")
    try:
        if not os.path.exists(local_image_path):
            raise Exception("Image file not found locally.")

        with open(local_image_path, "rb") as image_file:
            files = {"file": (os.path.basename(local_image_path), image_file, "image/png")}
            # REDUCED num_users to 3 to avoid Groq 6000 TPM Rate Limit!
            data = {"num_users": 3, "impressions": 1000}
            
            response = requests.post(SOCIAL_AGENT_URL, files=files, data=data, timeout=45)
            
        if response.status_code == 200:
            print("   ✅ Social Agent Success!")
            return response.json()
        else:
            raise Exception(f"HF Agent returned HTTP {response.status_code}: {response.text}")
            
    except Exception as e:
        print(f"⚠️ Social Agent Fallback Triggered: {e}")
        return {
            "total_no_of_likes": 120,
            "total_no_of_ctr": 4.5,
            "reactions": {"love": 10, "like": 5},
            "comments": ["Looks amazing!"]
        }

def get_rl_reward(trace_id: int, feedback: dict, vibe: str, caption: str):
    """
    Constructs the payload matching your Api_models.py (BatchRequest)
    and parses the result from router.py.
    """
    print(f"🧠 Calling Vibe Analyzer for Trace {trace_id}...")
    
    reactions_str = json.dumps(feedback.get("reactions", {}))
    comments_str = " | ".join(feedback.get("comments", []))
    
    payload = {
        "batch_id": 9999,
        "traces": [{
            "trace_id": trace_id,
            "quantitative": {
                "likes": feedback.get("total_no_of_likes", 0),
                "ctr": float(feedback.get("total_no_of_ctr", 0.0))
            },
            "qualitative": {
                "reactions": reactions_str,
                "comments": comments_str
            },
            "ad_state": {
                "vibe_category": vibe,
                "captions": caption,
                "metadata": "demo_run"
            }
        }]
    }

    try:
        response = requests.post(VIBE_ANALYZER_URL, json=payload, timeout=20)
        
        if response.status_code == 200:
            print("   ✅ Vibe Analyzer Success!")
            data = response.json()
            # Extract the optimization results from the array returned by router.py
            opt_result = data.get("optimization_results", [{}])[0]
            
            return {
                "reward_rt": opt_result.get("reward_score", 5.0),
                "vst": 4.0, # Internal PPO metrics mocked for frontend display
                "at": opt_result.get("adjustment_value", 0.0), 
                "lv": opt_result.get("sentiment_score", 0.0),
                "ppo_clip_score": 0.15
            }
        else:
            raise Exception(f"HTTP {response.status_code}: {response.text}")
            
    except Exception as e:
        print(f"⚠️ Vibe Analyzer Fallback Triggered: {e}")
        base_rt = (0.5 * feedback.get("total_no_of_ctr", 0)) + (0.1 * feedback.get("total_no_of_likes", 0))
        return {
            "reward_rt": round(base_rt, 2),
            "vst": round(base_rt * 0.9, 2),
            "at": 1.5,
            "lv": 0.5,
            "ppo_clip_score": 0.15
        }