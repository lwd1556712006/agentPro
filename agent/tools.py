"""
工具层：Agent 的「手」。

- retrieve_few_shot：优先从 Chroma 按语义检索相似问法，失败回退本地 JSON 样例。
- execute_sql：调用注入进来的 db_executor 执行已通过护栏的 SQL；默认不执行。
- get_schema_hint：把可用字段描述注入 system prompt（幻觉控制的依据）。
"""

import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOCAL_EXAMPLES = os.path.join(ROOT, "data", "few_shot_examples.json")


class Tools:
    """工具集合，所有外部 IO 都从这里走，便于在 core 里替换/打点。"""

    def __init__(
        self,
        chroma_util=None,
        db_executor=None,
        collection_name="text2sql_fewshot",
        top_k=3,
        schema_hint="",
    ):
        self.chroma_util = chroma_util
        self.db_executor = db_executor
        self.collection_name = collection_name
        self.top_k = top_k
        self.schema_hint = schema_hint

    def retrieve_few_shot(self, question):
        """检索 few-shot 样例：Chroma 语义检索优先，本地 JSON 兜底。"""
        examples = []
        if self.chroma_util is not None:
            try:
                result = self.chroma_util.query(
                    collection_name=self.collection_name,
                    query_texts=[question],
                    n_results=self.top_k,
                    include=["documents", "metadatas", "distances"],
                )
                documents = (result.get("documents") or [[]])[0]
                metadatas = (result.get("metadatas") or [[]])[0]
                for doc, meta in zip(documents, metadatas):
                    meta = meta or {}
                    examples.append({
                        "question": meta.get("question", doc or ""),
                        "sql": meta.get("sql", ""),
                        "thought": meta.get("thought", ""),
                    })
            except Exception:
                examples = []
        if not examples:
            examples = self._load_local_examples(question)
        return examples[: self.top_k]

    def _load_local_examples(self, question):
        """读本地样例并做简单关键词打分，作为无向量库时的降级。"""
        try:
            with open(LOCAL_EXAMPLES, "r", encoding="utf-8") as handle:
                all_examples = json.load(handle)
        except (OSError, ValueError):
            return []
        keywords = set(question)
        scored = []
        for example in all_examples:
            text = example.get("question", "")
            score = sum(1 for char in text if char in keywords)
            scored.append((score, example))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [example for _, example in scored]

    def format_few_shot(self, examples):
        """把样例渲染进 prompt 的文本块。"""
        if not examples:
            return ""
        blocks = []
        for index, example in enumerate(examples, 1):
            blocks.append(
                "样例%d\n问题：%s\n思路：%s\nSQL：%s"
                % (
                    index,
                    example.get("question", ""),
                    example.get("thought", ""),
                    example.get("sql", ""),
                )
            )
        return "\n\n".join(blocks)

    def execute_sql(self, sql):
        """执行 SQL：db_executor 由外部注入（真实 MySQL 或 demo 的假实现）。"""
        if self.db_executor is None:
            return {"rows": [], "row_count": 0, "note": "未注入 db_executor，未实际执行"}
        rows = self.db_executor(sql)
        return {"rows": rows, "row_count": len(rows) if rows else 0}

    def get_schema_hint(self):
        return self.schema_hint
