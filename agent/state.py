"""
状态关联：用 session_id 串起多轮对话，用 trace_id 把每次请求关联到可观测链路。

优先写 Redis（项目 conf/config.ini 已配置），连不上时降级到进程内存，
保证 demo 在无 Redis 环境也能跑。会话结束调用 close() 清理。
"""

import json
import time
import uuid


class SessionState:
    """会话状态存储：Redis 优先，内存兜底。"""

    def __init__(self, redis_client=None, ttl=1800, key_prefix="agent:session:"):
        self.redis = redis_client
        self.ttl = ttl
        self.key_prefix = key_prefix
        self._memory = {}

    def _key(self, session_id):
        return self.key_prefix + session_id

    def new_session(self, user_id=None):
        """创建一个新会话，返回含 session_id 的初始状态。"""
        session_id = uuid.uuid4().hex[:16]
        state = {
            "session_id": session_id,
            "user_id": user_id,
            "created_at": time.time(),
            "updated_at": time.time(),
            "turns": [],
        }
        self.save(session_id, state)
        return state

    def ensure(self, session_id, user_id=None):
        """有则用、无则建——把外部传入的 session_id 关联到内部状态。"""
        if not session_id:
            return self.new_session(user_id)
        state = self.load(session_id)
        if state is None:
            state = {
                "session_id": session_id,
                "user_id": user_id,
                "created_at": time.time(),
                "updated_at": time.time(),
                "turns": [],
            }
            self.save(session_id, state)
        return state

    def load(self, session_id):
        """读取会话；Redis 异常自动回退内存。"""
        if not session_id:
            return None
        raw = None
        if self.redis is not None:
            try:
                raw = self.redis.get(self._key(session_id))
            except Exception:
                raw = None
        if raw is None:
            raw = self._memory.get(session_id)
        if not raw:
            return None
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        try:
            return json.loads(raw)
        except (ValueError, TypeError):
            return None

    def save(self, session_id, state):
        """写回会话：同时写内存（快）与 Redis（跨进程/持久化）。"""
        state["updated_at"] = time.time()
        payload = json.dumps(state, ensure_ascii=False, default=str)
        self._memory[session_id] = payload
        if self.redis is not None:
            try:
                self.redis.setex(self._key(session_id), self.ttl, payload)
            except Exception:
                pass
        return state

    def append_turn(self, session_id, turn):
        """追加一轮问答，并做长度上限裁剪（防止上下文无限膨胀）。"""
        state = self.ensure(session_id)
        turns = state.setdefault("turns", [])
        turns.append(turn)
        if len(turns) > 20:
            del turns[:-20]
        return self.save(session_id, state)

    def link_trace(self, session_id, trace_id, sql=""):
        """把本轮 trace_id 关联到会话，便于按会话回溯链路。"""
        state = self.ensure(session_id)
        state["last_trace_id"] = trace_id
        if sql:
            state["last_sql"] = sql
        return self.save(session_id, state)

    def close(self, session_id):
        """结束会话，清理状态（对应 main.py 里的 end_session）。"""
        self._memory.pop(session_id, None)
        if self.redis is not None:
            try:
                self.redis.delete(self._key(session_id))
            except Exception:
                pass


def build_redis_client(config):
    """按配置创建 Redis 客户端；缺依赖或连不上返回 None。"""
    try:
        import redis
        client = redis.Redis(
            host=config.get("host", "localhost"),
            port=int(config.get("port", 6379)),
            password=config.get("password") or None,
            db=int(config.get("dbname", 0) or 0),
            decode_responses=True,
            socket_connect_timeout=1,
        )
        client.ping()
        return client
    except Exception:
        return None
