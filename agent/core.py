"""
ReAct 主线：把五个部件串成一条可执行链路。

流程（一次 run）：

    session_id → 状态关联(load)
               → 护栏(check_input)
               → 工具层(retrieve_few_shot)
               → 提示词/角色约束(build_system_prompt)
               → LLM 规划(parse_plan)  ──need_more_info──→ 追问返回
               → 护栏(check_sql)      ──拒绝────────────→ 拒绝返回
               → 工具层(execute_sql)
               → LLM 总结答案 → 护栏(sanitize_output)
               → 状态关联(link_trace / append_turn)
               → 可观测性(summary) 一起返回

每个步骤都包在 tracer.span 里，异常被记为 error 节点且不中断主流程的摘要输出。
"""

import json

from .config import load_config
from .guardrails import Guardrail, GuardrailError
from .observability import Tracer
from .prompts import build_system_prompt, build_user_prompt, parse_plan
from .state import SessionState, build_redis_client
from .tools import Tools


class Text2SQLAgent:
    """Text-to-SQL Agent：五个部件通过构造函数注入，core 只负责编排。"""

    def __init__(
        self,
        config=None,
        llm_client=None,
        state_store=None,
        guardrail=None,
        tools=None,
        tracer=None,
        model=None,
    ):
        self.config = config or load_config()
        self.llm_client = llm_client
        self.model = model or self.config.get("deepSeek", {}).get("model", "deepseek-flash")
        self.guardrail = guardrail or Guardrail()
        self.state_store = state_store or SessionState(
            redis_client=build_redis_client(self.config.get("redis", {}))
        )
        self.tools = tools or Tools()
        self.tracer = tracer

    def run(self, question, session_id=None, user_id=None):
        """跑一次完整链路，返回含 answer / sql / trace / session_id 的字典。"""
        state = self.state_store.ensure(session_id, user_id)
        session_id = state["session_id"]
        history = state.get("turns", [])
        tracer = Tracer(session_id=session_id, question=question)
        result = {
            "session_id": session_id,
            "trace_id": tracer.trace_id,
            "answer": "",
            "sql": "",
            "rows": [],
            "status": "ok",
        }

        # --- 1. 状态关联：把会话和链路绑起来 ---
        with tracer.span("state_load") as span:
            span.set("history_turns", len(history))
            self.state_store.link_trace(session_id, tracer.trace_id)

        # --- 2. 安全护栏：输入侧 ---
        try:
            with tracer.span("guardrail_input") as span:
                safe_question = self.guardrail.check_input(question)
                span.set("length", len(safe_question))
        except GuardrailError as error:
            tracer.decision("input_blocked", str(error))
            result["status"] = "blocked"
            result["answer"] = "输入未通过安全校验：" + str(error)
            return self._finalize(result, state, tracer, question, safe=False)

        # --- 3. 工具层：检索 few-shot（Chroma / 本地兜底） ---
        with tracer.span("retrieve_few_shot") as span:
            examples = self.tools.retrieve_few_shot(safe_question)
            few_shot_text = self.tools.format_few_shot(examples)
            span.set("count", len(examples))

        # --- 4. 系统提示词 + 角色约束 ---
        with tracer.span("build_prompt") as span:
            system_prompt = build_system_prompt(
                self.tools.get_schema_hint(), few_shot_text
            )
            user_prompt = build_user_prompt(safe_question, history)
            messages = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ]
            span.set("system_chars", len(system_prompt))

        # --- 5. LLM 规划（ReAct 的 Thought） ---
        try:
            with tracer.span("llm_plan") as span:
                raw_plan, usage = self._call_llm(messages, json_mode=True)
                tracer.add_tokens(usage)
                plan = parse_plan(raw_plan)
                span.set("need_more_info", plan.need_more_info)
                span.set("sql_chars", len(plan.sql))
        except Exception as error:
            result["status"] = "error"
            result["answer"] = "模型调用失败：" + str(error)
            return self._finalize(result, state, tracer, question, safe=True)

        # 分支 A：信息不足 → 追问，不生成 SQL、不碰数据库
        if plan.need_more_info or not plan.sql:
            tracer.decision("need_more_info", plan.reason or "缺少必要字段")
            result["status"] = "need_more_info"
            result["answer"] = "信息不足，无法生成 SQL：" + (plan.reason or "请补充表结构或字段说明")
            return self._finalize(result, state, tracer, question, safe=True)

        # --- 6. 安全护栏：SQL 出口侧 ---
        try:
            with tracer.span("guardrail_sql") as span:
                safe_sql = self.guardrail.check_sql(plan.sql)
                span.set("sql", safe_sql)
        except GuardrailError as error:
            tracer.decision("sql_blocked", str(error))
            result["status"] = "blocked"
            result["answer"] = "生成的 SQL 未通过安全校验：" + str(error)
            return self._finalize(result, state, tracer, question, safe=True)

        # --- 7. 工具层：执行 SQL（Action） ---
        try:
            with tracer.span("execute_sql") as span:
                execution = self.tools.execute_sql(safe_sql)
                span.set("row_count", execution["row_count"])
        except Exception as error:
            result["status"] = "error"
            result["answer"] = "SQL 执行失败：" + str(error)
            result["sql"] = safe_sql
            return self._finalize(result, state, tracer, question, safe=True)

        # --- 8. LLM 总结 + 输出脱敏（Observation → 答案） ---
        try:
            with tracer.span("llm_answer") as span:
                messages.append({
                    "role": "assistant",
                    "content": json.dumps(
                        {"thought": plan.thought, "sql": safe_sql}, ensure_ascii=False
                    ),
                })
                messages.append({
                    "role": "user",
                    "content": (
                        "SQL 已执行，返回数据（JSON）：\n"
                        + json.dumps(execution["rows"][:20], ensure_ascii=False, default=str)
                        + "\n请用一句话总结结果，不要编造数据。"
                    ),
                })
                answer, usage = self._call_llm(messages, json_mode=False)
                tracer.add_tokens(usage)
        except Exception as error:
            answer = "SQL 已执行，共 " + str(execution["row_count"]) + " 行；答案生成失败：" + str(error)

        with tracer.span("guardrail_output") as span:
            answer = self.guardrail.sanitize_output((answer or "").strip())
            span.set("answer_chars", len(answer))

        result["answer"] = answer
        result["sql"] = safe_sql
        result["rows"] = execution["rows"]
        return self._finalize(result, state, tracer, question, safe=True)

    def _call_llm(self, messages, json_mode=False):
        """调用 OpenAI 兼容接口；未注入 llm_client 时按需创建。"""
        if self.llm_client is None:
            from openai import OpenAI
            deepseek = self.config.get("deepSeek", {})
            self.llm_client = OpenAI(
                api_key=deepseek.get("apikey"),
                base_url=deepseek.get("url"),
            )
        kwargs = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.2,
        }
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        response = self.llm_client.chat.completions.create(**kwargs)
        content = response.choices[0].message.content
        return content, getattr(response, "usage", None)

    def _finalize(self, result, state, tracer, question, safe=True):
        """统一收尾：写回会话状态 + 生成链路摘要。"""
        with tracer.span("state_save") as span:
            self.state_store.append_turn(result["session_id"], {
                "question": question,
                "answer": result["answer"],
                "sql": result["sql"],
                "status": result["status"],
                "trace_id": result["trace_id"],
            })
            span.set("status", result["status"])
        result["trace"] = tracer.summary()
        return result
