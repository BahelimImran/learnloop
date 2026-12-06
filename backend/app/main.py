from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from .database import Base, engine
from .config import settings
from .routers import auth, classes, tests, admin
from .routers.auth import limiter

# Creates all tables if they do not exist yet.
# For production use, prefer Alembic migrations instead (see backend/README.md).
Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="LearnLoop API",
    description="Backend for LearnLoop - a teacher/student test assignment platform",
    version="1.0.0",
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(classes.router)
app.include_router(tests.router)
app.include_router(admin.router)


@app.get("/health")
def health_check():
    return {"status": "ok"}
