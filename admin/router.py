from fastapi import APIRouter

router = APIRouter(
    prefix="/api/v1/admin",
    tags=["admin"],
    # dependencies=[Depends(get_current_admin)],
)