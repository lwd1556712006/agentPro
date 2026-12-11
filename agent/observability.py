"""
可观测性：在每个关键节点打点，记录耗时、状态、token 与关键决策。

- TraceSpan 是上下文管理器：with tracer.span("llm_plan") as span: ...
- 异常自动记为 error 并写入 error 日志；正常节点写 info 日志。
- trace_id 贯穿一次请求，session_id 贯穿多轮，两者共同定位问题。
"""

import time
import uuid

try:
    from Utils.LoggerUtils import logger
except Exception:
    import logging
    logger = logging.getLogger("agent")
    if not logger.handlers:
        logging.basicConfig(level=logging.INFO)


class TraceSpan:
    """单个节点的计时上下文。"""

    def __init__(self, tracer, name):
        self.tracer = tracer
        self.name = name
        self.detail = {}
        self.started = 0.0

    def set(self, key, value):
        """给节点挂自定义信息（如 SQL 长度、命中样例数）。"""
        self.detail[key] = value
        return self

    def __enter__(self):
        self.started = time.perf_counter()
        return self

    def __exit__(self, exc_type, exc, tb):
        cost_ms = round((time.perf_counter() - self.started) * 1000, 2)
        status = "error" if exc_type else "ok"
        message = str(exc) if exc else ""
        self.tracer.record(self.name, cost_ms, status, self.detail, message)
        return False


class Tracer:
    """一次请求的链路追踪器。"""

    def __init__(self, session_id=None, question=""):
        self.trace_id = uuid.uuid4().hex[:16]
        self.session_id = session_id or ""
        self.question = question
        self.spans = []
        self.tokens = {"prompt": 0, "completion": 0}
        self.started = time.perf_counter()

    def span(self, name):
        """开启一个打点节点。"""
        return TraceSpan(self, name)

    def record(self, name, cost_ms, status, detail=None, message=""):
        """记录节点结果，并同步写日志。"""
        item = {
            "node": name,
            "cost_ms": cost_ms,
            "status": status,
            "detail": detail or {},
        }
        if message:
            item["message"] = message
        self.spans.append(item)
        prefix = (
            "trace=" + self.trace_id
            + " session=" + self.session_id
            + " node=" + name
            + " status=" + status
            + " cost=" + str(cost_ms) + "ms"
        )
        if status == "error":
            logger.error(prefix + " detail=" + str(detail) + " err=" + message)
        else:
            logger.info(prefix + " detail=" + str(detail))
        return item

    def add_tokens(self, usage):
        """累计 LLM 的 token 用量（兼容对象与字典两种形态）。"""
        if not usage:
            return
        if isinstance(usage, dict):
            prompt = usage.get("prompt_tokens", 0)
            completion = usage.get("completion_tokens", 0)
        else:
            prompt = getattr(usage, "prompt_tokens", 0) or 0
            completion = getattr(usage, "completion_tokens", 0) or 0
        self.tokens["prompt"] += prompt
        self.tokens["completion"] += completion

    def decision(self, key, value):
        """记录关键决策（如护栏是否放行、是否追问）。"""
        return self.record("decision:" + key, 0.0, "ok", {"value": value})

    def summary(self):
        """输出整条链路的结构化摘要，可直接返回给前端或写入日志系统。"""
        total = round((time.perf_counter() - self.started) * 1000, 2)
        return {
            "trace_id": self.trace_id,
            "session_id": self.session_id,
            "total_ms": total,
            "tokens": dict(self.tokens),
            "spans": list(self.spans),
        }
