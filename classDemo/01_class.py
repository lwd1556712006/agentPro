import asyncio
import json
import time
import urllib.parse
import urllib.request
from datetime import datetime

from openai import AsyncOpenAI
from dotenv import load_dotenv
import os
from pydantic import BaseModel, Field
from Utils.RedisUtils import RedisClient
from Utils.CacheStore import CacheStore, load_mysql_conf

# 环境变量加载：脚本在 classDemo/ 子目录，.env 在项目根目录，需显式指定路径
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(dotenv_path=os.path.join(ROOT, ".env"))

# ---------- 优化参数 ----------
KEY = "chat_history"       # Redis 存储键（构造 client 与 get/set/delete 用同一个，避免双重前缀）
TTL = 3600                 # 缓存 1 小时
MAX_TURNS = 3              # 滑动窗口：只保留最近 3 轮（1 轮 = 1 条 user + 1 条 assistant）

# ---------- 天气抓取配置 ----------
WEATHER_URL = "https://wttr.in/{city}?format=j1"   # 公开天气站点，无需 key；中文城市名直接拼在路径里
WEATHER_TIMEOUT = 8                                # 网络超时（秒），避免工具调用卡死整条链路
WEATHER_CACHE_TTL = 600                            # 同一城市缓存 10 分钟，减少对外请求
weather_cache = {}                                 # {(city, unit): (timestamp, data)}


# 格式化输出
class Weather(BaseModel):

    title: str = Field(description="咨询来源")
    date: str = Field(description="天气的日期")
    content: str = Field(description="天气的描述")


class WeatherQuery(BaseModel):
    city: str = Field(description="城市名称，如'杭州'")
    date: str = Field(default="", description="日期 YYYY-MM-DD；不填表示今天")
    unit: str = Field(default="celsius", description="温度单位")


# ---------- 工具定义 ----------
tool_calls = [
    {
        "type": "function",
        "function": {
            "name": "execute_sql_tool",
            "description": "Execute a SELECT SQL query.",
            "parameters": {
                "type": "object",
                "properties": {
                    "sql_query": {
                        "type": "string",
                        "description": "The SELECT SQL query to execute.",
                    }
                },
                "required": ["sql_query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_weather",
            "description": "查询城市的天气情况；"
                           "在用户问某个城市天气怎么样的时候使用；"
                           "能获取实时天气时不使用"
                           "问非城市天气相关的问题不使用；"
                           "返回用户提问城市的天气，包含温度、相对湿度、风力等级、能见度、防晒指数",
            # 修正：model_json_schema() 本身就是完整的 parameters（含 type/properties/required），
            # 不能再套一层 "properties"，否则模型无法正确生成参数
            "parameters": WeatherQuery.model_json_schema(),
        },
    },
]


# ---------- 工具实现（示例，接真实服务时替换函数体即可） ----------
def execute_sql_tool(sql_query):
    # TODO: 替换为真实数据库查询（可复用 Utils.DatabaseUtils）
    return {"sql": sql_query, "rows": [], "message": "示例实现：请接入真实数据库"}


def fetch_weather(city):
    """
    用标准库 urllib 爬取 wttr.in 的公开天气数据。
    这是同步阻塞 IO，主流程通过 asyncio.to_thread 调用，不会堵住事件循环。
    """
    city_quoted = urllib.parse.quote(city)
    url = WEATHER_URL.format(city=city_quoted)
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (compatible; weather-tool/1.0)"},
    )
    with urllib.request.urlopen(req, timeout=WEATHER_TIMEOUT) as resp:
        raw = resp.read().decode("utf-8")
    return json.loads(raw)


def parse_weather(data, city, unit):
    """把 wttr.in 的原始 JSON 转成给模型看的精简字段。"""
    cur = data["current_condition"][0]
    is_celsius = (unit == "celsius")
    temp = cur.get("temp_C") if is_celsius else cur.get("temp_F")
    temp_unit = "°C" if is_celsius else "°F"

    # wttr.in 的 uvIndex 是字符串数字：0-2 弱、3-5 中等、6-7 强、8+ 很强
    uv = int(cur.get("uvIndex") or 0)
    uv_text = "很强" if uv >= 8 else ("强" if uv >= 6 else ("中等" if uv >= 3 else "弱"))

    # windspeedKmph 是公里/小时风级，换算成 0-12 级蒲福风级
    kmph = float(cur.get("windspeedKmph") or 0)
    wind_level = next(
        (level for level, upper in
         [(0, 1), (1, 6), (2, 12), (3, 20), (4, 29),
          (6, 50), (7, 62), (8, 75), (9, 89), (10, 103), (11, 118)]
         if kmph < upper),
        12,
    )

    # 天气描述是英文列表，取第一条
    desc_list = cur.get("weatherDesc") or []
    desc = desc_list[0].get("value", "") if desc_list else ""

    return {
        "city": city,
        "date": (data.get("weather") or [{}])[0].get("date")
                or datetime.now().strftime("%Y-%m-%d"),
        "temperature": (temp or "?") + temp_unit,
        "feels_like": (cur.get("FeelsLikeC" if is_celsius else "FeelsLikeF") or "?") + temp_unit,
        "humidity": (cur.get("humidity") or "?") + "%",
        "wind": str(wind_level) + "级（" + str(cur.get("windspeedKmph") or 0) + " km/h）",
        "visibility": (cur.get("visibility") or "?") + " km",
        "uv_index": uv_text + "（UV=" + str(uv) + "）",
        "description": desc,
        "unit": unit,
        "source": "wttr.in",
    }


def query_weather(city, date="", unit="celsius"):
    """
    查询城市天气：优先实时爬取 wttr.in，失败时降级为示例数据。
    结果按 (city, unit) 缓存 10 分钟，避免同一轮工具闭环里反复请求。
    date 参数 wttr.in 实时接口用不上（只返回当前天气），保留以兼容 schema。
    """
    cache_key = (city, unit)
    cached = weather_cache.get(cache_key)
    if cached and time.time() - cached[0] < WEATHER_CACHE_TTL:
        return cached[1]

    try:
        result = parse_weather(fetch_weather(city), city, unit)
    except Exception as exc:
        result = {
            "city": city,
            "date": date or datetime.now().strftime("%Y-%m-%d"),
            "temperature": "26°C",
            "humidity": "60%",
            "wind": "3级",
            "visibility": "10km",
            "uv_index": "中等",
            "description": "示例数据",
            "unit": unit,
            "source": "fallback（抓取失败：" + str(exc) + "）",
        }

    weather_cache[cache_key] = (time.time(), result)
    return result


TOOL_FUNCS = {
    "execute_sql_tool": execute_sql_tool,
    "query_weather": query_weather,
}


params = {
    "HOST": "192.168.214.200",
    "PORT": 30379,
    "PASSWORD": "Redis@123456",
    "DB": 1,
    "MAX_CONNECTIONS": 200,
    "SOCKET_TIMEOUT": 3,
    "SOCKET_CONNECT_TIMEOUT": 3,
    "HEALTH_CHECK_INTERVAL": 30,
}
client = RedisClient(params, KEY)

# 缓存层：Redis 热缓存 + MySQL 持久化
#   构造时不删 key——Redis miss 时会自动回落 MySQL 并回填，这正是"重启后恢复对话"的关键。
#   仅当你想强制清空历史时，才手动 client.delete(KEY)。
store = CacheStore(client, load_mysql_conf(), table="chat_history", ttl=TTL)

# 创建调用大模型链接：异步客户端，await 时让出事件循环
llm = AsyncOpenAI(
    api_key=os.getenv("API_KEY"),
    base_url=os.getenv("API_URL"),
)


def loads_safe(value, default=None):
    """
    安全解析 Redis 中取出的 JSON。
    json.loads 要求合法的 JSON 字符串，但 Redis 里可能是：
      - None（key 不存在）
      - 空字符串 ""（写入过空值）
      - bytes（客户端未开 decode_responses）
      - 历史脏数据（非 JSON 文本）
    以上情况统一回落到 default，避免直接抛 JSONDecodeError。
    """
    if default is None:
        default = []
    if value is None:
        return default
    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="replace")
    if not isinstance(value, str) or not value.strip():
        return default
    try:
        return json.loads(value)
    except (ValueError, TypeError):
        return default


def build_system_message():
    """system 消息单独构造，不进历史、不随窗口裁剪，保证日期每天新鲜。"""
    return {
        "role": "system",
        "content": "你是一个天气预报专家！今天的日期是：" + datetime.now().strftime("%Y-%m-%d")
                   + "。工作流程：先判断是否需要查询工具；需要时用一句话写出你的思考，然后调用工具。"
                   + "所有查询完成后，最终回答只输出JSON，严格按照以下SCHEMA输出: "
                   + str(Weather.model_json_schema()["properties"])
    }


def trim_history(history, max_turns):
    """
    滑动窗口裁剪：最多保留 max_turns 轮，并保证历史以 user 开头、user/assistant 成对。
    单纯取最后 N 条可能让列表以 assistant 开头（错位），这里把落单的 assistant 丢掉。
    """
    max_messages = max_turns * 2
    if len(history) > max_messages:
        history = history[-max_messages:]
    while history and history[0].get("role") != "user":
        history = history[1:]
    return history


async def call_llm(messages):
    """
    异步单次模型调用，返回 (思考文本, 工具调用列表)。
    真异步三要素：AsyncOpenAI 客户端 + await create() + async for 读流。
    注意用 return 而不是 yield——async def + yield 是异步生成器，调用方
    必须 async for 消费；直接用 thought, calls = call_llm(...) 会报 unpack 错误。
    """
    content_parts = []
    tool_acc = {}   # index -> {id, name, arguments}，工具参数是分片返回的，必须按 index 累积拼接

    stream = await llm.chat.completions.create(
        model=os.getenv("API_MODEL"),
        messages=messages,
        tools=tool_calls,
        tool_choice="auto",
        # 注意：这里刻意不加 response_format。
        # json_object 与 tools 同时传，很多兼容接口（私有部署/国内兼容层）会冲突，
        # 表现为报错或静默返回空。最终 JSON 约束交给 system prompt 完成。
        temperature=0.3,
        stream=True,
    )

    async for chunk in stream:
        if not chunk.choices:
            continue
        delta = chunk.choices[0].delta

        # 分支 1：思考文本（模型在决定调工具时，可能先输出一段说明）
        if delta.content:
            content_parts.append(delta.content)

        # 分支 2：工具调用（分片累积）
        if delta.tool_calls:
            for tc in delta.tool_calls:
                idx = tc.index
                acc = tool_acc.setdefault(idx, {"id": "", "name": "", "arguments": ""})
                if tc.id:
                    acc["id"] = tc.id
                if tc.function:
                    if tc.function.name:
                        acc["name"] += tc.function.name
                    if tc.function.arguments:
                        acc["arguments"] += tc.function.arguments

    calls = [tool_acc[i] for i in sorted(tool_acc)]
    return "".join(content_parts), calls


# ---------- ReAct 可观测性打印 ----------
def print_thought(text):
    """打印思考：模型 content 为空时给个占位，保证每一步都有 Thought。"""
    content = text.strip() if text else "（模型未输出思考文本）"
    print("[Thought] " + content)


def print_action(calls):
    """打印行动：每个工具调用一行，列出工具名和参数。"""
    for c in calls:
        print("[Action] " + c["name"] + "(" + c["arguments"] + ")")


def print_observation(calls, results):
    """打印观察：工具返回值，截断过长的输出避免刷屏。"""
    for c, result in zip(calls, results):
        text = json.dumps(result, ensure_ascii=False) if not isinstance(result, str) else result
        if len(text) > 600:
            text = text[:600] + "...(已截断)"
        print("[Observation] " + c["name"] + " -> " + text)


def print_final(text):
    """打印最终答案。"""
    print("[Final Answer] " + (text.strip() if text else "（无文本输出）"))


def run_tool(call):
    """按工具名分发执行，返回给模型的 JSON 字符串。同步函数，由主流程丢线程池。"""
    name = call.get("name", "")
    raw_args = call.get("arguments") or "{}"
    try:
        args = json.loads(raw_args)
    except (ValueError, TypeError):
        args = {}
    fn = TOOL_FUNCS.get(name)
    if fn is None:
        return json.dumps({"error": "未知工具：" + name}, ensure_ascii=False)
    try:
        result = fn(**args)
    except Exception as exc:
        result = {"error": str(exc)}
    return json.dumps(result, ensure_ascii=False)


async def main():
    """主循环：所有阻塞点（输入、Redis、工具）用 to_thread 隔离，LLM 调用直接 await。"""
    num = 0
    while num < 10:

        mess = await asyncio.to_thread(input, "请输入问题：")

        # 1) 读取历史：Redis 优先，miss 自动回落 MySQL 并回填 Redis
        #    只保留 user/assistant，顺手过滤脏数据
        history = await store.get(KEY)
        if not isinstance(history, list):
            history = []
        history = [m for m in history
                   if isinstance(m, dict) and m.get("role") in ("user", "assistant")]

        # 2) 追加本轮提问
        history.append({"role": "user", "content": mess})

        # 3) 滑动窗口裁剪 —— token 消耗封顶
        history = trim_history(history, MAX_TURNS)

        # 4) 组装：system 常驻 + 窗口内历史
        messages = [build_system_message()] + history
        print("[本轮提交 " + str(len(messages)) + " 条消息]")

        # 5) 第一轮调用
        print("\n" + "=" * 64)
        print("[Step 1]")
        thought, calls = await call_llm(messages)
        # 有工具调用时，content 是推理过程 → 打印 Thought；
        # 无工具调用时，content 就是最终答案 → 留到循环结束后打印 Final Answer，避免重复
        if calls:
            print_thought(thought)

        # 6) 工具闭环：执行工具 → 回灌结果 → 再次调用，直到模型给出最终文本
        #    每个工具步打印 Thought / Action / Observation
        #    注意：这些中间消息只放在 messages 里，不写进 Redis 历史，避免 token 膨胀
        rounds = 0
        while calls and rounds < 5:
            rounds += 1
            print_action(calls)

            # 先执行所有工具，拿到结构化结果（供打印）和 JSON 字符串（供回灌）
            messages.append({
                "role": "assistant",
                "content": thought,
                "tool_calls": [
                    {
                        "id": c["id"],
                        "type": "function",
                        "function": {
                            "name": c["name"],
                            "arguments": c["arguments"],
                        },
                    }
                    for c in calls
                ],
            })
            results = []
            for c in calls:
                # 工具是同步实现（urllib / 数据库），并发丢线程池，不堵事件循环
                raw = await asyncio.to_thread(run_tool, c)
                results.append(loads_safe(raw, {}))     # 转回对象，便于展示
                messages.append({
                    "role": "tool",
                    "tool_call_id": c["id"],
                    "content": raw,
                })
            print_observation(calls, results)

            # 再调用模型，进入下一 ReAct 步
            print("-" * 64)
            print("[Step " + str(rounds + 1) + "]")
            thought, calls = await call_llm(messages)
            if calls:
                print_thought(thought)

        # 7) 工具闭环结束：打印最终答案（达到最大轮次仍未收敛时给出提示）
        if calls:
            print("[达到最大工具轮次(5)，停止循环]")
        else:
            print_final(thought)

        # 8) 只把最终文本写回历史（tool 过程消息不落盘，省 token）
        if thought and not calls:
            history.append({"role": "assistant", "content": thought})
            history = trim_history(history, MAX_TURNS)

        # 9) 写入：Redis 同步写完立即返回；MySQL 由后台任务异步落库，不阻塞主流程
        await store.set(KEY, history)
        print("[已写 Redis，待落库任务数 " + str(store.pending_count()) + "]")

        num += 1

    # 循环结束：等所有后台落库任务完成，避免 asyncio.run 结束时任务被取消导致丢数据
    await store.flush()


if __name__ == "__main__":
    try:
        asyncio.run(main())     # 启动事件循环；一个程序只调一次
    finally:
        client.close()
