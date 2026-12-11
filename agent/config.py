"""配置加载：读取 conf/config.ini，去掉值两端多余的引号。"""

import configparser
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_CONFIG_PATH = os.path.join(ROOT, "conf", "config.ini")


def _clean(value):
    """去掉 ini 值两端的空白与成对引号。"""
    value = (value or "").strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        value = value[1:-1].strip()
    return value


def load_config(path=None):
    """返回 {section: {key: value}} 结构，未设置的 section 补空字典。"""
    path = path or DEFAULT_CONFIG_PATH
    parser = configparser.ConfigParser()
    parser.read(path, encoding="utf-8")
    config = {}
    for section in parser.sections():
        config[section] = {k: _clean(v) for k, v in parser.items(section)}
    for section in ("chroma", "redis", "mysql", "deepSeek", "log"):
        config.setdefault(section, {})
    return config
