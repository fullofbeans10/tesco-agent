import os
import uvicorn
from fastapi import FastAPI, Request, HTTPException
from pydantic import BaseModel
import tesco_agent
import tesco_browser
import yolanda

TESCO_API_KEY = os.environ.get("TESCO_API_KEY", "")

app = FastAPI()


@app.middleware("http")
async def api_key_auth(request: Request, call_next):
    if TESCO_API_KEY and request.url.path != "/health":
        auth_header = request.headers.get("Authorization", "")
        if auth_header != f"Bearer {TESCO_API_KEY}":
            raise HTTPException(status_code=401, detail="Invalid or missing API key")
    return await call_next(request)


class MessageRequest(BaseModel):
    user_id: str
    message: str


class IntentRequest(BaseModel):
    message: str


class CredentialsRequest(BaseModel):
    user_id: str
    email: str
    password: str


class DietPlanRequest(BaseModel):
    user_id: str
    calories_per_day: float | None = None
    protein_target_g: float | None = None
    carbs_target_g: float | None = None
    fat_target_g: float | None = None
    saturated_fat_max_g: float | None = None
    sodium_max_mg: float | None = None
    fibre_target_g: float | None = None


@app.post("/message")
async def message(req: MessageRequest):
    reply = await tesco_agent.handle_tesco_message(req.user_id, req.message)
    return {"reply": reply}


@app.post("/intent")
async def intent(req: IntentRequest):
    is_food = tesco_agent.is_food_intent(req.message)
    return {"is_food": is_food}


@app.post("/credentials")
async def save_creds(req: CredentialsRequest):
    yolanda.save_credentials(req.user_id, req.email, req.password)
    return {"ok": True}


@app.get("/credentials/{user_id}")
async def get_creds(user_id: str):
    creds = yolanda.get_credentials(user_id)
    if not creds:
        return {"email": None, "password": None}
    return {"email": creds["email"], "password": creds.get("password", "")}


@app.post("/diet-plan")
async def save_diet(req: DietPlanRequest):
    plan = {k: v for k, v in req.dict().items() if k != "user_id" and v is not None}
    yolanda.save_diet_plan(req.user_id, plan)
    return {"ok": True}


@app.get("/diet-plan/{user_id}")
async def get_diet(user_id: str):
    plan = yolanda.get_diet_plan(user_id)
    return plan


@app.get("/session/{user_id}")
async def get_session(user_id: str):
    session = yolanda.get_session(user_id)
    return session


@app.delete("/session/{user_id}")
async def clear_session(user_id: str):
    await tesco_browser.close_context(user_id)
    yolanda.clear_session(user_id)
    return {"ok": True}


@app.get("/health")
async def health():
    return {"status": "ok"}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8090)
