"""从用户命令行入口验证 ScaleAtlas，所有数据均为临时合成数据。"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[1] / "skills/scale-atlas/scripts/atlas.py"


class AtlasTest(unittest.TestCase):
    """隔离每个样例的项目、Git 索引和上下文。"""

    def setUp(self):
        """为单项测试创建空目录并登记清理。"""
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.root = self.base / "中文 项目"
        self.root.mkdir()
        self.folder = self.root / ".project-context"
        self.profile = self.folder / "profile.md"
        self.ignore = self.root / ".gitignore"
        self.basefile = self.folder / "performance-baseline.md"

    def run_cli(self, cmd="status", data=None, root=None, fail=False):
        """传入命令和可选确认对象，返回解析结果或预期错误。"""
        result = subprocess.run([sys.executable, "-I", "-B", CLI, cmd, root or self.root],
                                input=json.dumps(data).encode(), capture_output=True)
        self.assertEqual(result.returncode, int(fail), result.stderr)
        if fail:
            self.assertNotIn(b"Traceback", result.stderr)
            return result.stderr
        return json.loads(result.stdout)

    def request(self, root=None):
        """基于当前扫描模拟两轮均已完成且业务规模未知。"""
        scan = self.run_cli("scan", root=root)
        return dict(confirmed=True, review=scan["review"], stack=dict(used=[], declared=[], planned=[]),
                    business=dict.fromkeys(scan["business_fields"]))

    def git(self, *args, root=None):
        """只操作指定样例仓库，身份配置仅本命令有效。"""
        subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                        "-c", "commit.gpgsign=false", "-c", "core.hooksPath=disabled-hooks",
                        "-C", root or self.root, *args], capture_output=True, check=True)

    def init(self):
        """初始化有提交的主仓库和默认入口。"""
        self.git("init", "-b", "main")
        (self.root / "main.py").write_text("import redis")
        self.git("add", "--", "main.py")
        self.git("commit", "-m", "sample")

    def test_empty(self):
        """无 Git 项目只在明确确认后出现画像。"""
        self.assertIsNone(self.run_cli()["profile"])
        self.assertEqual(self.run_cli("scan")["findings"], [])
        self.assertEqual(list(self.root.iterdir()), [])
        self.run_cli("apply", self.request())
        self.assertEqual(list(self.folder.iterdir()), [self.profile])
        self.assertIsNone(self.run_cli()["profile"]["business"]["users"])

    def test_structured_targets(self):
        """Confirmed numerical targets and human context are independent."""
        req = self.request()
        req["business"]["users"] = "about 100,000 users"
        req["business"]["target_qps"] = "100-200 estimated; acceptance 150"
        req["business_targets"] = {"users": 100000, "target_qps": 150.5, "online": None}
        self.run_cli("apply", req)
        profile = self.run_cli()["profile"]
        self.assertEqual(profile["business_targets"]["users"]["value"], 100000)
        self.assertEqual(profile["business_targets"]["target_qps"]["value"], 150.5)
        self.assertIsNone(profile["business_targets"]["online"])
        self.assertEqual(self.run_cli()["business_target_status"]["users"], "confirmed")
        patch = dict(confirmed=True, review=self.request()["review"], business={"users": "200000 users"})
        self.run_cli("apply", patch)
        now = self.run_cli()
        self.assertIsNone(now["profile"]["business_targets"]["users"])
        self.assertEqual(now["business_target_status"]["users"], "unconfirmed")
        self.assertEqual(now["profile"]["business_targets"]["target_qps"]["value"], 150.5)
        self.run_cli("apply", dict(confirmed=True, review=self.request()["review"], business_targets={"users": 200000}))
        self.assertEqual(self.run_cli()["profile"]["business_targets"]["users"]["value"], 200000)

    def test_structured_invalid(self):
        """Reject malformed, boolean, fractional count, negative and secret text; no write."""
        for patch in ({"users": True}, {"online": 1.5}, {"target_qps": -1},
                      {"data": 2**54}, {"concurrency": "5"}, {"misc": 5}, {"peak_qps": float("inf")}):
            req = self.request()
            req["business_targets"] = patch
            self.run_cli("apply", req, fail=True)
            self.assertFalse(self.profile.exists())

    def test_legacy_targets(self):
        """A legacy profile is readable, with numbers requiring confirmation."""
        req = self.request()
        req["business"]["users"] = "100000 users"
        self.run_cli("apply", req)
        body = self.profile.read_text(encoding="utf-8")
        start, end = body.index("{"), body.rindex("}") + 1
        obj = json.loads(body[start:end])
        obj.pop("business_targets")
        self.profile.write_text(body[:start]+json.dumps(obj)+body[end:], encoding="utf-8")
        before = self.profile.read_bytes()
        self.assertEqual(self.run_cli()["business_target_status"]["users"], "unconfirmed")
        self.assertEqual(before, self.profile.read_bytes())
        self.run_cli("apply", dict(confirmed=True, review=self.request()["review"], business_targets={"users": 100000}))
        self.assertEqual(self.run_cli()["business_target_status"]["users"], "confirmed")
        body = self.profile.read_text(encoding="utf-8")
        start, end = body.index("{"), body.rindex("}") + 1
        obj = json.loads(body[start:end])
        obj["business"]["users"] = "changed by old client"
        self.profile.write_text(body[:start]+json.dumps(obj)+body[end:], encoding="utf-8")
        before = self.profile.read_bytes()
        self.assertEqual(self.run_cli()["business_target_status"]["users"], "stale")
        self.assertEqual(before, self.profile.read_bytes())
        self.run_cli("apply", dict(confirmed=True, review=self.request()["review"], business_targets={"users": None}))
        self.assertEqual(self.run_cli()["business_target_status"]["users"], "unconfirmed")

    def test_unconfirmed(self):
        """不完整或未批准的输入不写任何资料。"""
        req = self.request()
        self.run_cli("apply", dict(req, confirmed=False), fail=True)
        self.run_cli("apply", dict(req, business={}), fail=True)
        self.assertFalse(self.ignore.exists())

    def test_evidence(self):
        """声明、导入、部署和配置分开输出，不执行目标代码。"""
        data = {"main.py": "from fastapi import FastAPI\nraise RuntimeError('hidden')",
                "requirements.txt": "fastapi==0.115.0\nredis>=5.1",
                "compose.yml": "services:\n  db:\n    image: postgres:16",
                ".env": "REDIS_URL=redis://hidden:private@localhost\nPRIVATE=hidden",
                "application.yml": "redis:\n  password: hidden"}
        for name, value in data.items():
            (self.root / name).write_bytes(value.encode())
        scan = self.run_cli("scan")
        self.assertNotIn("hidden", str(scan))
        rows = scan["findings"]
        self.assertEqual({r["signal"] for r in rows if r["component"] == "Redis"},
                         {"manifest", "env", "config"})
        self.assertTrue(any(r["version"] == "==0.115.0" for r in rows))
        self.assertTrue(any(r["component"] == "PostgreSQL" and r["version"] == "16" for r in rows))
        req = self.request()
        req["stack"]["used"] = [next(i for i, r in enumerate(rows) if r["signal"] == "import")]
        self.run_cli("apply", req)
        self.assertNotIn(b"hidden", self.profile.read_bytes())
        self.assertEqual(self.run_cli()["profile"]["stack"]["used"][0]["path"], "main.py")
        for name, value in data.items():
            self.assertEqual((self.root / name).read_bytes(), value.encode())

    def test_secret(self):
        """拒绝人工粘贴的连接串，错误信息不回显。"""
        req = self.request()
        req["business"]["resources"] = "mysql://user:hidden@host"
        self.assertNotIn(b"hidden", self.run_cli("apply", req, fail=True))
        self.assertFalse(self.profile.exists())

    def test_ignore_and_patch(self):
        """保留忽略文件原字节、技术记录和未更新的业务字段。"""
        self.ignore.write_bytes(b"# keep\r\n*.tmp")
        req = self.request()
        req["stack"]["planned"] = ["消息服务"]
        req["business"]["users"] = "约 100 人"
        self.run_cli("apply", req)
        old = self.run_cli()["profile"]
        patch = dict(review=self.request()["review"], confirmed=True, business={"online": "10"})
        self.run_cli("apply", patch)
        new = self.run_cli()["profile"]
        self.assertEqual(old["stack"], new["stack"])
        self.assertEqual(new["business"]["users"], "约 100 人")
        self.assertEqual(new["business"]["online"], "10")
        self.assertEqual(self.ignore.read_bytes(), b"# keep\r\n*.tmp\r\n/.project-context/\r\n")
        self.run_cli("apply", patch, fail=True)

    def test_stale_scan(self):
        """用户确认期间清单变化时停止写入。"""
        req = self.request()
        (self.root / "package.json").write_text("{}")
        self.run_cli("apply", req, fail=True)
        self.assertFalse(self.profile.exists())

    def test_drift(self):
        """普通源码变化不改变日常指纹，配置和版本差异可见。"""
        self.run_cli("apply", self.request())
        (self.root / "main.py").write_text("print(1)")
        self.assertEqual(self.run_cli()["changed"], [])
        (self.root / "go.mod").write_text("go 1.23")
        self.profile.write_bytes(self.profile.read_bytes().replace(b'"scanner": "1.0"', b'"scanner": "0.9"'))
        status = self.run_cli()
        self.assertEqual(status["changed"], ["go.mod"])
        self.assertTrue(status["scanner_changed"])

    def test_foreign_profile(self):
        """格式未知的已有资料不能被接管。"""
        self.folder.mkdir()
        self.profile.write_bytes(b"private notes")
        self.run_cli("apply", {}, fail=True)
        self.assertEqual(self.profile.read_bytes(), b"private notes")

    def test_hardlink(self):
        """防止通过忽略文件写入其他文件。"""
        other = self.root / "source.py"
        other.write_bytes(b"unchanged")
        os.link(other, self.ignore)
        self.run_cli("apply", {}, fail=True)
        self.assertEqual(other.read_bytes(), b"unchanged")

    def test_tracked(self):
        """拒绝已在索引中的资料，保留原件。"""
        self.git("init")
        self.folder.mkdir()
        self.profile.write_bytes(b"existing")
        self.git("add", "-f", "--", ".project-context/profile.md")
        self.assertIn(b"tracked", self.run_cli(fail=True))
        self.assertEqual(self.profile.read_bytes(), b"existing")

    def test_unborn(self):
        """空 Git 仓库也可初始化。"""
        self.git("init")
        self.run_cli("apply", self.request())
        self.assertEqual(self.run_cli()["head"], "unborn")

    def test_baseline_time(self):
        """无元数据或已过期的基线不可用。"""
        self.folder.mkdir()
        self.basefile.write_text("notes")
        self.assertEqual(self.run_cli()["baseline"], "unverified")
        self.basefile.write_text("commit: abc\nfingerprint: abc\nmeasured_at: 2000-01-01T00:00:00Z\n"
                                 "valid_until: 2001-01-01T00:00:00Z\n")
        self.assertEqual(self.run_cli()["baseline"], "expired")

    def test_worktree(self):
        """跨分支读写主目录，实测同名 clone 隔离与移除后的字节完整性。"""
        self.init()
        linked = self.base / "external"
        clone = self.base / "another" / self.root.name
        self.git("worktree", "add", "-b", "feature", linked)
        self.git("clone", "--no-local", self.root, clone)
        self.run_cli("apply", self.request(linked), linked)
        self.assertFalse((linked / ".project-context").exists())
        self.assertIsNone(self.run_cli(root=clone)["profile"])
        state = self.run_cli()
        self.assertEqual(state["profile"], self.run_cli(root=linked)["profile"])
        history = {self.basefile: (f"commit: {state['head']}\nfingerprint: {state['fingerprint']}\n"
                                   "measured_at: 2020-01-01T00:00:00Z\nvalid_until: 2099-01-01T00:00:00Z\n").encode(),
                   self.folder / "reports/result.bin": b"\x00\xff",
                   self.folder / "test-scripts/test.js": b"original\r\n"}
        for path, content in history.items():
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(content)
        self.assertEqual(self.run_cli(root=linked)["baseline"], "verify_environment_and_workload")
        (linked / "main.py").write_text("import flask")
        self.git("commit", "-am", "change", root=linked)
        scan = self.run_cli("scan", root=linked)
        self.assertEqual(scan["baseline"], "mismatch")
        self.assertIn("Flask", str(scan["findings"]))
        self.assertNotIn("Flask", str(self.run_cli("scan")["findings"]))
        self.run_cli("apply", dict(confirmed=True, review=scan["review"], business={"users": "100"}), linked)
        self.git("worktree", "remove", linked)
        self.assertFalse(linked.exists())
        self.assertEqual(self.run_cli()["profile"]["business"]["users"], "100")
        for path, content in history.items():
            self.assertEqual(path.read_bytes(), content)


    def test_versions(self):
        """保留多段版本约束及客户端身份，不用客户端版本推断服务端。"""
        (self.root / "requirements.txt").write_text("redis>=5.0,<6\npsycopg[binary]==3.2.3\nuvicorn==0.32.0")
        (self.root / "compose.yaml").write_text("services:\n  cache:\n    image: redis:7.2-alpine")
        rows = self.run_cli("scan")["findings"]
        versions = {(r["package"], r["signal"]): r["version"] for r in rows}
        self.assertEqual(versions["redis", "manifest"], ">=5.0,<6")
        self.assertEqual(versions["psycopg", "manifest"], "==3.2.3")
        self.assertEqual(versions["uvicorn", "manifest"], "==0.32.0")
        self.assertEqual(versions["redis", "deploy"], "7.2-alpine")

    def test_compact_manifest(self):
        """单行 JSON 的版本分别归属各依赖，脚本内文本不作证据。"""
        (self.root / "package.json").write_text(json.dumps({
            "scripts": {"test": "redis:123456"},
            "dependencies": {"express": "^5.1.0", "pg": "~8.1.0"},
            "engines": {"node": ">=20"}}))
        rows = self.run_cli("scan")["findings"]
        versions = {r["component"]: r["version"] for r in rows}
        self.assertEqual(versions, {"Express": "^5.1.0", "PostgreSQL": "~8.1.0", "Node.js": ">=20"})

    def test_service_paths(self):
        """同语言不同入口均有相对证据，嵌套仓库不混入。"""
        for name in ("api", "worker", "nested"):
            folder = self.root / name
            folder.mkdir()
            (folder / "main.py").write_text("import redis")
        (self.root / "nested/.git").mkdir()
        rows = self.run_cli("scan")["findings"]
        self.assertEqual({r["path"] for r in rows}, {"api/main.py", "worker/main.py"})

    def test_changed_config_baseline(self):
        """即使 HEAD 未变，部署变化也不能套用原基线。"""
        self.init()
        self.folder.mkdir()
        state = self.run_cli()
        self.basefile.write_text(f"commit: {state['head']}\nfingerprint: {state['fingerprint']}\n"
                                 "measured_at: 2020-01-01T00:00:00Z\nvalid_until: 2099-01-01T00:00:00Z\n")
        (self.root / "Dockerfile").write_text("FROM python:3.13")
        self.assertEqual(self.run_cli()["baseline"], "mismatch")

    def test_no_env_values(self):
        """环境值变动不改变指纹，也不进入报告。"""
        env = self.root / ".env.local"
        env.write_text("REDIS_HOST=one\nPRIVATE_KEY=never_print")
        before = self.run_cli("scan")
        env.write_text("REDIS_HOST=two\nPRIVATE_KEY=changed")
        self.assertEqual(before["review"], self.run_cli("scan")["review"])
        self.assertNotIn("never_print", str(before))

    def test_call(self):
        """客户端调用作为独立推断，禁止回显参数。"""
        (self.root / "main.py").write_text("import psycopg\nconn = psycopg.connect('private-data')")
        rows = self.run_cli("scan")["findings"]
        self.assertNotIn("private-data", str(rows))
        self.assertTrue(any(r["signal"] == "call" and r["confidence"] == "inferred" for r in rows))

    def test_invalid_manifest_status(self):
        """日常只计算指纹，主动扫描才报告格式错误。"""
        (self.root / "package.json").write_text("{invalid")
        self.assertEqual(self.run_cli()["changed"], ["package.json"])
        self.assertIn(b"JSONDecodeError", self.run_cli("scan", fail=True))

    def test_ignore_negation(self):
        """后置反向规则存在时确保整个上下文被忽略。"""
        self.init()
        self.ignore.write_text("/.project-context/\n!/.project-context/\n")
        self.run_cli("apply", self.request())
        self.git("check-ignore", "-q", "--", ".project-context/profile.md")

    def test_reject_linked_context(self):
        """检查真实目录联接或符号链接不能重定向写入。"""
        target = self.base / "unrelated"
        target.mkdir()
        if os.name == "nt":
            subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", self.folder, target],
                           check=True, capture_output=True)
        else:
            self.folder.symlink_to(target, target_is_directory=True)
        self.assertIn(b"unsafe context", self.run_cli("apply", {}, fail=True))
        self.assertFalse(any(target.iterdir()))
