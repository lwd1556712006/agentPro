import configparser
import datetime
import os
import sys
import time
from flask import Flask

from Utils.ChromaUtils import ChromaUtil
from Utils.LoggerUtils import logger

CURRENT_PATH = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, CURRENT_PATH)


# 提示词工程优化提示词
def prompt_optimize():
    pass


# 知识库扫描
def rag_scan():
    pass


# 结束对话
def end_session():
    pass


# 手动停止当前问题
def stop_question():
    pass


if __name__ == '__main__':

    logger.info('{} 开始记录Agent工作：'.format(datetime.datetime.fromtimestamp(time.time())))

    # 0、获取配置
    CONFIG_PATH = os.path.join(CURRENT_PATH, 'conf', 'config.ini')
    cf = configparser.ConfigParser()
    cf.read(CONFIG_PATH, encoding="utf-8")
    # 0.1、chroma
    chroma_conf = \
        {"host": cf.get(section="chroma", option='host'),
         "port": cf.get(section="chroma", option='port')}

    # 0.2、redis
    redis_conf = \
        {"host": cf.get(section="redis", option="host"),
         "port": cf.get(section="redis", option="port"),
         "password": cf.get(section="redis", option="password"),
         "dbname": cf.get(section="redis", option="dbname")}

    # 0.3、mysql
    mysql_conf = \
        {"host": cf.get(section="mysql", option="host"),
         "port": cf.get(section="mysql", option="port"),
         "user": cf.get(section="mysql", option="user"),
         "password": cf.get(section="mysql", option="password"),
         "dbname": cf.get(section="mysql", option="dbname")}

    # 0.4、deepSeek api key
    # api_key = \
    #     {"url": cf.get(section="deepSeek", option="url"),
    #      "key": cf.get(section="deepSeek", option="apikey")}

    # 1、访问向量库
    client = ChromaUtil(host=chroma_conf['host'], port=chroma_conf['port'])
    print(client.heartbeat())  # 返回时间戳即连通

    # 2、prompt工程，优化提示词输入

    # 3、保存到一个session一个redis会话存储，直到会话结束在删除

    logger.info('{} Agent工作结束：'.format(datetime.datetime.fromtimestamp(time.time())))
