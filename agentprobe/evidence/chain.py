"""
证据链 — 确保 Agent 产出的数据可追溯到原始命令输出

设计灵感：SOAR capture.py 的核心思想——所有产出数据的命令必须保存原始输出，
报告中的数字必须能追溯到 raw 文件。

用法：
    chain = EvidenceChain(output_dir="results/exp01")
    result = chain.capture("pytest", ["pytest", "tests/", "-v"], expected="passed")
    chain.verify_all()
"""

from __future__ import annotations

import json
import subprocess
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


@dataclass
class CaptureResult:
    """一次命令捕获的结果"""
    tag: str
    command: str
    exit_code: int
    output: str
    elapsed_seconds: float
    log_path: Path
    meta_path: Path
    verified: bool = False


class EvidenceChain:
    """证据链管理器"""

    def __init__(self, output_dir: str | Path):
        self.output_dir = Path(output_dir)
        self.raw_dir = self.output_dir / "raw"
        self.raw_dir.mkdir(parents=True, exist_ok=True)
        self._captures: dict[str, CaptureResult] = {}

    def capture(
        self,
        tag: str,
        command: list[str],
        timeout: int = 300,
        expected: str | None = None,
    ) -> CaptureResult:
        """执行命令并捕获完整输出

        Args:
            tag: 输出标签（如 "pytest", "benchmark"）
            command: 要执行的命令
            timeout: 超时秒数
            expected: 预期输出中包含的字符串（用于快速验证）
        """
        cmd_str = " ".join(command)
        log_path = self.raw_dir / f"{tag}.log"
        meta_path = self.raw_dir / f"{tag}.meta.json"

        start = time.time()
        start_ts = datetime.now(timezone.utc).isoformat()

        try:
            proc = subprocess.run(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=timeout,
            )
            output = proc.stdout
            exit_code = proc.returncode
        except subprocess.TimeoutExpired as e:
            output = e.stdout or ""
            exit_code = -1
        except FileNotFoundError:
            output = f"命令未找到: {command[0]}"
            exit_code = 127

        elapsed = time.time() - start

        # 保存日志
        log_path.write_text(output)

        # 保存元数据
        meta = {
            "tag": tag,
            "command": cmd_str,
            "exit_code": exit_code,
            "start_time": start_ts,
            "elapsed_seconds": round(elapsed, 2),
            "line_count": output.count("\n"),
        }
        meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False))

        result = CaptureResult(
            tag=tag,
            command=cmd_str,
            exit_code=exit_code,
            output=output,
            elapsed_seconds=elapsed,
            log_path=log_path,
            meta_path=meta_path,
        )

        # 快速验证
        if expected:
            result.verified = expected in output

        self._captures[tag] = result
        return result

    def verify(self, tag: str, expected: str) -> bool:
        """验证某次捕获的输出是否包含预期内容"""
        log_path = self.raw_dir / f"{tag}.log"
        if not log_path.exists():
            return False
        content = log_path.read_text()
        found = expected in content
        if tag in self._captures:
            self._captures[tag].verified = found
        return found

    def verify_all(self) -> dict[str, bool]:
        """验证所有捕获的完整性（meta 和 log 是否配对）"""
        results = {}
        for meta_path in self.raw_dir.glob("*.meta.json"):
            tag = meta_path.stem.replace(".meta", "")
            log_path = self.raw_dir / f"{tag}.log"
            results[tag] = log_path.exists()
        return results

    def get_capture(self, tag: str) -> CaptureResult | None:
        """获取某次捕获的结果"""
        return self._captures.get(tag)

    def list_captures(self) -> list[dict[str, Any]]:
        """列出所有捕获记录"""
        captures = []
        for meta_path in sorted(self.raw_dir.glob("*.meta.json")):
            meta = json.loads(meta_path.read_text())
            captures.append(meta)
        return captures

    def summary(self) -> str:
        """生成证据链摘要"""
        captures = self.list_captures()
        if not captures:
            return "证据链为空"

        lines = [f"证据链: {self.output_dir}", f"  记录数: {len(captures)}"]
        for c in captures:
            status = "✅" if c["exit_code"] == 0 else "❌"
            lines.append(f"  {status} [{c['tag']}] {c['command'][:60]} ({c['elapsed_seconds']}s)")
        return "\n".join(lines)
