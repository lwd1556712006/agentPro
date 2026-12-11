"""
agent 包：Text-to-SQL Agent 的五个可插拔部件 + 串联主线。

模块职责：
    prompts       —— 系统提示词 / 角色约束 / 输出格式（幻觉控制）
    guardrails    —— 安全护栏（输入注入检测、只读 SQL 白名单、输出脱敏）
    state         —— 状态关联（session_id + trace_id 落到 Redis，可降级内存）
    observability —— 可观测性节点（每个环节打点：耗时/状态/token/决策）
    tools         —— 工具层（Chroma few-shot 检索 + MySQL 只读执行）
    core          —— ReAct 主线，把上面全部串起来
    demo          —— 离线可运行示例（假 LLM + 假数据库）
"""

from .core import Text2SQLAgent

__all__ = ["Text2SQLAgent"]
