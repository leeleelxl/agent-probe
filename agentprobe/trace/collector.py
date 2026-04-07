"""
Trace 收集器 — 自动捕获 Agent 执行过程

核心设计：通过装饰器和上下文管理器，零侵入地捕获 Agent 的 LLM 调用和工具调用。
"""

from __future__ import annotations

import functools
import time
from contextlib import contextmanager
from typing import Any, Callable

from .models import Trace, Span, SpanKind
from .store import TraceStore


class TraceCollector:
    """Agent 执行追踪收集器"""

    def __init__(self, store: TraceStore | None = None, auto_save: bool = True):
        self._store = store
        self._auto_save = auto_save
        self._active_trace: Trace | None = None
        self._span_stack: list[Span] = []

    @property
    def active_trace(self) -> Trace | None:
        return self._active_trace

    @contextmanager
    def trace(self, name: str = "", metadata: dict[str, Any] | None = None):
        """开始一个新的 Trace（上下文管理器）

        用法：
            collector = TraceCollector(store)
            with collector.trace("my_task") as t:
                # Agent 执行逻辑
                pass
        """
        t = Trace(name=name, metadata=metadata or {})
        self._active_trace = t
        try:
            yield t
            t.finish("completed")
        except Exception as e:
            t.finish("failed")
            # 记录顶层错误
            error_span = Span(
                kind=SpanKind.ERROR,
                name=f"unhandled_error: {type(e).__name__}",
                error=str(e),
                status="error",
            )
            error_span.finish()
            t.add_span(error_span)
            raise
        finally:
            if self._store and self._auto_save:
                self._store.save(t)
            self._active_trace = None
            self._span_stack.clear()

    @contextmanager
    def span(self, kind: SpanKind, name: str = "", **kwargs):
        """记录一个执行步骤（上下文管理器）

        用法：
            with collector.span(SpanKind.TOOL_CALL, name="search", tool_name="web_search"):
                result = web_search(query)
        """
        if not self._active_trace:
            # 没有活跃 trace 时，静默跳过
            yield None
            return

        s = Span(
            kind=kind,
            name=name,
            parent_id=self._span_stack[-1].span_id if self._span_stack else None,
            **kwargs,
        )
        self._span_stack.append(s)
        try:
            yield s
            if s.end_time is None:
                s.finish()
        except Exception as e:
            s.finish(error=str(e))
            raise
        finally:
            self._active_trace.add_span(s)
            self._span_stack.pop()

    def record_llm_call(
        self,
        model: str,
        input_messages: list[dict] | str,
        output_text: str,
        token_usage: dict[str, int] | None = None,
        duration_ms: float | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> Span | None:
        """直接记录一次 LLM 调用（非上下文管理器方式）"""
        if not self._active_trace:
            return None

        s = Span(
            kind=SpanKind.LLM_CALL,
            name=f"llm:{model}",
            model=model,
            input_data={"messages": input_messages} if isinstance(input_messages, list)
                else {"prompt": input_messages},
            output_data={"text": output_text},
            token_usage=token_usage,
            metadata=metadata or {},
        )
        s.finish()
        if duration_ms is not None:
            s.duration_ms = duration_ms
        self._active_trace.add_span(s)
        return s

    def record_tool_call(
        self,
        tool_name: str,
        args: dict[str, Any],
        result: Any = None,
        error: str | None = None,
        duration_ms: float | None = None,
    ) -> Span | None:
        """直接记录一次工具调用"""
        if not self._active_trace:
            return None

        s = Span(
            kind=SpanKind.TOOL_CALL,
            name=f"tool:{tool_name}",
            tool_name=tool_name,
            tool_args=args,
            tool_result=result,
        )
        s.finish(error=error)
        if duration_ms is not None:
            s.duration_ms = duration_ms
        self._active_trace.add_span(s)
        return s

    def track_tool(self, tool_name: str | None = None):
        """装饰器：自动追踪函数作为工具调用

        用法：
            @collector.track_tool()
            def web_search(query: str) -> str:
                ...
        """
        def decorator(func: Callable) -> Callable:
            name = tool_name or func.__name__

            @functools.wraps(func)
            def wrapper(*args, **kwargs):
                call_args = {
                    **{f"arg_{i}": v for i, v in enumerate(args)},
                    **kwargs,
                }
                start = time.time()
                try:
                    result = func(*args, **kwargs)
                    elapsed = (time.time() - start) * 1000
                    self.record_tool_call(name, call_args, result=result, duration_ms=elapsed)
                    return result
                except Exception as e:
                    elapsed = (time.time() - start) * 1000
                    self.record_tool_call(name, call_args, error=str(e), duration_ms=elapsed)
                    raise

            return wrapper
        return decorator
