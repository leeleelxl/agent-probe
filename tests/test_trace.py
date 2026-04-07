"""Trace 核心模块测试"""

import tempfile
from pathlib import Path

from agentprobe.trace import Trace, Span, SpanKind, TraceStore, TraceCollector


class TestSpan:
    def test_create_and_finish(self):
        s = Span(kind=SpanKind.TOOL_CALL, name="test_tool", tool_name="search")
        assert s.status == "ok"
        assert s.end_time is None

        s.finish(output={"result": "found"})
        assert s.end_time is not None
        assert s.duration_ms is not None
        assert s.output_data == {"result": "found"}

    def test_finish_with_error(self):
        s = Span(kind=SpanKind.TOOL_CALL, name="bad_tool")
        s.finish(error="connection refused")
        assert s.status == "error"
        assert s.error == "connection refused"

    def test_serialization(self):
        s = Span(kind=SpanKind.LLM_CALL, name="gpt", model="gpt-4",
                 token_usage={"input": 100, "output": 50})
        s.finish()
        d = s.to_dict()
        s2 = Span.from_dict(d)
        assert s2.span_id == s.span_id
        assert s2.model == "gpt-4"
        assert s2.token_usage == {"input": 100, "output": 50}


class TestTrace:
    def test_lifecycle(self):
        t = Trace(name="test_task")
        assert t.status == "running"

        t.add_span(Span(kind=SpanKind.LLM_CALL, name="call1",
                        token_usage={"input": 10, "output": 20}))
        t.add_span(Span(kind=SpanKind.TOOL_CALL, name="tool1", tool_name="search"))

        t.finish()
        assert t.status == "completed"
        assert t.duration_ms is not None
        assert len(t.spans) == 2
        assert len(t.llm_calls) == 1
        assert len(t.tool_calls) == 1

    def test_total_tokens(self):
        t = Trace(name="token_test")
        t.add_span(Span(kind=SpanKind.LLM_CALL, token_usage={"input": 100, "output": 50}))
        t.add_span(Span(kind=SpanKind.LLM_CALL, token_usage={"input": 200, "output": 100}))
        tokens = t.total_tokens
        assert tokens["input"] == 300
        assert tokens["output"] == 150

    def test_serialization_roundtrip(self):
        t = Trace(name="roundtrip")
        t.add_span(Span(kind=SpanKind.LLM_CALL, name="c1", model="claude",
                        token_usage={"input": 50, "output": 25}))
        t.finish()
        d = t.to_dict()
        t2 = Trace.from_dict(d)
        assert t2.trace_id == t.trace_id
        assert len(t2.spans) == 1
        assert t2.spans[0].model == "claude"


class TestTraceStore:
    def test_save_and_get(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "test.db"
            with TraceStore(db_path) as store:
                t = Trace(name="store_test")
                t.add_span(Span(kind=SpanKind.TOOL_CALL, name="tool"))
                t.finish()
                store.save(t)

                loaded = store.get(t.trace_id)
                assert loaded is not None
                assert loaded.name == "store_test"
                assert len(loaded.spans) == 1

    def test_list_and_count(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "test.db"
            with TraceStore(db_path) as store:
                for i in range(5):
                    t = Trace(name=f"trace_{i}")
                    t.finish("completed" if i % 2 == 0 else "failed")
                    store.save(t)

                assert store.count() == 5
                assert store.count("completed") == 3
                assert store.count("failed") == 2

                traces = store.list_traces(limit=3)
                assert len(traces) == 3

    def test_delete(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "test.db"
            with TraceStore(db_path) as store:
                t = Trace(name="to_delete")
                t.finish()
                store.save(t)
                assert store.delete(t.trace_id) is True
                assert store.get(t.trace_id) is None


class TestTraceCollector:
    def test_context_manager(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            store = TraceStore(Path(tmpdir) / "test.db")
            collector = TraceCollector(store=store)

            with collector.trace("my_task") as t:
                collector.record_llm_call(
                    model="claude-3",
                    input_messages="hello",
                    output_text="hi there",
                    token_usage={"input": 10, "output": 5},
                )
                collector.record_tool_call(
                    tool_name="search",
                    args={"query": "test"},
                    result="found it",
                )

            assert t.status == "completed"
            assert len(t.spans) == 2

            # 验证已持久化
            loaded = store.get(t.trace_id)
            assert loaded is not None
            assert len(loaded.spans) == 2
            store.close()

    def test_error_handling(self):
        collector = TraceCollector()
        try:
            with collector.trace("failing_task") as t:
                collector.record_llm_call("model", "input", "output")
                raise ValueError("something went wrong")
        except ValueError:
            pass

        assert t.status == "failed"
        assert len(t.errors) == 1

    def test_track_tool_decorator(self):
        collector = TraceCollector()

        @collector.track_tool()
        def add(a: int, b: int) -> int:
            return a + b

        with collector.trace("decorator_test"):
            result = add(1, 2)

        assert result == 3
        assert len(collector.active_trace or []) == 0  # trace 已结束
