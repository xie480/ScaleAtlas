"""ScaleAtlas 命令行。只处理本地证据与用户确认的画像。"""
import argparse
import hashlib
import json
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
    "Node.js": "node|nodejs", "Spring Boot": "spring-boot|springframework.boot",
    "Redis": "redis|ioredis|jedis|lettuce|spring-boot-starter-data-redis",
    "PostgreSQL": "postgres|postgresql|pg|psycopg|psycopg2|asyncpg",
    "MongoDB": "mongo|mongodb|mongoose|pymongo", "RabbitMQ": "rabbitmq|amqplib|pika",
    "Kafka": "kafka|kafkajs|kafka-python", "MySQL": "mysql|mysql2|pymysql",
    "FastAPI": "fastapi", "Django": "django", "Flask": "flask", "Express": "express",
    "React": "react", "Vue": "vue", "Next.js": "next", "Python": "python",
    "Java": "java|openjdk|eclipse-temurin", "Go": "go|golang", "SQLite": "sqlite|sqlite3",
    "Nginx": "nginx", "Elasticsearch": "elasticsearch", "SQLAlchemy": "sqlalchemy",
}
COMPONENTS = {
    name: re.compile(r"(?<![\w-])(?:" + aliases.replace(".", r"\.") + r")(?![\w-])", re.I)
    for name, aliases in ALIASES.items()
}
VERSION_RE = r"[~^<>=!]{0,2}\d{1,4}(?:\.\d{1,4}){0,3}(?![\w.])"
IMPORT = re.compile(r"""^\s*(?:from\s+|import\s+|(?:const|let|var)\s+.{1,80}require\(|using\s+|use\s+)(.{1,250})""")
BUSINESS = "audience deployment users online concurrency peak_qps target_qps data latency reliability consistency resources cost".split()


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
            if linked(path) or not path.is_file() or path.stat().st_nlink != 1:
                continue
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
            yield path, kind


def raise_error(error):
    """传播遍历错误，防止无权限被误判为没有证据。"""
    raise error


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
                findings.add((lang, "source", rel, ""))
                languages.add(lang)
            if path.stem.lower() in ("main", "server", "index", "app", "program") or (
                    "SpringApplication.run(" in content or "__main__" in content):
                findings.add((lang, "entry", rel, ""))
        elif kind == "deploy":
            platform = "Docker" if path.name.lower().startswith("dockerfile") else (
                "Kubernetes" if path.name.lower().startswith("deployment.") else "Compose")
            findings.add((platform, kind, rel, ""))
        if kind == "env":
            # 只检测已知服务前缀，连原始变量名也不保存。
            content = "\n".join(re.findall(
                r"(?mi)^\s*(?:export\s+)?(REDIS|MYSQL|POSTGRES|MONGO|RABBITMQ|KAFKA)_(?:HOST|PORT|URL|URI)\s*=", content))
        if kind != "source":
            fingerprints[rel] = digest(content.encode())
        if path.name in (".nvmrc", ".python-version"):
            if re.fullmatch(VERSION_RE, content.strip()):
                findings.add(("Node.js" if path.name == ".nvmrc" else "Python", kind, rel, content.strip()))
        for line in content.splitlines():
            if line.lstrip().startswith(("#", "//", "<!--")):
                continue
            if kind == "source":
                match = IMPORT.match(line)
                if not match:
                    continue
                line = match[1]
            elif kind == "config":
                line = re.split(r"[:=]", line, 1)[0]
            elif kind == "deploy":
                if not re.match(r"(?i)^\s*(?:FROM\s|image\s*:)", line):
                    continue
            for name, pattern in COMPONENTS.items():
                match = pattern.search(line)
                if not match:
                    continue
                version = ""
                if kind in ("manifest", "deploy"):
                    tail = line[match.end():]
                    number = re.match(r"""['"]?\s*:?\s*['"]?v?(""" + VERSION_RE + ")", tail)
                    if number:
                        version = number[1]
                findings.add((name, "import" if kind == "source" else kind, rel, version))
    rows = [dict(component=c, signal=s, path=p, version=v or None, confidence="inferred")
            for c, s, p, v in sorted(findings)]
    return dict(files=fingerprints, findings=rows, skipped=skipped)
