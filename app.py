import uvicorn
from fastapi import FastAPI
from pydantic import BaseModel
import tesco_agent

app = FastAPI()


class MessageRequest(BaseModel):
    user_id: str
    message: str


class IntentRequest(BaseModel):
    message: str


@app.post("/message")
async def message(req: MessageRequest):
    reply = await tesco_agent.handle_tesco_message(req.user_id, req.message)
    return {"reply": reply}


@app.post("/intent")
async def intent(req: IntentRequest):
    is_food = tesco_agent.is_food_intent(req.message)
    return {"is_food": is_food}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8090)
