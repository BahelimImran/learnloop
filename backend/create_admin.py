"""
One-off helper to create the first admin account.
Run from the backend/ folder with the virtualenv active:

    python create_admin.py admin@example.com StrongPass123

The tables must already exist: run `alembic upgrade head` (from backend/) first.
This script no longer creates the schema.
"""
import sys

from app.database import SessionLocal
from app import models, security


def main():
    if len(sys.argv) != 3:
        print("Usage: python create_admin.py <email> <password>")
        sys.exit(1)

    email, password = sys.argv[1], sys.argv[2]
    db = SessionLocal()
    try:
        existing = db.query(models.User).filter(models.User.email == email).first()
        if existing:
            existing.role = models.RoleEnum.admin
            existing.is_verified = True
            existing.is_active = True
            db.commit()
            print(f"Existing user {email} promoted to admin.")
            return

        user = models.User(
            email=email,
            hashed_password=security.hash_password(password),
            role=models.RoleEnum.admin,
            is_verified=True,
            is_active=True,
        )
        db.add(user)
        db.commit()
        print(f"Admin user {email} created.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
