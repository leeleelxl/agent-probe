"""
Trace 数据模型 — Agent 执行过程的结构化表示

核心概念：
- Trace: 一次完整的 Agent 任务执行
- Span: Trace 中的一个步骤（LLM 调用、Tool 调用、决策等）
- SpanKind: 步骤类型
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class SpanKind(str, Enum):
    """Agent 执行步骤的类型"""
    LLM_CALL = "llm_call"           # LLM 推理调用
    TOOL_CALL = "tool_call"         # 工具/函数调用
    TOOL_RESULT = "tool_result"     # 工具返回结果
    DECISION = "decision"           # Agent 决策点
    ERROR = "error"                 # 错误/异常
    USER_INPUT = "user_input"       # 用户输入
    AGENT_OUTPUT = "agent_output"   # Agent 最终输出
    SUB_AGENT = "sub_agent"         # 子 Agent 调用


@dataclass
class Span:
    """Trace 中的一个执行步骤"""
    span_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    parent_id: str | None = None
    kind: SpanKind = SpanKind.LLM_CALL
    name: str = ""
    start_time: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    end_time: datetime | None = None
    duration_ms: float | None = None

    # 输入输出
    input_data: dict[str, Any] = field(default_factory=dict)
    output_data: dict[str, Any] = field(default_factory=dict)

    # LLM 特有字段
    model: str | None = None
    token_usage: dict[str, int] | None = None  # {"input": N, "output": M}

    # Tool 特有字段
    tool_name: str | None = None
    tool_args: dict[str, Any] | None = None
    tool_result: Any = None

    # 元数据
    metadata: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    status: str = "ok"  # ok, error, timeout

    def finish(self, output: dict[str, Any] | None = None, error: str | None = None):
        """标记步骤完成"""
        self.end_time = datetime.now(timezone.utc)
        self.duration_ms = (self.end_time - self.start_time).total_seconds() * 1000
        if output:
            self.output_data = output
        if error:
            self.error = error
            self.status = "error"

    def to_dict(self) -> dict[str, Any]:
        """序列化为字典"""
        d = {
            "span_id": self.span_id,
            "parent_id": self.parent_id,
            "kind": self.kind.value,
            "name": self.name,
            "start_time": self.start_time.isoformat(),
            "end_time": self.end_time.isoformat() if self.end_time else None,
            "duration_ms": self.duration_ms,
            "status": self.status,
        }
        if self.input_data:
            d["input_data"] = self.input_data
        if self.output_data:
            d["output_data"] = self.output_data
        if self.model:
            d["model"] = self.model
        if self.token_usage:
            d["token_usage"] = self.token_usage
        if self.tool_name:
            d["tool_name"] = self.tool_name
        if self.tool_args:
            d["tool_args"] = self.tool_args
        if self.tool_result is not None:
            d["tool_result"] = self.tool_result
        if self.error:
            d["error"] = self.error
        if self.metadata:
            d["metadata"] = self.metadata
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Span:
        """从字典反序列化"""
        span = cls(
            span_id=d["span_id"],
            parent_id=d.get("parent_id"),
            kind=SpanKind(d["kind"]),
            name=d.get("name", ""),
            start_time=datetime.fromisoformat(d["start_time"]),
            status=d.get("status", "ok"),
        )
        if d.get("end_time"):
            span.end_time = datetime.fromisoformat(d["end_time"])
        span.duration_ms = d.get("duration_ms")
        span.input_data = d.get("input_data", {})
        span.output_data = d.get("output_data", {})
        span.model = d.get("model")
        span.token_usage = d.get("token_usage")
        span.tool_name = d.get("tool_name")
        span.tool_args = d.get("tool_args")
        span.tool_result = d.get("tool_result")
        span.error = d.get("error")
        span.metadata = d.get("metadata", {})
        return span


@dataclass
class Trace:
    """一次完整的 Agent 任务执行记录"""
    trace_id: str = field(default_factory=lambda: uuid.uuid4().hex[:16])
    name: str = ""
    start_time: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    end_time: datetime | None = None
    spans: list[Span] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    status: str = "running"  # running, completed, failed

    def add_span(self, span: Span) -> Span:
        """添加一个执行步骤"""
        self.spans.append(span)
        return span

    def finish(self, status: str = "completed"):
        """标记 Trace 完成"""
        self.end_time = datetime.now(timezone.utc)
        self.status = status

    @property
    def duration_ms(self) -> float | None:
        if self.end_time:
            return (self.end_time - self.start_time).total_seconds() * 1000
        return None

    @property
    def total_tokens(self) -> dict[str, int]:
        """统计总 token 消耗"""
        total = {"input": 0, "output": 0}
        for span in self.spans:
            if span.token_usage:
                total["input"] += span.token_usage.get("input", 0)
                total["output"] += span.token_usage.get("output", 0)
        return total

    @property
    def tool_calls(self) -> list[Span]:
        """获取所有工具调用"""
        return [s for s in self.spans if s.kind == SpanKind.TOOL_CALL]

    @property
    def llm_calls(self) -> list[Span]:
        """获取所有 LLM 调用"""
        return [s for s in self.spans if s.kind == SpanKind.LLM_CALL]

    @property
    def errors(self) -> list[Span]:
        """获取所有错误"""
        return [s for s in self.spans if s.status == "error"]

    def to_dict(self) -> dict[str, Any]:
        return {
            "trace_id": self.trace_id,
            "name": self.name,
            "start_time": self.start_time.isoformat(),
            "end_time": self.end_time.isoformat() if self.end_time else None,
            "duration_ms": self.duration_ms,
            "status": self.status,
            "total_tokens": self.total_tokens,
            "span_count": len(self.spans),
            "metadata": self.metadata,
            "spans": [s.to_dict() for s in self.spans],
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Trace:
        trace = cls(
            trace_id=d["trace_id"],
            name=d.get("name", ""),
            start_time=datetime.fromisoformat(d["start_time"]),
            status=d.get("status", "completed"),
            metadata=d.get("metadata", {}),
        )
        if d.get("end_time"):
            trace.end_time = datetime.fromisoformat(d["end_time"])
        trace.spans = [Span.from_dict(s) for s in d.get("spans", [])]
        return trace

    def summary(self) -> str:
        """生成 Trace 摘要"""
        lines = [
            f"Trace: {self.name or self.trace_id}",
            f"  状态: {self.status}",
            f"  耗时: {self.duration_ms:.0f}ms" if self.duration_ms else "  耗时: 进行中",
            f"  步骤: {len(self.spans)} 个",
            f"  LLM 调用: {len(self.llm_calls)} 次",
            f"  工具调用: {len(self.tool_calls)} 次",
            f"  错误: {len(self.errors)} 个",
            f"  Token: input={self.total_tokens['input']}, output={self.total_tokens['output']}",
        ]
        return "\n".join(lines)
