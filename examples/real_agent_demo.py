"""
AgentProbe 真实 Agent 演示

使用 OpenAI 兼容 API 构建一个简单的 ReAct Agent，
通过 AgentProbe 追踪其完整执行过程。
"""

import json
import os
import sys
import urllib.request
import urllib.parse
from pathlib import Path
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).parent.parent))

from agentprobe.trace import TraceCollector, TraceStore, SpanKind
from agentprobe.evidence import EvidenceChain
from agentprobe.replay import replay_trace
from agentprobe.evaluate import TraceComparator

# 加载 .env
load_dotenv(Path(__file__).parent.parent / ".env")

API_BASE = os.getenv("OPENAI_API_BASE", "").rstrip("/")
API_KEY = os.getenv("OPENAI_API_KEY", "")


# ============================================================
# 工具定义
# ============================================================

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "calculate",
            "description": "计算数学表达式，返回结果",
            "parameters": {
                "type": "object",
                "properties": {
                    "expression": {"type": "string", "description": "数学表达式，如 '2 + 3 * 4'"}
                },
                "required": ["expression"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_weather",
            "description": "查询城市天气",
            "parameters": {
                "type": "object",
                "properties": {
                    "city": {"type": "string", "description": "城市名"}
                },
                "required": ["city"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_knowledge",
            "description": "搜索知识库获取信息",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "搜索关键词"}
                },
                "required": ["query"],
            },
        },
    },
]


def execute_tool(name: str, args: dict) -> str:
    """执行工具并返回结果（模拟）"""
    if name == "calculate":
        try:
            # 安全地计算表达式
            allowed = set("0123456789+-*/.() ")
            expr = args["expression"]
            if all(c in allowed for c in expr):
                return str(eval(expr))
            return "错误：不支持的表达式"
        except Exception as e:
            return f"计算错误: {e}"
    elif name == "get_weather":
        # 模拟天气数据
        city = args["city"]
        weather_data = {
            "杭州": "晴，28°C，湿度 45%",
            "北京": "多云，22°C，湿度 55%",
            "上海": "小雨，25°C，湿度 80%",
        }
        return weather_data.get(city, f"{city}: 晴，26°C，湿度 50%")
    elif name == "search_knowledge":
        query = args["query"]
        # 模拟知识库
        return f"关于「{query}」的信息：这是一个与 AI Agent 相关的技术话题，涉及 LLM、Tool Use 和 Planning。"
    return f"未知工具: {name}"


# ============================================================
# LLM 调用（OpenAI 兼容 API）
# ============================================================

def call_llm(messages: list[dict], model: str = "gpt-4o-mini", tools: list | None = None) -> dict:
    """调用 LLM API（使用 stream 模式，因为该中转站非 stream 模式不返回 content）"""
    url = f"{API_BASE}/v1/chat/completions"
    body = {
        "model": model,
        "messages": messages,
        "temperature": 0.7,
        "stream": True,
    }
    if tools:
        body["tools"] = tools

    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {API_KEY}",
        },
    )

    proxy_handler = urllib.request.ProxyHandler({})
    opener = urllib.request.build_opener(proxy_handler)

    with opener.open(req, timeout=60) as resp:
        content = ""
        tool_calls_data = {}
        role = "assistant"
        usage = {}

        for line in resp:
            line = line.decode().strip()
            if not line.startswith("data: ") or line == "data: [DONE]":
                continue
            chunk = json.loads(line[6:])
            delta = chunk["choices"][0].get("delta", {})

            if delta.get("role"):
                role = delta["role"]
            if delta.get("content"):
                content += delta["content"]
            if delta.get("tool_calls"):
                for tc in delta["tool_calls"]:
                    idx = tc["index"]
                    if idx not in tool_calls_data:
                        tool_calls_data[idx] = {"id": "", "type": "function", "function": {"name": "", "arguments": ""}}
                    if tc.get("id"):
                        tool_calls_data[idx]["id"] = tc["id"]
                    if tc.get("function", {}).get("name"):
                        tool_calls_data[idx]["function"]["name"] = tc["function"]["name"]
                    if tc.get("function", {}).get("arguments"):
                        tool_calls_data[idx]["function"]["arguments"] += tc["function"]["arguments"]

            if chunk.get("usage"):
                usage = chunk["usage"]

    # 组装为标准 OpenAI 格式
    message = {"role": role, "content": content or None}
    if tool_calls_data:
        message["tool_calls"] = list(tool_calls_data.values())

    return {
        "choices": [{"message": message, "finish_reason": "tool_calls" if tool_calls_data else "stop"}],
        "usage": usage,
    }


# ============================================================
# Agent 主循环
# ============================================================

def run_agent(
    task: str,
    collector: TraceCollector,
    model: str = "gpt-4o-mini",
    max_steps: int = 5,
) -> str:
    """运行一个带工具调用的 Agent"""

    messages = [
        {"role": "system", "content": "你是一个智能助手，可以使用工具来帮助回答问题。请一步步思考。"},
        {"role": "user", "content": task},
    ]

    # 记录用户输入
    collector.record_tool_call(
        tool_name="user_input",
        args={"task": task},
        result="received",
    )

    for step in range(max_steps):
        # 调用 LLM
        with collector.span(SpanKind.LLM_CALL, name=f"llm_step_{step}") as span:
            response = call_llm(messages, model=model, tools=TOOLS)
            choice = response["choices"][0]
            message = choice["message"]
            usage = response.get("usage", {})

            span.model = model
            span.token_usage = {
                "input": usage.get("prompt_tokens", 0),
                "output": usage.get("completion_tokens", 0),
            }
            span.input_data = {"messages_count": len(messages), "last_message": messages[-1]}
            span.output_data = {"role": message.get("role"), "has_tool_calls": bool(message.get("tool_calls"))}

        # 如果没有工具调用，Agent 完成
        if not message.get("tool_calls"):
            final_answer = message.get("content", "")
            collector.record_tool_call(
                tool_name="final_answer",
                args={},
                result=final_answer[:200],
            )
            return final_answer

        # 执行工具调用
        messages.append(message)
        for tc in message["tool_calls"]:
            func_name = tc["function"]["name"]
            func_args = json.loads(tc["function"]["arguments"])

            with collector.span(SpanKind.TOOL_CALL, name=f"tool:{func_name}") as span:
                result = execute_tool(func_name, func_args)
                span.tool_name = func_name
                span.tool_args = func_args
                span.tool_result = result

            messages.append({
                "role": "tool",
                "tool_call_id": tc["id"],
                "content": result,
            })

    return "达到最大步数限制"


# ============================================================
# 主程序
# ============================================================

def main():
    if not API_KEY:
        print("❌ 请在 .env 中设置 OPENAI_API_KEY")
        sys.exit(1)

    print("=" * 60)
    print("AgentProbe 真实 Agent 演示")
    print("=" * 60)

    store = TraceStore("real_agent_traces.db")
    collector = TraceCollector(store=store)

    # 任务 1：需要工具调用的复合任务（用 gpt-4o 更好地触发工具）
    task1 = "请先用 get_weather 工具查询杭州天气，然后用 calculate 工具计算 (28-25)*3+10"
    print(f"\n📋 任务 1: {task1}\n")
    with collector.trace("复合任务：天气+计算", metadata={"model": "gpt-4o-mini"}) as t1:
        answer1 = run_agent(task1, collector, model="gpt-4o-mini")
    print(f"💬 回答: {answer1[:300]}\n")

    # 任务 2：知识搜索任务
    task2 = "请用 search_knowledge 工具搜索 'ReAct Agent 框架'，然后总结它的优缺点"
    print(f"\n📋 任务 2: {task2}\n")
    with collector.trace("知识搜索任务", metadata={"model": "gpt-4o-mini"}) as t2:
        answer2 = run_agent(task2, collector, model="gpt-4o-mini")
    print(f"💬 回答: {answer2[:300]}\n")

    # 回放
    print("\n" + "=" * 60)
    print("🔄 Trace 回放（任务 1）")
    replay_trace(t1, verbose=True)

    print("\n🔄 Trace 回放（任务 2）")
    replay_trace(t2, verbose=False)

    # 对比
    print("\n📈 两个任务对比:")
    cmp = TraceComparator()
    cmp.add(t1)
    cmp.add(t2)
    report = cmp.compare()
    print(report.to_table())

    # 统计
    print(f"\n💾 已保存 {store.count()} 个 Trace 到 real_agent_traces.db")
    store.close()
    print("\n✅ 演示完成！")


if __name__ == "__main__":
    main()
