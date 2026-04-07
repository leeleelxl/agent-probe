"""评估模块测试"""

from agentprobe.trace import Trace, Span, SpanKind
from agentprobe.evaluate import TraceComparator


class TestTraceComparator:
    def _make_trace(self, name: str, llm_count: int, tool_count: int,
                    tokens_per_call: int = 100) -> Trace:
        t = Trace(name=name)
        for i in range(llm_count):
            s = Span(kind=SpanKind.LLM_CALL, name=f"llm_{i}",
                     model="test", token_usage={"input": tokens_per_call, "output": tokens_per_call // 2})
            s.finish()
            t.add_span(s)
        for i in range(tool_count):
            s = Span(kind=SpanKind.TOOL_CALL, name=f"tool_{i}", tool_name=f"tool_{i}")
            s.finish()
            t.add_span(s)
        t.finish()
        return t

    def test_compare_two(self):
        cmp = TraceComparator()
        cmp.add(self._make_trace("prompt_v1", llm_count=3, tool_count=2, tokens_per_call=100))
        cmp.add(self._make_trace("prompt_v2", llm_count=2, tool_count=1, tokens_per_call=50))

        report = cmp.compare()
        assert len(report.metrics) == 2
        assert report.metrics[0].trace_name == "prompt_v1"
        assert report.metrics[0].llm_calls == 3
        assert report.metrics[0].total_input_tokens == 300
        assert report.metrics[1].llm_calls == 2
        assert report.metrics[1].total_input_tokens == 100

    def test_table_output(self):
        cmp = TraceComparator()
        cmp.add(self._make_trace("A", 2, 1))
        cmp.add(self._make_trace("B", 3, 2))
        report = cmp.compare()
        table = report.to_table()
        assert "A" in table
        assert "B" in table

    def test_winner(self):
        cmp = TraceComparator()
        cmp.add(self._make_trace("slow", 5, 3, tokens_per_call=200))
        cmp.add(self._make_trace("fast", 2, 1, tokens_per_call=50))
        report = cmp.compare()
        winner = report.winner("total_input_tokens", lower_is_better=True)
        assert winner is not None
        assert winner.trace_name == "fast"
