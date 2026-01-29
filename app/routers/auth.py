
from fastapi import APIRouter, HTTPException, status, Depends
from fastapi.security import OAuth2PasswordRequestForm
from app.schemas.auth import UserCreate, UserLogin, Token, UserResponse
from app.services.history_service import history_manager
from app.services.auth_service import get_password_hash, verify_password, create_access_token
import uuid

router = APIRouter()

@router.post("/register", response_model=UserResponse)
async def register(user: UserCreate):
    # Check if user exists
    existing = history_manager.get_user_by_email(user.email)
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered"
        )
    
    # Create user
    user_id = str(uuid.uuid4())
    hashed_pw = get_password_hash(user.password)
    
    user_dict = {
        "id": user_id,
        "email": user.email,
        "hashed_password": hashed_pw,
        "full_name": user.full_name
    }
    
    success = history_manager.create_user(user_dict)
    if not success:
        raise HTTPException(status_code=500, detail="Failed to create user")
        
    return UserResponse(
        id=user_id,
        email=user.email,
        full_name=user.full_name,
        is_active=True
    )

@router.post("/login", response_model=Token)
async def login(user_data: UserLogin):
    user = history_manager.get_user_by_email(user_data.email)
    if not user or not verify_password(user_data.password, user['hashed_password']):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    access_token = create_access_token(
        data={"sub": user['email'], "id": user['id']}
    )
    return {
        "access_token": access_token, 
        "token_type": "bearer",
        "user_id": user['id'],
        "full_name": user['full_name']
    }

from typing import Annotated

# Swagger UI support
@router.post("/token", response_model=Token)
async def login_form(form_data: Annotated[OAuth2PasswordRequestForm, Depends()]):
    user = history_manager.get_user_by_email(form_data.username) # OAuth2 uses username field
    if not user or not verify_password(form_data.password, user['hashed_password']):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    access_token = create_access_token(
        data={"sub": user['email'], "id": user['id']}
    )
    return {
        "access_token": access_token, 
        "token_type": "bearer",
        "user_id": user['id'],
        "full_name": user['full_name']
    }
