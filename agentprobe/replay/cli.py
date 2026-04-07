"""
Trace 回放器 — 在终端中可视化 Agent 执行过程

支持：
- 按时间线展示每个 Span
- 彩色标记不同类型的步骤
- 展示 token 消耗和耗时
- 树状展示父子关系
"""

from __future__ import annotations

from ..trace.models import Trace, Span, SpanKind
from ..trace.store import TraceStore


# ANSI 颜色
COLORS = {
    SpanKind.LLM_CALL: "\033[36m",      # 青色
    SpanKind.TOOL_CALL: "\033[33m",      # 黄色
    SpanKind.TOOL_RESULT: "\033[32m",    # 绿色
    SpanKind.DECISION: "\033[35m",       # 紫色
    SpanKind.ERROR: "\033[31m",          # 红色
    SpanKind.USER_INPUT: "\033[34m",     # 蓝色
    SpanKind.AGENT_OUTPUT: "\033[37m",   # 白色
    SpanKind.SUB_AGENT: "\033[33;1m",    # 亮黄
}
RESET = "\033[0m"
DIM = "\033[2m"
BOLD = "\033[1m"


def _format_duration(ms: float | None) -> str:
    if ms is None:
        return "—"
    if ms < 1000:
        return f"{ms:.0f}ms"
    return f"{ms/1000:.1f}s"


def _format_tokens(usage: dict[str, int] | None) -> str:
    if not usage:
        return ""
    return f" [tokens: {usage.get('input', 0)}→{usage.get('output', 0)}]"


def _truncate(s: str, max_len: int = 80) -> str:
    s = s.replace("\n", "\\n")
    if len(s) > max_len:
        return s[:max_len - 3] + "..."
    return s


def replay_trace(trace: Trace, verbose: bool = False):
    """在终端回放一个 Trace"""
    print(f"\n{BOLD}{'='*60}{RESET}")
    print(f"{BOLD}Trace: {trace.name or trace.trace_id}{RESET}")
    print(f"  状态: {trace.status} | 耗时: {_format_duration(trace.duration_ms)}")
    print(f"  步骤: {len(trace.spans)} | LLM: {len(trace.llm_calls)} | 工具: {len(trace.tool_calls)}")
    tokens = trace.total_tokens
    print(f"  Token: input={tokens['input']}, output={tokens['output']}")
    print(f"{BOLD}{'='*60}{RESET}\n")

    # 构建 parent→children 映射
    children: dict[str | None, list[Span]] = {}
    for span in trace.spans:
        children.setdefault(span.parent_id, []).append(span)

    # 递归打印
    def _print_span(span: Span, depth: int = 0):
        indent = "  " * depth
        color = COLORS.get(span.kind, "")
        status_icon = "✅" if span.status == "ok" else "❌"
        duration = _format_duration(span.duration_ms)
        tokens_str = _format_tokens(span.token_usage)

        # 主行
        print(f"{indent}{status_icon} {color}[{span.kind.value}]{RESET} {BOLD}{span.name}{RESET}"
              f" {DIM}{duration}{tokens_str}{RESET}")

        # 详细信息
        if verbose:
            if span.tool_name:
                args_str = _truncate(str(span.tool_args or {}))
                print(f"{indent}   参数: {args_str}")
            if span.tool_result is not None:
                result_str = _truncate(str(span.tool_result))
                print(f"{indent}   结果: {result_str}")
            if span.input_data and span.kind == SpanKind.LLM_CALL:
                input_str = _truncate(str(span.input_data))
                print(f"{indent}   输入: {DIM}{input_str}{RESET}")
            if span.output_data and span.kind == SpanKind.LLM_CALL:
                output_str = _truncate(str(span.output_data))
                print(f"{indent}   输出: {DIM}{output_str}{RESET}")
            if span.error:
                print(f"{indent}   {COLORS[SpanKind.ERROR]}错误: {span.error}{RESET}")

        # 递归打印子 Span
        for child in children.get(span.span_id, []):
            _print_span(child, depth + 1)

    # 从根节点开始
    roots = children.get(None, [])
    for span in roots:
        _print_span(span)

    print(f"\n{DIM}{'─'*60}{RESET}")


def replay_from_store(store: TraceStore, trace_id: str, verbose: bool = False):
    """从存储中加载并回放 Trace"""
    trace = store.get(trace_id)
    if trace is None:
        print(f"❌ Trace 不存在: {trace_id}")
        return
    replay_trace(trace, verbose=verbose)
