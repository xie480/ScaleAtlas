"""ScaleAtlas 命令行。只处理本地证据与用户确认的画像。"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
from datetime import datetime, timezone

VERSION = "1.0"
CONTEXT = ".project-context"
RULE = f"/{CONTEXT}/"
LIMIT = 1024 * 1024
SKIP = set(".git .hg .svn node_modules vendor .venv venv dist build target __pycache__ .gradle .next .idea .codex".split()) | {CONTEXT}
LANG = {
    ".py": "Python", ".js": "JavaScript", ".ts": "TypeScript", ".tsx": "TypeScript",
    ".jsx": "JavaScript", ".go": "Go", ".java": "Java", ".kt": "Kotlin",
    ".rs": "Rust", ".cs": "C#", ".php": "PHP", ".rb": "Ruby",
    ".cpp": "C++", ".vue": "Vue", ".mjs": "JavaScript",
}
MANIFEST = set(("package.json pyproject.toml requirements.txt go.mod pom.xml build.gradle "
                "build.gradle.kts cargo.toml gemfile composer.json .nvmrc .python-version").split())
LOCK = set("package-lock.json pnpm-lock.yaml yarn.lock poetry.lock uv.lock go.sum cargo.lock".split())
# 仅输出固定词表中的组件，避免把任意包名、镜像地址、变量和值带到画像。
ALIASES = {
    "Node.js": "node|nodejs", "Spring Boot": "spring-boot|springframework.boot|springapplication",
    "Redis": "redis|ioredis|jedis|lettuce|spring-boot-starter-data-redis",
    "PostgreSQL": "postgres|postgresql|pg|psycopg|psycopg2|asyncpg",
    "MongoDB": "mongo|mongodb|mongoose|pymongo", "RabbitMQ": "rabbitmq|amqplib|pika",
    "Kafka": "kafka|kafkajs|kafka-python", "MySQL": "mysql|mysql2|pymysql",
    "Uvicorn": "uvicorn", "FastAPI": "fastapi", "Django": "django", "Flask": "flask", "Express": "express",
    "React": "react", "Vue": "vue", "Next.js": "next", "Python": "python",
    "Java": "java|openjdk|eclipse-temurin", "Go": "go|golang", "SQLite": "sqlite|sqlite3",
    "Nginx": "nginx", "Elasticsearch": "elasticsearch", "SQLAlchemy": "sqlalchemy",
}
COMPONENTS = {
    name: re.compile(r"(?<![\w-])(?:" + aliases.replace(".", r"\.") + r")(?![\w-])", re.I)
    for name, aliases in ALIASES.items()
}
VERSION_RE = r"[~^<>=!]{0,2}\d{1,4}(?:\.\d{1,4}){0,3}(?![\w.])"
DECLARATION = re.compile(
    r"""(?:\[[\w, -]+\])?['"]?\s*:?\s*['"]?v?("""
    + VERSION_RE + r"(?:(?:\s*,\s*|\s+(?=[<>]))" + VERSION_RE + r")*"
    + r"(?:-(?:alpine|slim|bookworm|bullseye)(?:\d+(?:\.\d+)*)?)?)(?![\w.-])"
)
IMPORT = re.compile(r"""^\s*(?:from\s+|import\s+|(?:const|let|var)\s+.{1,80}require\(|using\s+|use\s+)(.{1,250})""")
BUSINESS = "audience deployment users online concurrency peak_qps target_qps data latency reliability consistency resources cost".split()
TARGET_UNITS = {"users": "users", "online": "users", "concurrency": "in_flight_requests",
                "peak_qps": "requests_per_second", "target_qps": "requests_per_second", "data": "rows"}
MAX_TARGET = 2 ** 53 - 1  # Exact JSON integer range across runtimes.


def digest(data):
    """返回字节串的 SHA-256，供版本比对。"""
    return hashlib.sha256(data).hexdigest()


def token(obj):
    """对结构化对象稳定编码并生成复核标识。"""
    return digest(json.dumps(obj, sort_keys=True).encode())


def now():
    """返回带时区的当前 UTC 时间。"""
    return datetime.now(timezone.utc)


def linked(path):
    """识别符号链接和 Windows 目录联接。"""
    return path.is_symlink() or path.is_junction()


def safe(path):
    """拒绝可重定向写入的链接、特殊文件与硬链接。"""
    if linked(path) or (path.exists() and (not path.is_file() or path.stat().st_nlink != 1)):
        raise ValueError("unsafe file: " + path.name)
    return path


def git(root, *args, allowed=(0,)):
    """只调用 Git 元数据命令，隔离外部仓库变量和文件监视器。"""
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    result = subprocess.run(["git", "-c", "core.fsmonitor=false", "-C", str(root), *args],
                            capture_output=True, env=env)
    if result.returncode not in allowed:
        raise ValueError("Git metadata unavailable: " + args[0])
    return result.stdout.decode("utf-8").rstrip("\r\n")


def locate(path):
    """返回实际源码根、持久主工作树和 HEAD。归属不明确时拒绝写入。"""
    root = Path(path).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("expected directory")
    if not any((p / ".git").exists() or linked(p / ".git") for p in (root, *root.parents)):
        if (root / "HEAD").exists() and (root / "objects").exists():
            raise ValueError("bare repository")
        return root, root, None
    root = Path(git(root, "rev-parse", "--show-toplevel")).resolve(strict=True)
    common = Path(git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")).resolve(strict=True)
    owner = common.parent
    # 同时检查反向登记，拒绝伪造 .git 指针及无法确定持久主目录的布局。
    registered = git(root, "worktree", "list", "--porcelain", "-z").split("\0")
    roots = [Path(line[9:]).resolve() for line in registered if line.startswith("worktree ")]
    if (common.name != ".git" or linked(owner / ".git") or not roots
            or roots[0] != owner or root not in roots
            or Path(git(owner, "rev-parse", "--show-toplevel")).resolve() != owner):
        raise ValueError("verify primary checkout and common-dir")
    head = git(root, "rev-parse", "--verify", "-q", "HEAD", allowed=(0, 1))
    return root, owner, head or "unborn"


def inputs(root, full):
    """按相对路径枚举项目证据，日常读取跳过源码内容。"""
    for base, dirs, files in os.walk(root, onerror=raise_error):
        folder = Path(base)
        dirs[:] = sorted(d for d in dirs if d.lower() not in SKIP and not linked(folder / d)
                         and not (folder / d / ".git").exists())
        for name in sorted(files):
            path = folder / name
            n = name.lower()
            if n in MANIFEST or n.endswith(".csproj"):
                kind = "manifest"
            elif n in LOCK:
                kind = "lock"
            elif n == ".env" or n.startswith(".env."):
                kind = "env"
            elif n.startswith(("dockerfile", "docker-compose", "compose.", "deployment.")):
                kind = "deploy"
            elif n.startswith(("application", "config", "settings", "appsettings")) and path.suffix in (
                    ".yaml", ".yml", ".properties", ".json", ".toml", ".ini"):
                kind = "config"
            elif full and path.suffix in LANG:
                kind = "source"
            else:
                continue
            if not linked(path) and path.is_file() and path.stat().st_nlink == 1:
                yield path, kind


def raise_error(error):
    """传播遍历错误，防止无权限被误判为没有证据。"""
    raise error


def package_lines(content):
    """只分析 npm 清单中的直接依赖和运行时，排除脚本与其他文本。"""
    manifest = json.loads(content)
    if not isinstance(manifest, dict):
        raise ValueError("invalid package.json")
    for group in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies", "engines"):
        items = manifest.get(group, {})
        if isinstance(items, dict):
            for key, value in items.items():
                if isinstance(value, str) and any(p.fullmatch(key) for p in COMPONENTS.values()):
                    yield f"{key}:{value}"


# 仅标出调用线索。构造客户端不能证明请求成功，也不自动变成已使用。
CALL = re.compile(
    r"\b(redis|psycopg2?|pymongo|mysql|sqlite3|fastapi|flask|express|kafka|mongoose|"
    r"asyncpg|sqlalchemy|uvicorn|springapplication)"
    r"(?:\.(?:connect|create_client|createClient|Redis|MongoClient|run|from_url|create_engine))?\s*\(",
    re.I,
)


def inspect(root, full):
    """返回脱敏证据和关键文件指纹。候选均需人核实，源码不计入日常指纹。"""
    findings = set()
    fingerprints = {}
    skipped = []
    languages = set()
    for path, kind in inputs(root, full):
        rel = path.relative_to(root).as_posix()
        if path.stat().st_size > LIMIT and kind != "lock":
            skipped.append(rel)
            continue
        if kind == "lock":
            with path.open("rb") as stream:
                fingerprints[rel] = hashlib.file_digest(stream, "sha256").hexdigest()
            continue
        content = path.read_bytes().decode("utf-8-sig", "replace")
        if kind == "source":
            lang = LANG[path.suffix]
            if lang not in languages:
                findings.add((lang, "source", rel, "", ""))
                languages.add(lang)
            if path.stem.lower() in ("main", "server", "index", "app", "program") or (
                    "SpringApplication.run(" in content or "__main__" in content):
                findings.add((lang, "entry", rel, "", ""))
        elif kind == "deploy":
            platform = "Docker" if path.name.lower().startswith("dockerfile") else (
                "Kubernetes" if path.name.lower().startswith("deployment.") else "Compose")
            findings.add((platform, kind, rel, "", ""))
        if kind == "env":
            # 只检测已知服务前缀，连原始变量名也不保存。
            content = "\n".join(re.findall(
                r"(?mi)^\s*(?:export\s+)?(REDIS|MYSQL|POSTGRES|MONGO|RABBITMQ|KAFKA)_(?:HOST|PORT|URL|URI)\s*=", content))
        if kind != "source":
            fingerprints[rel] = digest(content.encode())
            if not full:
                continue
        if path.name in (".nvmrc", ".python-version"):
            if re.fullmatch(VERSION_RE, content.strip()):
                findings.add(("Node.js" if path.name == ".nvmrc" else "Python", kind, rel, content.strip(), ""))
        lines = package_lines(content) if path.name == "package.json" else content.splitlines()
        for line in lines:
            if line.lstrip().startswith(("#", "//", "<!--")):
                continue
            if kind == "source":
                for call in CALL.finditer(line):
                    package = call[1].lower()
                    for name, pattern in COMPONENTS.items():
                        if pattern.fullmatch(package):
                            findings.add((name, "call", rel, "", package))
                match = IMPORT.match(line)
                if not match:
                    continue
                line = match[1]
            elif kind == "config":
                line = re.split(r"[:=]", line, 1)[0]
            elif kind == "deploy":
                if "@" in line or not re.match(r"(?i)^\s*(?:FROM\s|(?:-\s*)?image\s*:)", line):
                    continue
            if kind == "manifest" and ("://" in line or "@" in line):
                continue
            for name, pattern in COMPONENTS.items():
                match = pattern.search(line)
                if not match:
                    continue
                version = ""
                if kind in ("manifest", "deploy"):
                    tail = line[match.end():]
                    number = DECLARATION.match(tail)
                    if number:
                        version = number[1]
                findings.add((name, "import" if kind == "source" else kind, rel, version, match[0].lower()))
    rows = [dict(component=c, package=package or None, signal=s, path=p, version=v or None, confidence="inferred")
            for c, s, p, v, package in sorted(findings)]
    return dict(files=fingerprints, findings=rows, skipped=skipped)


PROFILE_HEADER = "# ScaleAtlas\n\n```json\n"
END = "\n```\n"
GROUPS = ("used", "declared", "planned")
SECRET = re.compile(r"(?i)://|@|[=\x00-\x1f`]|password|secret|token|private.key|api.key|credential|密码|密钥|账号|令牌|[a-z0-9_-]{32,}")


def target_value(key, value):
    """Validate an explicitly confirmed numeric workload target; null is unknown."""
    if value is None:
        return None
    allowed = (int, float) if key.endswith("_qps") else (int,)
    if type(value) not in allowed or not 0 < value <= MAX_TARGET or not math.isfinite(value):
        raise ValueError("invalid business target: " + key)
    return value


def read_targets(profile):
    """Validate extension without deriving numbers from the legacy business text."""
    targets = profile.get("business_targets", {})
    if not isinstance(targets, dict) or set(targets) - set(TARGET_UNITS):
        raise ValueError("invalid business targets")
    for key, record in targets.items():
        if record is None:
            continue
        if not isinstance(record, dict) or set(record) != {"value", "basis"} or record["value"] is None:
            raise ValueError("invalid business target record: " + key)
        target_value(key, record["value"])
        if record["basis"] is not None:
            text_field(record["basis"])
    return targets


def target_status(profile):
    """Expose unknown/stale fields separately; a stale target is not authoritative."""
    targets = read_targets(profile) if profile else {}
    return {key: ("confirmed" if targets.get(key) and targets[key]["basis"] == profile["business"][key]
                 else "stale" if targets.get(key) else "unconfirmed") for key in TARGET_UNITS}


def read_profile(path):
    """返回画像和原始内容摘要。拒绝覆盖格式未知或手工扩展的文件。"""
    if not path.exists():
        return None, None
    raw = path.read_bytes()
    body = raw.decode("utf-8").replace("\r\n", "\n")
    if not body.startswith(PROFILE_HEADER) or not body.endswith(END):
        raise ValueError("unknown profile format")
    profile = json.loads(body[len(PROFILE_HEADER):-len(END)])
    if (not isinstance(profile, dict) or profile.get("schema") != 1
            or profile.get("confirmed") is not True or not isinstance(profile.get("files"), dict)
            or not isinstance(profile.get("stack"), dict) or set(profile["stack"]) != set(GROUPS)
            or not isinstance(profile.get("business"), dict) or set(profile["business"]) != set(BUSINESS)
            or any(not isinstance(group, list) for group in profile["stack"].values())):
        raise ValueError("unsupported or unconfirmed profile")
    read_targets(profile)
    return profile, digest(raw)


def baseline(path, head, fingerprint):
    """仅核验基线头部，命中后仍须人工核对环境、负载和实测报告。"""
    if not path.exists():
        return "missing"
    with path.open("rb") as stream:
        header = stream.read(8192).decode("utf-8", "replace")
    fields = {}
    for key in ("commit", "fingerprint", "measured_at", "valid_until"):
        values = re.findall(r"(?m)^" + key + r": ([^\s]+)\r?$", header)
        if len(values) != 1:
            return "unverified"
        fields[key] = values[0]
    try:
        start = datetime.fromisoformat(fields["measured_at"])
        end = datetime.fromisoformat(fields["valid_until"])
        current = now()
        if end <= current:
            return "expired"
        if start > current or start >= end:
            return "unverified"
    except (ValueError, TypeError):
        return "unverified"
    if not head or head == "unborn" or head != fields["commit"] or fingerprint != fields["fingerprint"]:
        return "mismatch"
    return "verify_environment_and_workload"


def protection(root, owner, head):
    """检查两侧索引及持久根忽略规则，不自动取消跟踪。"""
    ignore = safe(owner / ".gitignore")
    lines = ignore.read_bytes().decode("utf-8-sig").splitlines() if ignore.exists() else []
    if head is None:
        return False, bool(lines and lines[-1] == RULE)
    tracked = any(git(p, "ls-files", "--", CONTEXT) for p in {root, owner})
    ignored = bool(git(owner, "check-ignore", "--no-index", "--", CONTEXT + "/", allowed=(0, 1)))
    return tracked, ignored and any(s in lines for s in (RULE, CONTEXT + "/", CONTEXT, "/" + CONTEXT))


def text_field(value):
    """校验人工录入的短描述，拒绝疑似连接串、凭据及多行内容。"""
    if not isinstance(value, str) or not value.strip() or len(value) > 160 or SECRET.search(value):
        raise ValueError("unsafe or invalid confirmation text")
    return value.strip()


def confirm(request, previous, review, scan, head):
    """合并明确确认的字段。技术分组按组替换，业务按字段增量更新。"""
    if (not isinstance(request, dict) or request.get("review") != review
            or request.get("confirmed") is not True
            or set(request) - {"review", "confirmed", "stack", "business", "business_targets"}):
        raise ValueError("missing confirmation or stale review")
    stack = request.get("stack", {})
    business = request.get("business", {})
    targets = request.get("business_targets", {})
    if not isinstance(targets, dict) or set(targets) - set(TARGET_UNITS):
        raise ValueError("invalid business targets")
    if (not isinstance(stack, dict) or not isinstance(business, dict)
            or set(stack) - set(GROUPS) or set(business) - set(BUSINESS)):
        raise ValueError("invalid fields")
    if previous is None and (set(stack) != set(GROUPS) or set(business) != set(BUSINESS)):
        raise ValueError("both rounds required")
    profile = previous or dict(schema=1, confirmed=True, stack={}, business={})
    stamp = now().isoformat()
    for group, items in stack.items():
        if not isinstance(items, list):
            raise ValueError("expected list")
        records = []
        for item in items:
            if type(item) is int and 0 <= item < len(scan["findings"]):
                row = scan["findings"][item].copy()
                row["confidence"] = "confirmed"
                row["confirmed_at"] = stamp
            elif isinstance(item, str):
                row = dict(component=text_field(item), signal="user", confidence="confirmed", confirmed_at=stamp)
            elif isinstance(item, dict) and item in profile["stack"].get(group, []):
                row = item
            else:
                raise ValueError("invalid evidence reference")
            records.append(row)
        profile["stack"][group] = records
    existing = dict(read_targets(profile))
    for key, value in business.items():
        new = text_field(value) if value is not None else None
        if key in TARGET_UNITS and new != profile["business"].get(key):
            existing.pop(key, None)  # Changing the basis requires explicit numerical reconfirmation.
        profile["business"][key] = new
    for key, value in targets.items():
        value = target_value(key, value)
        existing[key] = None if value is None else dict(value=value, basis=profile["business"][key])
    profile["business_targets"] = {key: existing.get(key) for key in TARGET_UNITS}
    profile.update(scanner=VERSION, confirmed_at=stamp, scanned_at=scan["at"], head=head,
                   files=scan["files"], fingerprint=token(scan["files"]))
    return profile


def save(owner, path, original, profile, ignored, root, head):
    """追加忽略行，在同卷准备完整内容，复查旧版本后原子替换唯一画像。"""
    import tempfile

    if not ignored:
        ignore = safe(owner / ".gitignore")
        old = ignore.read_bytes() if ignore.exists() else b""
        newline = b"\r\n" if b"\r\n" in old else b"\n"
        with ignore.open("ab") as stream:
            if old and not old.endswith(b"\n"):
                stream.write(newline)
            stream.write(RULE.encode() + newline)
    if protection(root, owner, head) != (False, True):
        raise ValueError("context not protected")
    path.parent.mkdir(mode=0o700, exist_ok=True)
    if linked(path.parent):
        raise ValueError("unsafe context")
    payload = PROFILE_HEADER + json.dumps(profile, ensure_ascii=False, indent=2) + END
    with tempfile.NamedTemporaryFile(dir=owner, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(payload.encode())
            stream.close()
            if read_profile(safe(path))[1] != original:
                raise ValueError("profile changed")
            temp.replace(path)
        finally:
            stream.close()
            temp.unlink(missing_ok=True)


def execute(command, directory):
    """执行只读状态、完整扫描或基于复核标识的确认写入。"""
    root, owner, head = locate(directory)
    folder = owner / CONTEXT
    if linked(folder):
        raise ValueError("unsafe context")
    path = safe(folder / "profile.md")
    base = safe(folder / "performance-baseline.md")
    tracked, ignored = protection(root, owner, head)
    if tracked:
        raise ValueError("tracked .project-context detected; resolve explicitly before use")
    previous, revision = read_profile(path)
    scan = inspect(root, command != "status")
    current = scan["files"]
    old = previous["files"] if previous else {}
    fingerprint = token(current)
    result = dict(root=str(root), owner=str(owner), head=head, scanner=VERSION, ignored=ignored,
                  profile=previous, fingerprint=fingerprint, skipped=scan["skipped"],
                  scanner_changed=bool(previous and previous.get("scanner") != VERSION),
                  changed=sorted(k for k in current.keys() | old.keys() if current.get(k) != old.get(k)),
                  baseline=baseline(base, head, fingerprint),
                   business_target_status=target_status(previous))
    if command == "status":
        return result
    review = token([VERSION, str(root), str(owner), head, revision, scan])
    scan["at"] = now().isoformat()
    if command == "scan":
        return dict(result, review=review, scanned_at=scan["at"], findings=scan["findings"],
                    business_fields=BUSINESS, business_target_fields=TARGET_UNITS)
    request = json.loads(sys.stdin.buffer.read().decode("utf-8-sig"))
    profile = confirm(request, previous, review, scan, head)
    save(owner, path, revision, profile, ignored, root, head)
    return dict(saved=str(path), confirmed_at=profile["confirmed_at"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["status", "scan", "apply"])
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(execute(args.command, args.directory), ensure_ascii=True, indent=2))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        sys.exit("Atlas: " + type(error).__name__ + " (check path, encoding, permissions and JSON)")
    except ValueError as error:
        sys.exit("Atlas: " + str(error))
