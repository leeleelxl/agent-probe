"""证据链模块测试"""

import tempfile
from pathlib import Path

from agentprobe.evidence import EvidenceChain


class TestEvidenceChain:
    def test_capture_success(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            chain = EvidenceChain(tmpdir)
            result = chain.capture("echo_test", ["echo", "hello world"])
            assert result.exit_code == 0
            assert "hello world" in result.output
            assert result.log_path.exists()
            assert result.meta_path.exists()

    def test_capture_with_expected(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            chain = EvidenceChain(tmpdir)
            result = chain.capture("check", ["echo", "PASSED"], expected="PASSED")
            assert result.verified is True

            result2 = chain.capture("check2", ["echo", "ok"], expected="FAILED")
            assert result2.verified is False

    def test_verify(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            chain = EvidenceChain(tmpdir)
            chain.capture("mytest", ["echo", "all tests passed"])
            assert chain.verify("mytest", "all tests passed") is True
            assert chain.verify("mytest", "something else") is False

    def test_verify_all(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            chain = EvidenceChain(tmpdir)
            chain.capture("t1", ["echo", "a"])
            chain.capture("t2", ["echo", "b"])
            results = chain.verify_all()
            assert results == {"t1": True, "t2": True}

    def test_list_captures(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            chain = EvidenceChain(tmpdir)
            chain.capture("first", ["echo", "1"])
            chain.capture("second", ["echo", "2"])
            captures = chain.list_captures()
            assert len(captures) == 2
            tags = [c["tag"] for c in captures]
            assert "first" in tags
            assert "second" in tags

    def test_command_not_found(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            chain = EvidenceChain(tmpdir)
            result = chain.capture("bad", ["nonexistent_command_xyz"])
            assert result.exit_code == 127
