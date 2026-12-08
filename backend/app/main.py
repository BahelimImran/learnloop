import json

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from .config import settings
from .routers import auth, classes, tests, admin, questions
from .routers.auth import limiter

# The schema comes from Alembic migrations, not from this app: run
# `alembic upgrade head` from backend/ before starting uvicorn (the Docker image
# does this in its CMD). Importing the app never touches the database.

app = FastAPI(
    title="LearnLoop API",
    description="Backend for LearnLoop - a teacher/student test assignment platform",
    version="1.0.0",
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)


# KNOWN_ISSUES #27: a 422 echoes the bad input back. FastAPI's default handler writes
# UTF-8, which can't hold a lone surrogate (e.g. "\ud800" sent as a JSON escape), so the
# error response itself crashed with a 500. Same body as the default, ASCII-escaped.
class AsciiJSONResponse(JSONResponse):
    def render(self, content) -> bytes:
        return json.dumps(content, ensure_ascii=True, allow_nan=False, separators=(",", ":")).encode("ascii")


# KNOWN_ISSUES #37: never send the submitted value back. A model-level validator puts the
# whole request body in "input", which can include a password. Each error keeps type, loc,
# msg (and ctx), which is all the frontend reads.
@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    errors = [{k: v for k, v in err.items() if k != "input"} for err in exc.errors()]
    return AsciiJSONResponse(status_code=422, content={"detail": jsonable_encoder(errors)})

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
app.include_router(questions.router)


@app.get("/health")
def health_check():
    return {"status": "ok"}
