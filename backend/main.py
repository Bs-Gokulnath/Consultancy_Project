from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from dotenv import load_dotenv

load_dotenv()

from app.db import connect_db

# ─── Connect to MongoDB on startup ───────────────────────────────────────────
connect_db()

from app.routers import auth, admin, cp, analytics, logs, chat

# ─── App ─────────────────────────────────────────────────────────────────────
app = FastAPI(title="Zeon One API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ─── Routers ─────────────────────────────────────────────────────────────────
app.include_router(auth.router)
app.include_router(admin.router)
app.include_router(cp.router)
app.include_router(analytics.router)
app.include_router(logs.router)
app.include_router(chat.router)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    return JSONResponse(
        status_code=500,
        content={"detail": str(exc)},
        headers={"Access-Control-Allow-Origin": "*"},
    )


@app.get("/")
async def root():
    return {"message": "Zeon One API is running"}


@app.get("/health")
async def health():
    return {"status": "healthy"}
