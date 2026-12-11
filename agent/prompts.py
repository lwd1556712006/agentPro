"""
系统提示词 + 角色约束 + 结构化输出 schema。

这是「幻觉控制」的主要落点：角色身份、能力边界、只依据给定表结构与样例、
信息不足时明确说缺什么，都写进 system prompt，而不是散落在代码里。
"""

import json
import re

try:
    from pydantic import BaseModel, Field

    class SQLPlan(BaseModel):
        """LLM 的规划输出（Pydantic 字段类型必须保留，用于生成 JSON schema）。"""

        thought: str = Field(description="一句话说明解题思路")
        sql: str = Field(description="仅一条只读 SELECT 语句；信息不足时为空字符串")
        need_more_info: bool = Field(description="是否缺少必要信息、需要向用户追问")
        reason: str = Field(description="need_more_info 为 true 时说明缺什么，否则为空字符串")

except ImportError:
    # 无 pydantic 环境（如干净沙箱）的等价降级：字段与行为一致，仅不生成 JSON schema。
    class _Field:
        def __init__(self, description=""):
            self.description = description

    class _FallbackModel:
        def __init__(self, **kwargs):
            for key, value in kwargs.items():
                setattr(self, key, value)

        def model_dump(self):
            return dict(self.__dict__)

    class SQLPlan(_FallbackModel):
        thought = _Field(description="一句话说明解题思路")
        sql = _Field(description="仅一条只读 SELECT 语句")
        need_more_info = _Field(description="是否缺少必要信息")
        reason = _Field(description="缺什么信息")

    Field = _Field


SYSTEM_PROMPT_TEMPLATE = """你是一个严谨的 Text-to-SQL 助手，服务于企业数据库查询场景。

【角色与任务】
- 角色：资深数据分析工程师，精通 MySQL 与 schema 推理。
- 任务：把用户的自然语言问题，转换成一条可执行、只读的 SELECT SQL。

【能力边界（硬约束）】
1. 只能生成 SELECT 或 WITH ... SELECT，禁止 INSERT/UPDATE/DELETE/DROP/ALTER 等任何写操作。
2. 禁止一次输出多条 SQL；禁止调用存储函数、文件读写、系统变量。
3. 只能使用【可用字段】中出现的表和字段；不得臆造表名、列名或取值。
4. 若【可用字段】不足以回答，必须把 need_more_info 设为 true 并在 reason 说明缺什么，禁止猜测。
5. 默认给结果加合理的 LIMIT（除非用户明确要全量），避免大表全扫。

【幻觉控制】
- 回答只依据【可用字段】与【参考样例】，不要编造样例里不存在的枚举值。
- 不确定字段含义时宁可追问，也不要用相似名字替代。
- thought 只描述推理依据，不要输出与 SQL 无关的内容。

【输出格式】
只输出一个 JSON 对象，不要 Markdown 代码块，不要任何解释文字：
{"thought": "...", "sql": "SELECT ...", "need_more_info": false, "reason": ""}

【可用字段】
__SCHEMA__

【参考样例】
__FEW_SHOT__
"""


def build_system_prompt(schema_text, few_shot_text):
    """把角色约束 + 字段信息 + few-shot 拼成完整 system prompt。"""
    return (
        SYSTEM_PROMPT_TEMPLATE.replace("__SCHEMA__", schema_text or "（无字段信息）")
        .replace("__FEW_SHOT__", few_shot_text or "（无参考样例）")
    )


def build_user_prompt(question, history):
    """拼本轮问题与最近几轮对话，让多轮指代（"它"/"刚才那个"）有上下文。"""
    if not history:
        return question
    lines = []
    for turn in history[-5:]:
        lines.append("用户：" + turn.get("question", ""))
        lines.append("助手：" + turn.get("answer", ""))
    return "【历史对话】\n" + "\n".join(lines) + "\n\n【本轮问题】\n" + question


def parse_plan(text):
    """容忍 LLM 的 Markdown 包裹，解析成 SQLPlan；失败时返回保守的「需补充信息」。"""
    if not text:
        return SQLPlan(thought="", sql="", need_more_info=True, reason="模型未返回内容")
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned)
    match = re.search(r"\{[\s\S]*\}", cleaned)
    if not match:
        return SQLPlan(thought="", sql="", need_more_info=True, reason="模型未返回 JSON")
    try:
        data = json.loads(match.group(0))
        return SQLPlan(
            thought=str(data.get("thought", "")),
            sql=str(data.get("sql", "")),
            need_more_info=bool(data.get("need_more_info", False)),
            reason=str(data.get("reason", "")),
        )
    except (ValueError, TypeError) as error:
        return SQLPlan(thought="", sql="", need_more_info=True, reason="JSON 解析失败：" + str(error))
