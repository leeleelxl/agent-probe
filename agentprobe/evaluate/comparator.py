"""
Trace 对比评估器 — 对比不同 Agent/Prompt/配置在同一任务上的表现

用途：
- A/B 测试不同 prompt 策略
- 对比不同模型的工具调用准确率
- 评估优化前后的 token 效率
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..trace.models import Trace, SpanKind


@dataclass
class ComparisonMetrics:
    """单个 Trace 的评估指标"""
    trace_id: str
    trace_name: str
    total_spans: int = 0
    llm_calls: int = 0
    tool_calls: int = 0
    errors: int = 0
    total_duration_ms: float = 0
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    avg_llm_latency_ms: float = 0
    tool_success_rate: float = 0


@dataclass
class ComparisonReport:
    """多个 Trace 的对比报告"""
    metrics: list[ComparisonMetrics] = field(default_factory=list)

    def to_table(self) -> str:
        """生成对比表格"""
        if not self.metrics:
            return "无数据"

        headers = [
            "Trace", "步骤", "LLM调用", "工具调用", "错误",
            "耗时", "输入Token", "输出Token", "LLM延迟", "工具成功率"
        ]
        rows = []
        for m in self.metrics:
            rows.append([
                m.trace_name[:20],
                str(m.total_spans),
                str(m.llm_calls),
                str(m.tool_calls),
                str(m.errors),
                f"{m.total_duration_ms:.0f}ms",
                str(m.total_input_tokens),
                str(m.total_output_tokens),
                f"{m.avg_llm_latency_ms:.0f}ms",
                f"{m.tool_success_rate:.0%}",
            ])

        # 计算列宽
        col_widths = [len(h) for h in headers]
        for row in rows:
            for i, cell in enumerate(row):
                col_widths[i] = max(col_widths[i], len(cell))

        # 格式化
        def _fmt_row(cells: list[str]) -> str:
            return " | ".join(c.ljust(col_widths[i]) for i, c in enumerate(cells))

        lines = [_fmt_row(headers)]
        lines.append("-+-".join("-" * w for w in col_widths))
        for row in rows:
            lines.append(_fmt_row(row))

        return "\n".join(lines)

    def winner(self, metric: str = "total_duration_ms", lower_is_better: bool = True) -> ComparisonMetrics | None:
        """返回指定指标上的最优 Trace"""
        if not self.metrics:
            return None
        return min(self.metrics, key=lambda m: getattr(m, metric)) if lower_is_better \
            else max(self.metrics, key=lambda m: getattr(m, metric))


class TraceComparator:
    """Trace 对比器"""

    def __init__(self):
        self._traces: list[Trace] = []

    def add(self, trace: Trace):
        """添加一个 Trace 进行对比"""
        self._traces.append(trace)

    def compare(self) -> ComparisonReport:
        """执行对比，生成报告"""
        report = ComparisonReport()

        for trace in self._traces:
            llm_spans = trace.llm_calls
            tool_spans = trace.tool_calls
            error_spans = trace.errors

            # 工具成功率
            tool_success = sum(1 for s in tool_spans if s.status == "ok")
            tool_rate = tool_success / len(tool_spans) if tool_spans else 1.0

            # LLM 平均延迟
            llm_durations = [s.duration_ms for s in llm_spans if s.duration_ms]
            avg_llm = sum(llm_durations) / len(llm_durations) if llm_durations else 0

            tokens = trace.total_tokens
            metrics = ComparisonMetrics(
                trace_id=trace.trace_id,
                trace_name=trace.name or trace.trace_id,
                total_spans=len(trace.spans),
                llm_calls=len(llm_spans),
                tool_calls=len(tool_spans),
                errors=len(error_spans),
                total_duration_ms=trace.duration_ms or 0,
                total_input_tokens=tokens["input"],
                total_output_tokens=tokens["output"],
                avg_llm_latency_ms=avg_llm,
                tool_success_rate=tool_rate,
            )
            report.metrics.append(metrics)

        return report
