import asyncio
import configparser
import json
import os
import re

import pymysql

from Utils.LoggerUtils import logger


"""
    对话历史缓存层：Redis 热缓存 + MySQL 持久化
    读（Cache-Aside）：Redis 命中直接返回；miss 查 MySQL，查到后回填 Redis。
    写（Write-Behind）：Redis 同步写（快）；MySQL 由后台任务异步落库，不阻塞主流程。

    所有同步 IO（Redis / pymysql）都通过 asyncio.to_thread 隔离，不堵事件循环。
    函数签名不带类型注解。
"""


def load_mysql_conf(config_path=None):
    """从 conf/config.ini 的 [mysql] 段读连接配置，值去掉可能的引号。"""
    if config_path is None:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        config_path = os.path.join(root, "conf", "config.ini")
    cf = configparser.ConfigParser()
    cf.read(config_path, encoding="utf-8")
    if not cf.has_section("mysql"):
        raise RuntimeError("config.ini 缺少 [mysql] 段：" + config_path)

    def clean(value):
        return (value or "").strip().strip('"').strip("'")

    return {
        "host": clean(cf.get("mysql", "host", fallback="localhost")),
        "port": int(clean(cf.get("mysql", "port", fallback="3306")) or 3306),
        "user": clean(cf.get("mysql", "user", fallback="")),
        "password": clean(cf.get("mysql", "password", fallback="")),
        "database": clean(cf.get("mysql", "dbname", fallback="")),
        "charset": "utf8mb4",
    }


def loads_safe(value, default=None):
    """容错解析 JSON 字符串/bytes/空值/脏数据，失败回落 default。"""
    if default is None:
        default = []
    if value is None:
        return default
    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="replace")
    if not isinstance(value, str) or not value.strip():
        return default
    try:
        return json.loads(value)
    except (ValueError, TypeError):
        return default


class CacheStore:

    """
    session_id 作为会话标识：
      - Redis key  = redis_client 的前缀 + session_id（沿用现有 RedisClient._key）
      - MySQL 主键 = session_id
    因此换会话只需换 session_id，无需改动表结构。
    """

    def __init__(self, redis_client, mysql_conf, table="chat_history", ttl=3600):
        # 表名只允许字母数字下划线，防 SQL 注入（表名不能参数化）
        if not re.fullmatch(r"[A-Za-z0-9_]+", table):
            raise ValueError("非法表名：" + table)
        self.redis = redis_client
        self.mysql_conf = mysql_conf
        self.table = table
        self.ttl = ttl
        self._bg_tasks = set()          # 跟踪后台落库任务，防止被 GC 提前回收
        self._write_locks = {}          # session_id -> asyncio.Lock，保证同会话落库按顺序，防旧数据覆盖新数据

    # ---------- MySQL 同步底层（由 to_thread 调用） ----------
    def _connect(self):
        return pymysql.connect(**self.mysql_conf, autocommit=False)

    def _mysql_load(self, session_id):
        """从 MySQL 读取会话历史，返回消息列表；表不存在/无记录返回 []。"""
        conn = self._connect()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT messages FROM " + self.table + " WHERE session_id = %s",
                    (session_id,),
                )
                row = cur.fetchone()
            if not row:
                return []
            return loads_safe(row[0], [])
        finally:
            conn.close()

    def _mysql_upsert(self, session_id, payload):
        """写入或更新会话历史。"""
        conn = self._connect()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO " + self.table + " (session_id, messages) VALUES (%s, %s) "
                    "ON DUPLICATE KEY UPDATE messages = VALUES(messages), updated_at = NOW()",
                    (session_id, payload),
                )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    # ---------- 异步公开接口 ----------
    async def get(self, session_id):
        """
        读历史：Redis 命中直接返回；miss 查 MySQL，查到后回填 Redis（带 TTL）。
        任何异常都降级为空历史，绝不让存储故障打断主流程。
        """
        # 1) Redis 热路径
        try:
            raw = await asyncio.to_thread(self.redis.get, session_id)
        except Exception as exc:
            logger.warning("Redis 读取失败，回落 MySQL：" + str(exc))
            raw = None
        if raw:
            messages = loads_safe(raw, [])
            if isinstance(messages, list):
                return messages

        # 2) MySQL 冷路径
        try:
            messages = await asyncio.to_thread(self._mysql_load, session_id)
        except Exception as exc:
            logger.error("MySQL 读取失败：" + str(exc))
            return []

        if not isinstance(messages, list):
            messages = []

        # 3) 回填 Redis，缩短下次读取路径
        if messages:
            payload = json.dumps(messages, ensure_ascii=False)
            try:
                await asyncio.to_thread(self.redis.setex, session_id, self.ttl, payload)
            except Exception as exc:
                logger.warning("MySQL 数据回填 Redis 失败：" + str(exc))
        return messages

    async def set(self, session_id, messages, ttl=None):
        """
        写历史：Redis 同步写（主流程只需等这一步）；MySQL 交给后台任务异步落库。
        """
        payload = json.dumps(messages, ensure_ascii=False)
        expire = self.ttl if ttl is None else ttl

        # 1) Redis 同步写 —— 快，主流程 await 这里即可
        await asyncio.to_thread(self.redis.setex, session_id, expire, payload)

        # 2) MySQL 后台异步写 —— 不 await 锁本身，主流程立即继续；
        #    但同一 session 的多个落库任务会在内部排队，保证旧数据不会覆盖新数据。
        lock = self._write_locks.setdefault(session_id, asyncio.Lock())
        task = asyncio.create_task(self._persist_async(session_id, payload, lock))
        self._bg_tasks.add(task)
        task.add_done_callback(self._bg_tasks.discard)

    async def _persist_async(self, session_id, payload, lock):
        """后台落库：失败只记日志，不影响主流程，也不重试（避免任务堆积）。"""
        # 同会话串行：后创建的任务等待前一个完成，保证 MySQL 最终是新数据
        async with lock:
            try:
                await asyncio.to_thread(self._mysql_upsert, session_id, payload)
                logger.info("对话历史已异步落库 session=" + session_id)
            except Exception as exc:
                logger.error("对话历史异步落库失败 session=" + session_id + "：" + str(exc))

    async def flush(self):
        """等待所有后台落库任务完成——在程序退出前调用，避免数据丢失。"""
        if self._bg_tasks:
            await asyncio.gather(*list(self._bg_tasks), return_exceptions=True)

    def pending_count(self):
        """当前未完成的后台落库任务数，便于观测。"""
        return len(self._bg_tasks)
