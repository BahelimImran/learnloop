# LearnLoop

A teacher/student test-assignment platform. Teachers create classes, create tests, and
assign a test to specific students (not the whole class). Students join a class with a
code, attempt assigned tests, and submit answers. Built to match every use case in
`LearnLoop Usecases.docx`, from signup through the full end-to-end story.

- **Backend:** FastAPI + SQLAlchemy + PostgreSQL, JWT access/refresh tokens, RBAC, rate
  limiting, audit logging.
- **Frontend:** React 18 (Vite), React Router, Axios with automatic token refresh.

## Use cases covered

| # | Use case | Where |
|---|---|---|
| 1 | User registration (signup) | `POST /auth/signup` |
| 2 | User login | `POST /auth/login` |
| 3 | Protected route access | `get_current_user` dependency on every private route |
| 4 | Forgot password | `POST /auth/forgot-password`, `POST /auth/reset-password` |
| 5 | Logout | `POST /auth/logout` (revokes refresh token) |
| 6 | Role-based access (RBAC) | `require_roles()` dependency |
| 7 | Get current user | `GET /auth/me` |
| 8 | Email verification | `POST /auth/verify-email` |
| 9 | Refresh token flow | `POST /auth/refresh` (rotates refresh tokens) |
| 10 | Rate limiting | `slowapi` limiter on `/auth/login` + account lockout after 5 failed attempts |
| 11 | Audit logging | `AuditLog` table, viewable at `GET /admin/audit-logs` |
| 12 | Admin control | `GET/PATCH /admin/users` |
| 13 | Create class (teacher) | `POST /teacher/class` |
| 14 | Join class (student) | `POST /student/join-class` |
| 15 | Create test (teacher) | `POST /test/create` |
| 16 | **Assign test** (core use case — targeted, not whole class) | `POST /test/assign` |
| 17 | Attempt test (student) | `GET /test/student/tests`, `GET /test/student/tests/{id}` |
| 18 | Submit test (student) | `POST /test/submit/{assignment_id}` |
| 19 | Track progress (teacher) | `GET /test/results` |
| 20 | Full end-to-end story | Exercised by the whole flow above, in order |

## Quick start (Docker)

```bash
docker compose up --build
```

This starts PostgreSQL on `5432` and the API on `http://localhost:8000`. Then run the
frontend separately (see below) — it's not containerized so you get fast local dev reload.

Create your first admin account once the backend is up:

```bash
docker compose exec backend python create_admin.py admin@learnloop.com StrongPass123
```

## Manual setup

### 1. PostgreSQL

Create a database and user matching `backend/.env.example`, or point `DATABASE_URL` at
your own instance.

```sql
CREATE USER learnloop_user WITH PASSWORD 'learnloop_pass';
CREATE DATABASE learnloop_db OWNER learnloop_user;
```

### 2. Backend

```bash
cd backend
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # edit values as needed
uvicorn app.main:app --reload   # http://localhost:8000
```

Tables are created automatically on startup. Create an admin user:

```bash
python create_admin.py admin@learnloop.com StrongPass123
```

Interactive API docs: `http://localhost:8000/docs`.

### 3. Frontend

```bash
cd frontend
npm install
cp .env.example .env.local      # point at your API if not localhost:8000
npm run dev                     # http://localhost:5173
```

## Notes on production hardening

This is a complete, working reference implementation of every use case in the document,
sized for learning and small deployments. If you take it further:

- **Email delivery:** signup/verification/reset currently return tokens directly in the
  API response instead of emailing them (no SMTP provider wired up). Swap in
  SendGrid/SES and email the link instead of returning it.
- **Migrations:** tables are created with `Base.metadata.create_all`. Move to Alembic
  migrations before you have real data to protect.
- **Redis:** the doc's architecture notes mention Redis for session cache and token
  blacklist — the refresh-token table in Postgres already gives you revocation; add Redis
  if you need sub-millisecond session lookups at scale.
- **Queue (Kafka/Redis Streams):** for async submission evaluation or email sending at
  volume, put those steps on a queue rather than doing them inline.
- **API Gateway:** in front of this service for routing/rate limiting across multiple
  microservices, if you split Auth/User/Test/Submission into separate services as the
  doc's "Microservices Separation" table suggests.
