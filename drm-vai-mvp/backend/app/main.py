from fastapi import FastAPI, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from .config import CORS_ORIGINS, get_configured_models
from .auth import require_user
from .schemas import ChatRequest, ChatResponse, ModelsResponse
from .providers import generate

app = FastAPI(title="DRM VAI API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.get("/health")
async def health():
    return {"status": "ok", "service": "drm-vai-api"}


@app.get("/api/models", response_model=ModelsResponse)
async def list_models(user: dict = Depends(require_user)):
    return ModelsResponse(models=get_configured_models())


@app.post("/api/chat", response_model=ChatResponse)
async def chat(payload: ChatRequest, user: dict = Depends(require_user)):
    if not payload.messages or payload.messages[-1].role != "user":
        raise HTTPException(status_code=400, detail="The latest message must be from the user.")
    if sum(len(m.content) for m in payload.messages) > 50000:
        raise HTTPException(status_code=413, detail="Conversation context is too large.")
    try:
        provider, model = payload.model.split(":", 1)
    except ValueError:
        raise HTTPException(status_code=400, detail="Choose a provider and model.")
    provider = provider.strip().lower()
    model = model.strip()
    if not provider or not model:
        raise HTTPException(status_code=400, detail="Choose a provider and model.")
    answer = await generate(provider, model, [m.model_dump() for m in payload.messages])
    return ChatResponse(answer=answer, provider=provider, model=model)
