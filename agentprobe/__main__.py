"""
AgentProbe CLI 入口

用法:
    python -m agentprobe serve [--db traces.db] [--port 8420]
    python -m agentprobe replay <trace_id> [--db traces.db] [--verbose]
    python -m agentprobe list [--db traces.db]
"""

import argparse
import sys

from .trace.store import TraceStore
from .replay.cli import replay_from_store


def cmd_serve(args):
    from .web.server import start_server
    start_server(db_path=args.db, port=args.port, open_browser=not args.no_browser)


def cmd_list(args):
    store = TraceStore(args.db)
    traces = store.list_traces(limit=args.limit)
    if not traces:
        print("没有 Trace 记录")
        return
    print(f"{'ID':<18} {'Name':<30} {'Status':<10} {'Duration':<10}")
    print("-" * 70)
    for t in traces:
        dur = f"{t['duration_ms']:.0f}ms" if t['duration_ms'] else "—"
        print(f"{t['trace_id']:<18} {(t['name'] or '—'):<30} {t['status']:<10} {dur:<10}")
    store.close()


def cmd_replay(args):
    store = TraceStore(args.db)
    replay_from_store(store, args.trace_id, verbose=args.verbose)
    store.close()


def main():
    parser = argparse.ArgumentParser(prog="agentprobe", description="Agent 可观测性与评估框架")
    parser.add_argument("--db", default="traces.db", help="SQLite 数据库路径")
    sub = parser.add_subparsers(dest="command")

    # serve
    p_serve = sub.add_parser("serve", help="启动 Web Dashboard")
    p_serve.add_argument("--port", type=int, default=8420, help="端口号")
    p_serve.add_argument("--no-browser", action="store_true", help="不自动打开浏览器")

    # list
    p_list = sub.add_parser("list", help="列出所有 Trace")
    p_list.add_argument("--limit", type=int, default=50)

    # replay
    p_replay = sub.add_parser("replay", help="回放指定 Trace")
    p_replay.add_argument("trace_id", help="Trace ID")
    p_replay.add_argument("--verbose", "-v", action="store_true")

    args = parser.parse_args()
    if args.command == "serve":
        cmd_serve(args)
    elif args.command == "list":
        cmd_list(args)
    elif args.command == "replay":
        cmd_replay(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
