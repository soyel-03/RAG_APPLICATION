from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.database.repository import UserRepository
from app.schemas.auth import AuthResponse, UserLoginRequest, UserOut, UserRegisterRequest
from app.services.auth_service import (
    AuthContext,
    create_access_token,
    get_current_user,
    hash_password,
    validate_email_format,
    verify_password,
)
from app.utils.logging import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/api/auth", tags=["Authentication"])


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register(payload: UserRegisterRequest, db: Session = Depends(get_db)):
    try:
        email = validate_email_format(payload.email)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    repo = UserRepository(db)
    try:
        if repo.get_by_email(email):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email already exists.",
            )

        hashed = hash_password(payload.password)
        user, workspace = repo.create_user_with_workspace(
            email=email,
            full_name=payload.full_name,
            hashed_password=hashed,
        )
    except HTTPException:
        raise
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        ) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        logger.error("Database error during registration: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database error while creating account. Please try again.",
        ) from exc

    token = create_access_token(user.id, workspace.id)
    return AuthResponse(
        access_token=token,
        user=UserOut(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            workspace_id=workspace.id,
            created_at=user.created_at,
        ),
    )


@router.post("/login", response_model=AuthResponse)
def login(payload: UserLoginRequest, db: Session = Depends(get_db)):
    try:
        email = validate_email_format(payload.email)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    repo = UserRepository(db)
    try:
        user = repo.get_by_email(email)
    except SQLAlchemyError as exc:
        logger.error("Database error during login: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service temporarily unavailable. Please try again.",
        ) from exc

    if not user or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is disabled.",
        )

    workspace = repo.get_primary_workspace(user.id)
    if not workspace:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Workspace not found for user.",
        )

    token = create_access_token(user.id, workspace.id)
    return AuthResponse(
        access_token=token,
        user=UserOut(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            workspace_id=workspace.id,
            created_at=user.created_at,
        ),
    )


@router.get("/me", response_model=UserOut)
def get_me(current_user: AuthContext = Depends(get_current_user), db: Session = Depends(get_db)):
    repo = UserRepository(db)
    user = repo.get_by_id(current_user.user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    return UserOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        workspace_id=current_user.workspace_id,
        created_at=user.created_at,
    )
