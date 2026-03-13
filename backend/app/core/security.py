import random
import os
from datetime import datetime, timedelta
from jose import JWTError, jwt
from dotenv import load_dotenv

load_dotenv()

JWT_SECRET = os.getenv("JWT_SECRET", "zeonautosupersecret")
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_DAYS = int(os.getenv("JWT_EXPIRE_DAYS", "7"))

# In-memory OTP store: { email: { otp, expiry } }
_otp_store: dict = {}


def generate_otp() -> str:
    return str(random.randint(100000, 999999))


def store_otp(email: str, otp: str, expiry_minutes: int = 10):
    _otp_store[email] = {
        "otp": otp,
        "expiry": datetime.utcnow() + timedelta(minutes=expiry_minutes),
    }


def verify_otp(email: str, otp: str) -> dict:
    record = _otp_store.get(email)
    if not record:
        return {"valid": False, "message": "No OTP found for this email"}
    if datetime.utcnow() > record["expiry"]:
        _otp_store.pop(email, None)
        return {"valid": False, "message": "OTP has expired"}
    if record["otp"] != otp:
        return {"valid": False, "message": "Invalid OTP"}
    _otp_store.pop(email, None)
    return {"valid": True}


def create_token(payload: dict) -> str:
    data = payload.copy()
    data["exp"] = datetime.utcnow() + timedelta(days=JWT_EXPIRE_DAYS)
    return jwt.encode(data, JWT_SECRET, algorithm=JWT_ALGORITHM)


def decode_token(token: str) -> dict:
    return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
