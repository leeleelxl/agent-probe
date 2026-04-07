"""
AgentProbe 基本用法演示

展示如何追踪一个简单 Agent 的执行过程，包括 LLM 调用和工具调用。
"""

import sys
sys.path.insert(0, ".")

from agentprobe.trace import TraceCollector, TraceStore, SpanKind
from agentprobe.evidence import EvidenceChain
from agentprobe.replay import replay_trace
from agentprobe.evaluate import TraceComparator


def simulate_agent(collector: TraceCollector, name: str, steps: int = 3):
    """模拟一个 Agent 执行任务"""
    with collector.trace(name) as t:
        # 模拟用户输入
        with collector.span(SpanKind.USER_INPUT, name="user_query"):
            pass  # 用户说了些什么

        for i in range(steps):
            # 模拟 LLM 思考
            collector.record_llm_call(
                model="claude-3-sonnet",
                input_messages=f"Step {i}: What tool should I use?",
                output_text=f"I should use tool_{i}",
                token_usage={"input": 50 + i * 10, "output": 20 + i * 5},
            )
            # 模拟工具调用
            collector.record_tool_call(
                tool_name=f"tool_{i}",
                args={"query": f"search_{i}"},
                result=f"result_{i}",
                duration_ms=100 + i * 50,
            )

        # 模拟最终输出
        collector.record_llm_call(
            model="claude-3-sonnet",
            input_messages="Summarize results",
            output_text="Here is the final answer...",
            token_usage={"input": 200, "output": 100},
        )

    return t


def main():
    print("=" * 60)
    print("AgentProbe 基本用法演示")
    print("=" * 60)

    # 1. 创建存储和收集器
    store = TraceStore("demo_traces.db")
    collector = TraceCollector(store=store)

    # 2. 模拟两个不同策略的 Agent
    print("\n📊 模拟 Agent 执行...\n")
    trace_a = simulate_agent(collector, "策略A: 多步搜索", steps=4)
    trace_b = simulate_agent(collector, "策略B: 精简搜索", steps=2)

    # 3. 回放 Trace
    print("\n🔄 回放 Trace（策略A）:")
    replay_trace(trace_a, verbose=True)

    print("\n🔄 回放 Trace（策略B）:")
    replay_trace(trace_b, verbose=False)

    # 4. 对比评估
    print("\n📈 对比评估:")
    comparator = TraceComparator()
    comparator.add(trace_a)
    comparator.add(trace_b)
    report = comparator.compare()
    print(report.to_table())

    winner = report.winner("total_input_tokens")
    if winner:
        print(f"\n🏆 Token 效率最优: {winner.trace_name}")

    # 5. 证据链演示
    print("\n\n🔗 证据链演示:")
    chain = EvidenceChain("demo_evidence")
    result = chain.capture("version_check", ["python", "--version"])
    print(f"  捕获结果: exit={result.exit_code}, output={result.output.strip()}")
    print(chain.summary())

    # 6. 从存储查询
    print(f"\n💾 存储统计: {store.count()} 个 Trace")
    for t in store.list_traces():
        print(f"  - {t['name']} ({t['status']})")

    store.close()
    print("\n✅ 演示完成！")


if __name__ == "__main__":
    main()
