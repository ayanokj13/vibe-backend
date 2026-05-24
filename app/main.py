import os
import json
import hashlib # NEW: For secure password hashing
from fastapi import FastAPI, BackgroundTasks, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from supabase import create_client
from dotenv import load_dotenv

from app.mock_data import IMAGE_CACHE, FALLBACK_IMAGES
from app.llm import generate_ad_captions
from app.simulation import run_live_simulation

load_dotenv()

app = FastAPI(title="Vibe SaaS Master Gateway")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory="static"), name="static")
supabase = create_client(os.getenv("SUPABASE_URL"), os.getenv("SUPABASE_KEY"))

# --- AUTHENTICATION MODULE ---
def hash_password(password: str) -> str:
    """Hashes a password using SHA-256 for secure DB storage."""
    return hashlib.sha256(password.encode()).hexdigest()

class RegisterPayload(BaseModel):
    email: str
    password: str
    full_name: str
    role: str = "tester" # Default role, can be "full_access"

class LoginPayload(BaseModel):
    email: str
    password: str

@app.post("/api/auth/register")
async def register_user(payload: RegisterPayload):
    try:
        hashed_pw = hash_password(payload.password)
        user_data = {
            "email": payload.email.lower(),
            "password_hash": hashed_pw,
            "full_name": payload.full_name,
            "role": payload.role
        }
        res = supabase.table("users").insert(user_data).execute()
        return {"status": "Success", "user": res.data[0]}
    except Exception as e:
        return {"status": "Error", "message": "Email might already exist. " + str(e)}

@app.post("/api/auth/login")
async def login_user(payload: LoginPayload):
    try:
        hashed_pw = hash_password(payload.password)
        res = supabase.table("users").select("*").eq("email", payload.email.lower()).execute()
        
        if not res.data:
            return {"status": "Error", "message": "User not found."}
            
        user = res.data[0]
        if user["password_hash"] != hashed_pw:
            return {"status": "Error", "message": "Incorrect password."}
        
        return {
            "status": "Success", 
            "user_id": user["id"], 
            "email": user["email"], 
            "role": user["role"],
            "full_name": user["full_name"]
        }
    except Exception as e:
        return {"status": "Error", "message": str(e)}


# --- CORE CAMPAIGN MODULE ---
class CampaignPayload(BaseModel):
    campaignName: str
    objective: str
    brandName: str
    productName: str
    highlights: str
    audience: str
    vibe: str
    user_id: int | None = None  # NEW: Links campaign to the logged-in user

class ConnectionManager:
    def __init__(self):
        self.active_connections: dict[int, list[WebSocket]] = {}

    async def connect(self, batch_id: int, websocket: WebSocket):
        await websocket.accept()
        if batch_id not in self.active_connections:
            self.active_connections[batch_id] = []
        self.active_connections[batch_id].append(websocket)

    def disconnect(self, batch_id: int, websocket: WebSocket):
        if batch_id in self.active_connections:
            self.active_connections[batch_id].remove(websocket)

    async def broadcast_update(self, batch_id: int, message: dict):
        if batch_id in self.active_connections:
            for connection in self.active_connections[batch_id]:
                try:
                    await connection.send_json(message)
                except Exception:
                    pass

manager = ConnectionManager()

# --- STEP 1: GENERATE BASELINES ---
@app.post("/api/campaigns/generate")
async def generate_campaign(payload: CampaignPayload):
    try:
        # 1. Register Campaign & Link to User
        input_data_row = {
            "campaign_name": payload.campaignName,
            "campaign_objectives": payload.objective,
            "brand_name": payload.brandName,
            "product_name": payload.productName,
            "product_highlights": payload.highlights,
            "target_audience": payload.audience,
            "vibe": payload.vibe,
            "user_id": payload.user_id # <--- Saved to Database
        }
        input_res = supabase.table("input_data").insert(input_data_row).execute()
        new_batch_id = input_res.data[0]['batch_id']

        # 2. Get Captions & Images
        captions = generate_ad_captions(payload.brandName, payload.productName, payload.highlights, payload.vibe)
        image_urls = IMAGE_CACHE.get(payload.productName, FALLBACK_IMAGES)

        # 3. Save Traces & Prepare Frontend Response
        variants_for_frontend = []
        for i in range(3):
            cap_data = captions[i] if i < len(captions) else captions[0]
            img_path = "/" + image_urls[i]
           
            gen_payload = {
                "batch_id": new_batch_id,
                "varient_no": i + 1,
                "prompt": f"Demo Phase {i+1}",
                "img_url": img_path,
                "caption_set": json.dumps(cap_data)
            }
            gen_res = supabase.table("generator_output").insert(gen_payload).execute()
            new_trace_id = gen_res.data[0]['trace_id']
           
            supabase.table("user_feedback").insert({"trace_id": new_trace_id, "reactions": {}, "comments": []}).execute()
            supabase.table("ad_feedback_scores").insert({"trace_id": new_trace_id, "ppo_clip_score": 0.0}).execute()
           
            variants_for_frontend.append({
                "trace_id": new_trace_id,
                "img_url": img_path,
                "caption": cap_data
            })

        return {"status": "Success", "batch_id": new_batch_id, "variants": variants_for_frontend}
    except Exception as e:
        return {"status": "Error", "message": str(e)}

class RegeneratePayload(BaseModel):
    batch_id: int

@app.post("/api/campaigns/regenerate-captions")
async def regenerate_captions(payload: RegeneratePayload):
    try:
        in_res = supabase.table("input_data").select("*").eq("batch_id", payload.batch_id).execute()
        data = in_res.data[0]
        new_captions = generate_ad_captions(data["brand_name"], data["product_name"], data["product_highlights"], data["vibe"])
        gen_res = supabase.table("generator_output").select("trace_id").eq("batch_id", payload.batch_id).order("varient_no").execute()
       
        updated_captions = []
        for i, row in enumerate(gen_res.data):
            cap_data = new_captions[i] if i < len(new_captions) else new_captions[0]
            supabase.table("generator_output").update({"caption_set": json.dumps(cap_data)}).eq("trace_id", row["trace_id"]).execute()
            updated_captions.append(cap_data)
           
        return {"status": "Success", "new_captions": updated_captions}
    except Exception as e:
        return {"status": "Error", "message": str(e)}

# --- STEP 2: START RL OPTIMIZATION ---
@app.post("/api/campaigns/optimize/{batch_id}")
async def optimize_campaign(batch_id: int, background_tasks: BackgroundTasks):
    try:
        in_res = supabase.table("input_data").select("vibe").eq("batch_id", batch_id).execute()
        vibe = in_res.data[0]["vibe"]
        gen_res = supabase.table("generator_output").select("*").eq("batch_id", batch_id).order("varient_no").execute()
        trace_ids = [row["trace_id"] for row in gen_res.data]
        image_urls = [row["img_url"].lstrip("/") for row in gen_res.data]
        captions = [json.loads(row["caption_set"]) for row in gen_res.data]
       
        background_tasks.add_task(run_live_simulation, batch_id, vibe, trace_ids, image_urls, captions, supabase, manager)
        return {"status": "Success"}
    except Exception as e:
        return {"status": "Error", "message": str(e)}

@app.websocket("/ws/evolution/{batch_id}")
async def websocket_evolution_endpoint(websocket: WebSocket, batch_id: int):
    await manager.connect(batch_id, websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(batch_id, websocket)