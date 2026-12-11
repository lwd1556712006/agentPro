import threading

from redis import Redis, RedisError, ConnectionPool
from redis.backoff import ExponentialBackoff
from redis.retry import Retry

from Utils.LoggerUtils import logger

"""
    redis服务功能模块
    方法：
        1、初始化redis链接
        2、创建redis连接池，双重检查锁
        3、插入缓存
        4、删除缓存
        5、更新缓存
"""


class RedisClient:

    """
    线程安全懒加载单例
    - 全进程共享一个链接池、链接由池管理、按需复用
    - 首次访问时才建立链接，你面import阶段旧以来redis可用
    """

    # 单例、锁、连接池、客户端
    _instance = None
    _lock = threading.Lock()
    _pool = None
    _client = None

    def __new__(cls, *args, **kwargs):

        """
        判断实例是否被引用，双重检查判断防止重创建实例
        :param args:
        :param kwargs:
        """
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)

        logger.info("redis client init instance!")
        return cls._instance

    def __init__(self, params, key_perfix):

        # 每个实例进来，都会执行一边init方法，会导致不断的重建类对象
        # 通过标记 _initialized 判断属性是否初始化完成
        if getattr(self, "_initialized", False):
            return

        # 获取redis链接配置
        self.setting = params
        self.prefix = key_perfix
        self._initialized = True
        logger.info("redis client init!")

    def __build_pool(self):

        """
        创建redis连接池
        :return:
        """
        logger.info("redis pool connecting!")
        return ConnectionPool(
            host=self.setting["HOST"],
            port=self.setting["PORT"],
            db=self.setting["DB"],
            password=self.setting["PASSWORD"] or None,
            max_connections=int(self.setting["MAX_CONNECTIONS"] or 200),
            socket_timeout=float(self.setting["SOCKET_TIMEOUT"] or 3),
            socket_connect_timeout=float(self.setting["SOCKET_CONNECT_TIMEOUT"] or 3),
            health_check_interval=int(self.setting["HEALTH_CHECK_INTERVAL"] or 30),
            retry=Retry(ExponentialBackoff(cap=1.0, base=0.1), retries=3),
            retry_on_timeout=True,
            decode_responses=True
        )

    @property
    def client(self):

        """
        创建redis连接池客户端
        :return:
        """

        if self._client is None:
            with self._lock:
                if self._client is None:
                    self._pool = self.__build_pool()
                    self._client = Redis(
                        connection_pool=self._pool,
                        decode_responses=True
                    )
                    self._client.ping()

        # print("redis 客户端创建成功！")
        logger.info("redis client had created!")
        return self._client

    def ping(self):

        """
        判读redis是否连通
        :return:
        """
        try:
            print("redis 链接成功！")
            logger.info("redis client connected!")
            return bool(self.client.ping())
        except RedisError:
            logger.error("redis ping failed")
            return False

    def _key(self, name):

        """
        创建一个带前缀的session_id
        :param name:
        :return:
        """
        return f"{self.prefix}_{name}"

    def setex(self, name, ex, value):

        """
        创建会话缓存
        :param name:
        :param ex:
        :param value:
        :return:
        """
        logger.info(f"redis key had created {self._key(name)}!")
        return bool(self.client.setex(self._key(name), ex, value))
        # return bool(True)

    def get(self, name):

        """
        获取指定的会话
        :param name:
        :return:
        """
        return self.client.get(self._key(name))

    def delete(self, name):

        """
        获取指定的会话
        :param name:
        :return:
        """
        return self.client.delete(self._key(name))

    def close(self):

        if self._client:
            try:
                self._client.close()
            except Exception:
                pass

        if self._pool:
            self._pool.disconnect()

        self._client = None
        self._pool = None

        logger.info("redis client had close!")
