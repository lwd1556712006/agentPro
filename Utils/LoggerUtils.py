# 全局日志工具类

import configparser
import logging
import sys
import os
from datetime import datetime

# 日志路径配置 相对路径，或者绝对路径
# 1、相对路径默认logs目录
OS_LOG_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'logs')

# 2、绝对路径
# 2.1、获取当前目录的路径
CURRENT_PATH = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, CURRENT_PATH)

# 2.2、读取配置文件
CONFIG_PATH = os.path.join(CURRENT_PATH, 'conf', 'config.ini')
cf = configparser.ConfigParser()
cf.read(CONFIG_PATH, encoding="utf-8")

# 2.3、拿到配置里的日志路径
UDF_LOG_DIR = cf.get(section="log", option='path')

# 3、配置日志路径
LOG_DIR = ''
if os.path.exists(UDF_LOG_DIR):
    # 配置路径存在，优先使用配置路径
    LOG_DIR = UDF_LOG_DIR
else:
    # 配置路径不存在，回退到项目默认logs
    if not os.path.exists(OS_LOG_DIR):
        try:
            os.makedirs(OS_LOG_DIR)
        except Exception as E:
            print("系统自定义日志路径创建失败：", E)
    LOG_DIR = OS_LOG_DIR


# 4、记录日志，info、error分文件，文件名自带当日日期
def _get_logger():
    logger = logging.getLogger("Operate Record")
    if not logger.handlers:
        logger.setLevel(logging.INFO)
        formatter = logging.Formatter('%(asctime)s [%(levelname)s] %(message)s', datefmt='%Y-%m-%d %H:%M:%S')
        today_str = datetime.now().strftime("%Y-%m-%d")

        # 控制台输出
        sh = logging.StreamHandler(sys.stdout)
        sh.setFormatter(formatter)
        logger.addHandler(sh)

        if LOG_DIR:
            # info日志：只记录INFO级别，文件名自带日期
            info_file = os.path.join(LOG_DIR, f'OperateRecord_{today_str}.info')
            info_handler = logging.FileHandler(
                filename=info_file,
                encoding='utf-8'
            )
            info_handler.setFormatter(formatter)
            info_handler.setLevel(logging.INFO)
            info_handler.addFilter(lambda record: record.levelno == logging.INFO)
            logger.addHandler(info_handler)

            # error日志：只记录ERROR及以上级别
            error_file = os.path.join(LOG_DIR, f'OperateRecord_{today_str}.error')
            error_handler = logging.FileHandler(
                filename=error_file,
                encoding='utf-8'
            )
            error_handler.setFormatter(formatter)
            error_handler.setLevel(logging.ERROR)
            logger.addHandler(error_handler)
    return logger


logger = _get_logger()

# 测试
# if __name__ == "__main__":
#     logger.info("这是一条info日志")
#     logger.error("这是一条error日志")
