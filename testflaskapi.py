import uvicorn
from fastapi import FastAPI
from Chat.router import router as chat_route
from admin.router import router as admin_route

# 1、定义一个后端应用
from models.auth import Token

app = FastAPI(title="Text-to-SQL Agent API", version="2.0.0")

# 绑定用户模块路由
app.include_router(admin_route)

# 绑定对话模块路由
app.include_router(chat_route)


# 2、在这个应用上创建一个根目录路由,绑定在函数 hello_world()
@app.get('/')
def hello_world():
    """
    根目录路由返回 信息
    :return:
    """
    return "Hello, world!"


@app.post("/api/v1/auth/login", response_model=Token)
async def login(UserLogin, Session = Depends(get_db)):
    """用户登录并返回 JWT"""
    user = db.query(User).filter(User.username == user_in.username).first()
    if not user or user.is_deleted or not verify_password(user_in.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户名或密码错误",
            headers={"WWW-Authenticate": "Bearer"},
        )


if __name__ == '__main__':

    # 3、启动后端应用
    # 3.1、reload=True 报错会在前端显示原因，方便开发调试 且模式必须传 "模块名:app" 导入字符串，不能传 app 对象本身
    uvicorn.run("testflaskapi:app", host="0.0.0.0", port=8000, reload=True)
    # 3.2、生产不使用参数 reload 可以直接传入对象名称
    # uvicorn.run(app, host="0.0.0.0", port=8000)
