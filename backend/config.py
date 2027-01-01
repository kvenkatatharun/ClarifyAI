import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env", override=False)


class ConfigError(RuntimeError):
    """Raised when required server configuration is missing."""


class Config:
    SUPABASE_URL: str = os.getenv("SUPABASE_URL", "").strip()
    SUPABASE_PUBLISHABLE_KEY: str = (
        os.getenv("SUPABASE_PUBLISHABLE_KEY") or os.getenv("SUPABASE_ANON_KEY") or ""
    ).strip()
    SUPABASE_SERVICE_ROLE_KEY: str = (
        os.getenv("SUPABASE_SERVICE_ROLE_KEY") or os.getenv("SUPABASE_SECRET_KEY") or ""
    ).strip()

    # Resend Email Configuration
    RESEND_API_KEY: str = os.getenv("RESEND_API_KEY", "").strip()
    EMAIL_FROM: str = os.getenv(
    "EMAIL_FROM",
    "ClarifyAI <onboarding@resend.dev>"
    ).strip()

    # RESEND_API_KEY: str = os.getenv("RESEND_API_KEY", "").strip()
    # EMAIL_FROM: str = os.getenv("EMAIL_FROM", "").strip()

    FRONTEND_URL: str = os.getenv("FRONTEND_URL", "http://localhost:5173").strip().rstrip("/")
    CORS_ORIGINS: str = os.getenv("CORS_ORIGINS", "").strip()
    TIMEZONE: str = "Asia/Kolkata"

    OTP_EXPIRY_SECONDS: int = int(os.getenv("OTP_EXPIRY_SECONDS", "300"))
    OTP_MAX_ATTEMPTS: int = int(os.getenv("OTP_MAX_ATTEMPTS", "5"))
    OTP_RESEND_COOLDOWN_SECONDS: int = int(os.getenv("OTP_RESEND_COOLDOWN_SECONDS", "30"))

    # Phase 5 AI Provider Configuration (never expose or log AI_API_KEY)
    AI_PROVIDER: str = os.getenv("AI_PROVIDER", "").strip().lower()
    AI_API_KEY: str = (
        os.getenv("AI_API_KEY") or os.getenv("GEMINI_API_KEY") or ""
    ).strip()
    AI_MODEL: str = (
        os.getenv("AI_MODEL") or os.getenv("GEMINI_MODEL") or ""
    ).strip()
    AI_TIMEOUT_SECONDS: int = int(os.getenv("AI_TIMEOUT_SECONDS", "180"))
    AI_THINKING_BUDGET: int = int(os.getenv("AI_THINKING_BUDGET", "512"))

    HOST: str = os.getenv("HOST", "127.0.0.1").strip() or "127.0.0.1"
    PORT: int = int(os.getenv("PORT", "5000"))
    DEBUG: bool = os.getenv("FLASK_DEBUG", "false").lower() == "true"

    @classmethod
    def allowed_cors_origins(cls) -> list[str]:
        origins: list[str] = []
        for candidate in [cls.FRONTEND_URL, *cls.CORS_ORIGINS.split(",")]:
            cleaned = candidate.strip().rstrip("/")
            if cleaned and cleaned != "*" and cleaned not in origins:
                origins.append(cleaned)
        return origins or ["http://localhost:5173"]

    @classmethod
    def missing_keys(cls) -> list[str]:
        required = {
            "SUPABASE_URL": cls.SUPABASE_URL,
            "SUPABASE_PUBLISHABLE_KEY": cls.SUPABASE_PUBLISHABLE_KEY,
            "SUPABASE_SERVICE_ROLE_KEY": cls.SUPABASE_SERVICE_ROLE_KEY,
            "RESEND_API_KEY": cls.RESEND_API_KEY,
            "EMAIL_FROM": cls.EMAIL_FROM,
        }
        return [key for key, value in required.items() if not value]

    @classmethod
    def ai_configured(cls) -> bool:
        return cls.AI_PROVIDER == "gemini" and bool(cls.AI_API_KEY) and bool(cls.AI_MODEL)

    @classmethod
    def ai_status_summary(cls) -> dict:
        configured = cls.ai_configured()
        return {
            "configured": configured,
            "provider": cls.AI_PROVIDER or None,
            "model": cls.AI_MODEL or None,
            "status": "Ready" if configured else "Unconfigured",
            "message": (
                f"Gemini AI active ({cls.AI_MODEL})"
                if configured
                else "AI provider is not configured on the backend."
            ),
        }

    @classmethod
    def validate_admin_ready(cls) -> None:
        missing = cls.missing_keys()
        if missing:
            raise ConfigError(
                f"Missing required backend environment variables: {', '.join(missing)}"
            )
