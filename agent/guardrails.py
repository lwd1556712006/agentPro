"""
安全护栏：三道关卡——输入注入检测、只读 SQL 白名单、输出脱敏。

护栏是「边界约束」的代码化：即便 LLM 被诱导写了 DROP TABLE，
也到不了数据库执行这一步。
"""

import re

INPUT_INJECTION = re.compile(
    r"(忽略(之前|上面|上述)|ignore previous|disregard (above|prior)|"
    r"system prompt|开发者模式|developer mode|jailbreak|越狱|DAN模式)",
    re.IGNORECASE,
)

SQL_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|alter|truncate|create|replace|grant|revoke|"
    r"load_file|outfile|dumpfile|sleep\s*\(|benchmark\s*\(|into\s+outfile|"
    r"mysql\.|performance_schema\.|information_schema\.|sys\.)",
    re.IGNORECASE,
)

PHONE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
ID_CARD = re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)")


class GuardrailError(Exception):
    """被护栏拦截时抛出，由 core 转成「拒绝」响应。"""


class Guardrail:
    """无外部依赖，可单独测试。"""

    def __init__(self, max_input_len=1000, max_sql_len=4000, default_limit=200):
        self.max_input_len = max_input_len
        self.max_sql_len = max_sql_len
        self.default_limit = default_limit

    def check_input(self, text):
        """入口护栏：非空、长度、提示词注入特征。"""
        if not isinstance(text, str) or not text.strip():
            raise GuardrailError("问题为空")
        if len(text) > self.max_input_len:
            raise GuardrailError("问题超过最大长度 " + str(self.max_input_len))
        if INPUT_INJECTION.search(text):
            raise GuardrailError("输入命中提示词注入特征，已拒绝")
        return text.strip()

    def check_sql(self, sql):
        """出口护栏：只放行单条只读 SELECT/WITH，自动补 LIMIT。"""
        if not isinstance(sql, str) or not sql.strip():
            raise GuardrailError("SQL 为空")
        statement = sql.strip()
        if len(statement) > self.max_sql_len:
            raise GuardrailError("SQL 超过最大长度 " + str(self.max_sql_len))
        statement = re.sub(r"/\*.*?\*/", " ", statement, flags=re.DOTALL)
        statement = re.sub(r"--[^\n]*", " ", statement)
        statement = statement.strip().rstrip(";").strip()
        if not re.match(r"^(select|with)\b", statement, re.IGNORECASE):
            raise GuardrailError("只允许 SELECT / WITH 只读查询")
        if ";" in statement:
            raise GuardrailError("禁止一次执行多条 SQL")
        if SQL_FORBIDDEN.search(statement):
            raise GuardrailError("SQL 命中写操作或系统表黑名单，已拒绝")
        if not re.search(r"\blimit\b", statement, re.IGNORECASE):
            statement += " LIMIT " + str(self.default_limit)
        return statement

    def sanitize_output(self, text):
        """出口护栏：手机号、邮箱、身份证号脱敏。"""
        if not text:
            return ""
        result = PHONE.sub("***", text)
        result = EMAIL.sub("***", result)
        result = ID_CARD.sub("***", result)
        return result
