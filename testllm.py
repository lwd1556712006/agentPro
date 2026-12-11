# 大模型接入
import json
import time
from datetime import datetime

from pydantic import BaseModel, Field
from openai import OpenAI

# 客户端接入
# client = OpenAI(api_key="sk-8f51c6cb3ad6446ab5709a4b87842599", base_url="https://api.deepseek.com")
client = OpenAI(api_key="sk-ws-H.XMIXRLX.rdPB.MEUCIG6z1vQDs_zeCqkiwaN2iWLxh_tsV9gWyWOHrATUv1dmAiEAuJvuSfK1rLOENxthw5489cN8tstgPzHmtR6esCDIm44"
                , base_url="https://llm-rffyn6lnx119qosz.cn-beijing.maas.aliyuncs.com/compatible-mode/v1")
# client = ChatOpenAI(api_key="sk-8f51c6cb3ad6446ab5709a4b87842599"
#                     , base_url="https://api.deepseek.com"
#                     , model = "deepseek-flash")

# 核心函数
# 参数重点
# model、messages、temperature、top_p、max_tokens、stream=True
# 1、创建对话
# 1.1 非流式
# resp = client.chat.completions.create(
#     model="deepseek-flash",
#     messages=[
#         {
#             "role": "system"
#             , "content": "你是一个天气预报专家！"
#         },
#         {
#             "role": "user"
#             , "content": "最近几天深圳天气情况"
#         }
#     ],
#     temperature=1.9,
#     stream=True
# )

# 1.2、流式
# for chunk in client.chat.completions.create(
#         model="deepseek-flash",
#         messages=[
#             {
#                 "role": "system"
#                 , "content": "你是一个天气预报专家！"
#             },
#             {
#                 "role": "user"
#                 , "content": "最近几天深圳天气情况"
#             }
#         ],
#         temperature=1.9,
#         stream=True
#         ):
#     print(chunk.choices[0].delta.content, end="")


# 1.3、格式化输出
class Weather(BaseModel):

    title: str = Field(description="咨询来源")
    date: str = Field(description="天气的日期")
    content: str = Field(description="天气的描述")


resp = client.chat.completions.parse(
    model="deepseek-v4.1-flash",
    messages=[
        {
            "role": "system"
            , "content": "你是一个天气预报专家！今天的日期是：" + datetime.now().strftime("%Y-%m-%d") + ";只输出JSON，严格按照以下SCHEMA输出: "
                         + str(Weather.model_json_schema()["properties"])
        },
        {
            "role": "user"
            , "content": "最近几天深圳天气情况"
        }
    ],
    response_format={"type": "json_object"}
    # response_format=Weather
)
parsed = resp.choices[0].message.content
data = json.loads(parsed)
print(data)

# 2、老版本补全接口
# client.completions.create(model="")
# 3、向量embedding
# client.embeddings.create(encoding_format="")

