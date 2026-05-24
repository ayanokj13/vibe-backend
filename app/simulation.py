import asyncio
import json
from supabase import Client
from app.bridge import get_social_feedback, get_rl_reward

async def run_live_simulation(batch_id: int, vibe: str, trace_ids: list, image_urls: list, captions: list, supabase: Client, manager):
    print(f"⚙️ Starting Live Orchestration for Batch: {batch_id}")
    
    total_iterations = 0
    
    # Run 2 distinct optimization phases (Phase 1 = Iters 1-3, Phase 2 = Iters 4-6)
    for phase in range(2):
        print(f"--- Entering Optimization Phase {phase + 1} ---")
        
        for i in range(3):
            total_iterations += 1
            await asyncio.sleep(4) # Let audience read the current state
            
            # --- PHASE 1 LOGIC (Use existing traces) ---
            if phase == 0:
                trace_id = trace_ids[i]
                local_img = image_urls[i]
                caption_data = captions[i]
                
            # --- PHASE 2 LOGIC (Simulate RL generating new assets) ---
            else:
                # FIXED: Correct filename modifier (P1V1 -> P1V11, P1V2 -> P1V22, P1V3 -> P1V33)
                base_img = image_urls[i]
                local_img = base_img.replace(".png", f"{i+1}.png")
                
                # Tweak caption to show AI refinement
                caption_data = captions[i].copy()
                caption_data["headline"] = f"[Refined] {caption_data['headline']}"
                
                # Create NEW traces in Supabase for the Phase 2 variants
                gen_payload = {
                    "batch_id": batch_id,
                    "varient_no": total_iterations,
                    "prompt": f"Phase 2 Optimization for {vibe}",
                    "img_url": "/" + local_img,
                    "caption_set": json.dumps(caption_data)
                }
                gen_res = supabase.table("generator_output").insert(gen_payload).execute()
                trace_id = gen_res.data[0]['trace_id']
                
                supabase.table("user_feedback").insert({"trace_id": trace_id, "reactions": {}, "comments": []}).execute()
                supabase.table("ad_feedback_scores").insert({"trace_id": trace_id, "ppo_clip_score": 0.0}).execute()

            caption_text = json.dumps(caption_data)
            
            # 1. Call HF Spaces
            feedback = get_social_feedback(local_img)
            rl_data = get_rl_reward(trace_id, feedback, vibe, caption_text)
            
            # Simulate compound improvement over phases
            simulated_ctr = feedback.get("total_no_of_ctr", 0.0) + (phase * 2.8) + (i * 0.4)
            simulated_likes = feedback.get("total_no_of_likes", 0) + (phase * 45) + (i * 12)
            simulated_reward = rl_data.get("reward_rt", 5.0) + (phase * 8.5) + (i * 1.5)

            # 2. Save to Supabase
            supabase.table("user_feedback").update({
                "total_no_of_likes": simulated_likes,
                "total_no_of_ctr": simulated_ctr,
                "reactions": feedback.get("reactions", {}),
                "comments": feedback.get("comments", [])
            }).eq("trace_id", trace_id).execute()

            metrics = {
                "reward_rt": simulated_reward,
                "vst": rl_data.get("vst", 4.0),
                "at": rl_data.get("at", 1.5),
                "lv": rl_data.get("lv", 0.5),
                "ppo_clip_score": rl_data.get("ppo_clip_score", 0.1)
            }
            supabase.table("ad_feedback_scores").update(metrics).eq("trace_id", trace_id).execute()

            # 3. Broadcast rich data to Angular WebSocket
            payload = {
                "type": "ITERATION_UPDATE",
                "batch_id": batch_id,
                "iteration": total_iterations,
                "img_url": "/" + local_img,
                "prompt_used": f"Phase {phase + 1} Optimizing for {vibe}...",
                "metrics": metrics,
                "social_stats": {
                    "ctr": simulated_ctr,
                    "likes": simulated_likes,
                    "sentiment": rl_data.get("lv", 0.0)
                },
                "caption": caption_data
            }
            await manager.broadcast_update(batch_id, payload)
            print(f"📡 Pushed Iteration {total_iterations} to Frontend")

    await asyncio.sleep(2)
    await manager.broadcast_update(batch_id, {"type": "STATUS", "status": "DONE"})
    print("✅ Full 2-Phase Optimization Complete.")