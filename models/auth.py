from typing import Optional
from pydantic import BaseModel


# token模板
class Token(BaseModel):
    access_token: str
    token_type: str
    username: Optional[str] = None
    user_id: Optional[int] = None
    is_admin: bool = False