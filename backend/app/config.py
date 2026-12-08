from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "postgresql://learnloop_user:learnloop_pass@localhost:5432/learnloop_db"
    secret_key: str = "dev-secret-change-me"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7
    frontend_origin: str = "http://localhost:5173"
    login_rate_limit: str = "5/10minutes"
    # Use case 6: WhatsApp number shown to pending teachers (GET /auth/approval-contact).
    # Empty = the waiting page shows without a number.
    admin_whatsapp: str = ""

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


settings = Settings()
