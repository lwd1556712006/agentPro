import configparser
import os
import sys
import time
from datetime import datetime
from typing import Optional

import pymysql

from Utils.ChromaUtils import ChromaUtil
from Utils.LoggerUtils import logger

"""
    格式化数据库访问
    支持 mysql、postgres、oracle 链接

"""
# 获取当前路径
CURRENT_PATH = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, CURRENT_PATH)

class dbhelper:

    def __init__(self):

        logger.info('{} 初始化数据库配置：'.format(datetime.fromtimestamp(time.time())))

        # 0、获取配置
        CONFIG_PATH = os.path.join(CURRENT_PATH, 'conf', 'config.ini')
        cf = configparser.ConfigParser()
        cf.read(CONFIG_PATH, encoding="utf-8")

        # 0.1、chroma
        self.chroma_conf = \
            {"host": cf.get(section="chroma", option='host'),
             "port": cf.get(section="chroma", option='port')}

        # 0.2、redis
        self.redis_conf = \
            {"host": cf.get(section="redis", option="host"),
             "port": cf.get(section="redis", option="port"),
             "password": cf.get(section="redis", option="password"),
             "dbname": cf.get(section="redis", option="dbname")}

        # 0.3、mysql
        self.mysql_conf = \
            {"host": cf.get(section="mysql", option="host"),
             "port": cf.get(section="mysql", option="port"),
             "user": cf.get(section="mysql", option="user"),
             "password": cf.get(section="mysql", option="password"),
             "dbname": cf.get(section="mysql", option="dbname")}

        logger.info('{} 初始化数据库结束：'.format(datetime.datetime.fromtimestamp(time.time())))




    # pg数据库访问配置 默认值
    pg_host = 'localhost'
    pg_port = 5232
    pg_db = 'test'
    pg_user = 'test'
    pg_passwd = 'test'

    # pg数据库访问配置 默认值
    mysql_host = 'localhost'
    mysql_port = 3306
    mysql_db = 'test'
    mysql_user = 'test'
    mysql_passwd = 'test'

    # pg数据库访问配置 默认值
    oracle_host = 'localhost'
    oracle_port = 1521
    oracle_db = 'test'
    oracle_user = 'test'
    oracle_passwd = 'test'

    # 管理账号（高权限）：用于所有「增删改」写接口。
    # 通过环境变量 ADMIN_USER / ADMIN_PASSWORD 注入（见 .env）。
    # 留空时自动回退到普通 mysql_user，保证未配置也不会启动失败。
    admin_user: Optional[str] = None
    admin_password: Optional[str] = None
