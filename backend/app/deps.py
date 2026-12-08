from fastapi import Depends, HTTPException, status, Request
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from .database import get_db
from .security import decode_access_token
from .models import User, AuditLog, RoleEnum

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login", auto_error=False)


def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Use case 3: Protected route access -> validates JWT, returns 401 if invalid."""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if token is None:
        raise credentials_exception

    payload = decode_access_token(token)
    if payload is None:
        raise credentials_exception

    user_id = payload.get("sub")
    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise credentials_exception
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account disabled")
    return user


def require_roles(*roles: RoleEnum):
    """Use case 6: Role-based access control (RBAC).

    Use case 6 (S-012, ADR-006): a route that allows `teacher` means an *approved* teacher.
    A pending teacher gets 403 before the handler reads any row. Routes that must accept
    pending teachers too use get_current_user and check the role themselves.
    """

    def checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requires one of roles: {', '.join(r.value for r in roles)}",
            )
        if RoleEnum.teacher in roles and current_user.pending_approval:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Teacher account awaiting approval",
            )
        return current_user

    return checker


def log_action(db: Session, request: Request, action: str, email: str = None, detail: str = None):
    """Use case 11: Audit logging."""
    entry = AuditLog(
        user_email=email,
        action=action,
        ip_address=request.client.host if request and request.client else None,
        detail=detail,
    )
    db.add(entry)
    db.commit()
