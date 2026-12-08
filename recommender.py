#!/usr/bin/env python3
"""Local web UI for a Termux multi-client extension recommender.

Python standard library only. Detection and installed-item collection are
vendored unchanged from inventory_core.py; recommendation data is read from the
adjacent recommended-list.md. The web server binds loopback only.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import http.client
import html
import importlib.util
import json
import os
import re
import secrets
import shlex
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import unquote, urlsplit

APP_DIR = Path(__file__).resolve().parent
CATALOG_PATH = APP_DIR / "recommended-list.md"
CLIENT_IDS = ("dsh", "codex", "pi", "opencode", "claude", "cursor",
              "gemini", "copilot", "cline", "windsurf", "zed")
SUPPORTED_SKILL_CLIENTS = ("dsh", "codex", "pi", "opencode", "claude", "cursor",
                           "gemini", "copilot", "cline")
CLIENT_NAMES = {
    "dsh": "DSH", "codex": "Codex", "pi": "Pi", "opencode": "OpenCode",
    "claude": "Claude Code", "cursor": "Cursor", "gemini": "Gemini CLI",
    "copilot": "Copilot CLI", "cline": "Cline", "windsurf": "Windsurf",
    "zed": "Zed",
}
CLIENT_MATCH = {
    "dsh": ("dsh", "deepseek harness"), "codex": ("codex",),
    "pi": ("pi", "pi.dev"), "opencode": ("opencode", "open code"),
    "claude": ("claude", "claude code"), "cursor": ("cursor",),
    "gemini": ("gemini",), "copilot": ("copilot",),
    "cline": ("cline",), "windsurf": ("windsurf",), "zed": ("zed",),
}
KINDS = ("plugin", "mcp", "other", "skill")
KIND_LABEL = {"plugin": "插件", "mcp": "MCP 工具", "other": "其它", "skill": "skill"}
CATEGORY_MAP = {"plugin": "plugin", "mcp": "mcp", "skill": "skill", "other": "other"}
MAX_BODY = 256 * 1024
MAX_LOG_AGE = 7 * 24 * 60 * 60

DEFAULT_CONFIG = {
    "search_endpoint": "https://mcp.parallel.ai/mcp",
    "search_tool": "web_search",
    "fetch_tool": "web_fetch",
    "search_api_key": "",
    "llm_backend": "pi",
    "llm_model": "",
    "llm_effort": "",
    "pi_command": "pi",
    "dsh_template": "dsh --profile headless {prompt}",
    "codex_template": "codex exec {prompt}",
    "remote_endpoint": "",
    "remote_model": "",
    "remote_api_key": "",
    "dsh_profile": "web",
}

SECRET_RE = re.compile(
    r"(?i)(api[_-]?key|token|secret|password|passwd|authorization|cookie|credential)"
    r"([\"']?\s*[:=]\s*[\"']?)([^\s,;\"'}]+)"
)
BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]+=*")
TOKEN_VALUE_RE = re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9_-]{20,}|xox[baprs]-[A-Za-z0-9-]{16,})\b")
URL_USERINFO_RE = re.compile(r"(https?://)[^/@\s]+@", re.I)
URL_QUERY_SECRET_RE = re.compile(r"(?i)([?&](?:api[_-]?key|key|token|access[_-]?token|secret|password|auth|credential)=)[^&#\s]+")
EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I)
PHONE_RE = re.compile(r"(?<!\w)\+?[0-9][0-9 ()-]{7,}[0-9](?!\w)")


def load_inventory_module():
    candidates = [APP_DIR / "inventory_core.py", APP_DIR / "inventory.py"]
    for candidate in candidates:
        if candidate.is_file():
            spec = importlib.util.spec_from_file_location("tcr_inventory_core", candidate)
            if spec and spec.loader:
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                return module
    raise RuntimeError("inventory_core.py is missing; place it beside this program")


inventory = load_inventory_module()


def now_utc():
    return dt.datetime.now(dt.timezone.utc)


def iso_now():
    return now_utc().isoformat(timespec="seconds")


def safe_text(value, limit=1200):
    text = str(value or "")
    text = URL_USERINFO_RE.sub(r"\1***@", text)
    text = URL_QUERY_SECRET_RE.sub(r"\1***", text)
    text = BEARER_RE.sub("Bearer ***", text)
    text = TOKEN_VALUE_RE.sub("***", text)
    text = SECRET_RE.sub(r"\1\2***", text)
    text = EMAIL_RE.sub("[redacted-email]", text)
    text = PHONE_RE.sub("[redacted-number]", text)
    home = str(Path.home())
    if home and home != "/":
        text = text.replace(home, "~")
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", text)
    return text[:limit]


def atomic_json(path, value, mode=0o600):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    data = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    fd = os.open(str(temp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temp, path)
        try:
            os.chmod(path, mode)
        except OSError:
            pass
    finally:
        try:
            temp.unlink()
        except OSError:
            pass


def clean_endpoint(value, allow_empty=False, allow_query=False):
    value = str(value or "").strip()
    if not value and allow_empty:
        return ""
    parts = urlsplit(value)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("Endpoint must be an http(s) URL")
    if parts.username or parts.password or parts.fragment or (parts.query and not allow_query):
        raise ValueError("Endpoint must not contain user-info, query parameters, or a fragment")
    try:
        parts.port
    except ValueError:
        raise ValueError("Endpoint has an invalid port")
    if len(value) > 500:
        raise ValueError("Endpoint is too long")
    return value


def normalize_name(value):
    value = str(value or "").strip().lower()
    value = re.sub(r"^(?:npm:|git:)", "", value)
    value = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", value)
    return value


def section_clients(section):
    s = section.lower()
    if "claude code" in s:
        return ["claude"]
    if "codex" in s:
        return ["codex"]
    if "pi 专属" in s or s.startswith("四、pi"):
        return ["pi"]
    if "opencode 专属" in s:
        return ["opencode"]
    if "dsh 专属" in s:
        return ["dsh"]
    if "cursor" in s and "gemini" not in s:
        return ["cursor"]
    if "gemini cli" in s:
        return ["gemini"]
    return list(CLIENT_IDS)


def parse_kind(meta):
    m = meta.lower()
    if "mcp" in m:
        return "mcp"
    if "skill" in m:
        return "skill"
    if any(word in m for word in ("插件", "扩展", "市场", "plugin")):
        return "plugin"
    return "other"


def parse_install_hint(details):
    match = re.search(r"(?:安装|Install)\s*[:：]\s*`?([^`。\n]+)", details, re.I)
    if not match:
        return ""
    hint = match.group(1).strip().rstrip("；;")
    return hint[:500]


def parse_source_url(details):
    match = re.search(r"https?://[^\s`，。；)）]+", details)
    if not match:
        return ""
    return match.group(0).rstrip(".,")


def stable_id(name, kind, clients):
    raw = "|".join((normalize_name(name), kind, ",".join(clients)))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:20]


def tier_for_score(score):
    """Stable visible tier mapping: 5 required, 3-4 important, 1-2 optional."""
    try:
        score = int(score)
    except (TypeError, ValueError):
        score = 3
    return "required" if score == 5 else "important" if score in (3, 4) else "optional"


def specificity_for_clients(clients):
    unique = list(dict.fromkeys(c for c in clients if c in CLIENT_IDS))
    return {"specificity": "exclusive" if len(unique) == 1 else "common",
            "specific_client": unique[0] if len(unique) == 1 else None}


def global_recommendations(client_rows, combined, detected):
    """Aggregate only shared entries, deduplicated by normalized name and category."""
    by_key = {}
    for rec in combined:
        clients = list(dict.fromkeys(c for c in rec.get("clients", []) if c in CLIENT_IDS))
        if len(clients) < 2:
            continue
        key = (normalize_name(rec.get("name")), rec.get("kind"))
        if not key[0] or key[1] not in KINDS:
            continue
        if key not in by_key:
            by_key[key] = {**rec, "clients": clients, "tier": tier_for_score(rec.get("score")),
                           **specificity_for_clients(clients)}
        else:
            row = by_key[key]
            row["clients"] = list(dict.fromkeys(row["clients"] + clients))
            if int(rec.get("score", 0)) > int(row.get("score", 0)):
                row["score"] = rec["score"]
                row["tier"] = tier_for_score(rec["score"])
    clients_by_id = {c["id"]: c for c in client_rows}
    rows = []
    for row in by_key.values():
        statuses = []
        for client in row["clients"]:
            state = clients_by_id.get(client)
            entries = ([e for group in state["recommendations"].values() for e in group]
                       if state else [])
            match = next((e for e in entries
                          if recommendation_matches_for_scope(row, e)), None)
            statuses.append({"client": client, "client_name": CLIENT_NAMES[client],
                             "detected": client in detected, "id": match["id"] if match else None,
                             "status": match["status"] if match else "not_applicable",
                             "download_state": match.get("download_state", "not_applicable") if match else "not_applicable",
                             "download_note": match.get("download_note", "客户端未检测到，未纳入本地状态计数。") if match else "客户端未检测到，未纳入本地状态计数。"})
        counts = {name: 0 for name in ("installed", "seed-installed", "missing", "unknown")}
        download_counts = {name: 0 for name in ("installed", "downloaded_not_installed",
                                                "not_downloaded", "unknown")}
        for item in statuses:
            if item["detected"]:
                counts[item["status"]] = counts.get(item["status"], 0) + 1
                download_counts[item["download_state"]] = download_counts.get(item["download_state"], 0) + 1
        row["client_statuses"] = statuses
        row["status_summary"] = counts
        row["download_state_summary"] = download_counts
        rows.append(row)
    return sorted(rows, key=lambda x: ({"required": 0, "important": 1, "optional": 2}.get(x["tier"], 1),
                                       -int(x.get("score", 0)), x["name"].lower()))


def tier_label(tier):
    return {"required": "必备", "important": "重要", "optional": "可选"}.get(tier, "重要")


def parse_catalog(path=CATALOG_PATH):
    if not path.is_file():
        return []
    recommendations = []
    section = ""
    section_header = ""
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("## "):
            section = line[3:].strip()
            section_header = section
            continue
        if line.startswith("### "):
            subsection = line[4:].strip()
            if any(client in subsection.lower() for client in ("cursor", "gemini cli", "claude code", "codex", "dsh", "opencode", "pi 专属")):
                section_header = subsection
            continue
        if section_header == "通用前五名":
            continue
        match = re.match(r"\s*(?:-\s*|\d+\.\s*)\*\*(.+?)\*\*（(.+?)）——(.*)", line)
        if not match:
            continue
        name, meta, details = (part.strip() for part in match.groups())
        if name.lower() in ("gpt-instruct",) and "已装" in meta:
            # Retain it as a catalog entry; inventory determines installed status.
            pass
        kind = parse_kind(meta)
        clients = section_clients(section_header)
        if "适用：" in meta or "适用:" in meta:
            applicability = re.split(r"适用\s*[:：]", meta, maxsplit=1)[-1]
            specified = [cid for cid, aliases in CLIENT_MATCH.items()
                         if any(alias.lower() in applicability.lower() for alias in aliases)]
            if kind == "skill" and "同上" in applicability:
                clients = list(SUPPORTED_SKILL_CLIENTS)
            elif "全部" in applicability or "同上" in applicability:
                clients = list(CLIENT_IDS)
            elif specified:
                clients = specified
        if section_header.startswith("一、通用必备"):
            if "适用：" not in meta and "适用:" not in meta:
                clients = list(SUPPORTED_SKILL_CLIENTS if kind == "skill" else CLIENT_IDS)
            elif kind == "skill" and "支持 skill" in meta.lower():
                clients = list(SUPPORTED_SKILL_CLIENTS)
        if not clients:
            clients = list(CLIENT_IDS)
        score_match = re.search(r"([1-5])\s*/\s*5", meta)
        score = int(score_match.group(1)) if score_match else 3
        detail = re.sub(r"\s*链接\s*[:：]\s*https?://\S+.*$", "", details).strip()
        entry = {
            "id": stable_id(name, kind, clients), "name": name, "kind": kind,
            "clients": clients, "score": score, "tier": tier_for_score(score),
            **specificity_for_clients(clients), "details": detail[:1000],
            "source_url": parse_source_url(details),
            "install_hint": parse_install_hint(details), "origin": "seed",
            "seed_installed": "已装" in meta or "已装：" in details or "已部署" in details,
        }
        recommendations.append(entry)
    # Remove duplicates from repeated presentation sections while retaining order.
    deduped, seen = [], set()
    for rec in recommendations:
        key = (normalize_name(rec["name"]), rec["kind"], tuple(sorted(rec["clients"])))
        if key not in seen:
            seen.add(key)
            deduped.append(rec)
    return deduped


def load_extra_recommendations(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    accepted = []
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, dict) or not item.get("id") or not item.get("name"):
            continue
        if item.get("kind") not in KINDS or not isinstance(item.get("clients"), list):
            continue
        clients = [c for c in item["clients"] if c in CLIENT_IDS]
        if not clients or not isinstance(item.get("score"), int) or not 1 <= item["score"] <= 5:
            continue
        item["clients"] = clients
        item["tier"] = tier_for_score(item["score"])
        item.update(specificity_for_clients(clients))
        item["details"] = safe_text(item.get("details", ""), 500)
        try:
            item["source_url"] = clean_endpoint(item.get("source_url", ""), allow_query=True)
        except ValueError:
            continue
        if urlsplit(item["source_url"]).scheme != "https" or URL_QUERY_SECRET_RE.search(item["source_url"]):
            continue
        item["install_hint"] = ""  # Search-generated instructions are never executed.
        item["origin"] = "search"
        accepted.append(item)
    return accepted


CROSS_KIND_ALIASES = {
    "githubmcpserver": {"plugin": {"github"}},
    "playwrightmcp": {"plugin": {"playwright"}},
    "chromedevtoolsmcp": {"plugin": {"chromedevtools", "chromedevtoolsmcp"},
                            "mcp": {"chromedevtools", "chromedevtoolsmcp"}},
    "sentrymcp": {"plugin": {"sentry"}},
    "supabasemcp": {"plugin": {"supabase"}},
    "github": {"mcp": {"github", "githubmcpserver"}},
    "playwright": {"mcp": {"playwright", "playwrightmcp"}},
    "chromedevtoolsmcpplugin": {"mcp": {"chromedevtools", "chromedevtoolsmcp"}},
    "sentry": {"mcp": {"sentry", "sentrymcp"}},
    "supabase": {"mcp": {"supabase", "supabasemcp"}},
}

RECOMMENDATION_ALIASES = {
    "githubmcpserver": {"github", "githubmcp", "githubmcpserver"},
    "playwrightmcp": {"playwright", "playwrightmcp"},
    "chromedevtoolsmcp": {"chromedevtools", "chromedevtoolsmcp"},
    "modelcontextprotocolservers参考实现": {"filesystem", "fetch", "git", "memory", "time"},
    "mattpocockskills": {"tdd", "codereview", "diagnosingbugs", "prototype", "triage"},
    "addyosmaniagentskills": {"agentbrowser", "webdesignguidelines", "vercelreactbestpractices"},
    "anthropicsskills": {"frontenddesign", "document", "pdf", "pptx"},
    "superpowers": {"brainstorming", "writingplans", "executingplans", "testdrivendevelopment"},
}

MATCH_SUFFIXES = ("mcpservers", "mcpserver", "extensions", "extension",
                  "plugins", "plugin", "skills", "skill", "mcp", "server")
MATCH_PREFIXES = ("mcpservers", "mcpserver", "extensions", "extension", "plugins",
                  "plugin", "skills", "skill", "mcp", "opencode", "claude",
                  "codex", "dsh", "pi")
GENERIC_REPO_NAMES = {"skills", "plugins", "servers", "mcpservers", "agentskills"}
PACKAGE_TARGET_RE = re.compile(
    r"(?:@[A-Za-z0-9_.-]+/)?[A-Za-z0-9_.-]+(?:@[A-Za-z0-9_.+-]+)?\Z")


def _strip_package_version(value):
    value = str(value or "").strip().strip("`\"'")
    if value.startswith("npm:") or value.startswith("git:"):
        value = value.split(":", 1)[1]
    if value.startswith("git+"):
        value = value[4:]
    if value.startswith("@") and "/" in value:
        scope, package = value.split("/", 1)
        package = re.sub(r"@[^@/]+$", "", package)
        return scope + "/" + package
    if "@" in value and not value.startswith(("http://", "https://", "git@")):
        base, suffix = value.rsplit("@", 1)
        if suffix and "/" not in suffix:
            return base
    return value


def identifier_variants(value):
    """Build exact, conservative aliases for display names and package/repo IDs.

    This intentionally does not use fuzzy/substring similarity. Scope-free package
    names, GitHub repo slugs, versions, ecosystem separators, and conventional
    MCP/plugin/skill suffixes are explicit equivalents.
    """
    raw = str(value or "").strip().strip("`\"'")
    if not raw:
        return set()
    variants = set()

    def add(text, allow_prefix=True):
        text = _strip_package_version(text).strip().strip("/\\")
        text = re.sub(r"\.git$", "", text, flags=re.I)
        if allow_prefix:
            for prefix in MATCH_PREFIXES:
                match = re.match(r"^" + re.escape(prefix) + r"[-_.]+(.+)$", text, re.I)
                if match and len(normalize_name(match.group(1))) >= 4:
                    add(match.group(1), allow_prefix=False)
                    break
        normalized = normalize_name(text)
        if normalized:
            variants.add(normalized)
            pending = [normalized]
            while pending:
                current = pending.pop()
                for suffix in MATCH_SUFFIXES:
                    if current.endswith(suffix) and len(current) - len(suffix) >= 4:
                        shortened = current[:-len(suffix)]
                        if shortened not in variants:
                            variants.add(shortened)
                            pending.append(shortened)

    value_without_prefix = raw
    if value_without_prefix.startswith(("npm:", "git:")):
        value_without_prefix = value_without_prefix.split(":", 1)[1]
    if value_without_prefix.startswith("git+"):
        value_without_prefix = value_without_prefix[4:]
    value_without_prefix = value_without_prefix.strip()

    # URLs are compared by full endpoint as well as by trustworthy GitHub/npm
    # identity. The latter handles display names that differ from server keys.
    url_value = value_without_prefix
    if url_value.startswith("git@github.com:"):
        url_value = "https://github.com/" + url_value.split(":", 1)[1]
    elif url_value.startswith("ssh://git@github.com/"):
        url_value = "https://github.com/" + url_value.split("github.com/", 1)[1]
    elif url_value.startswith("github.com/"):
        url_value = "https://" + url_value
    if url_value.startswith(("http://", "https://")):
        parts = urlsplit(url_value)
        add((parts.hostname or "") + parts.path)
        host = (parts.hostname or "").lower()
        path_parts = [unquote(part) for part in parts.path.split("/") if part]
        if host in ("github.com", "www.github.com") and len(path_parts) >= 2:
            owner, repo = path_parts[0], path_parts[1].removesuffix(".git")
            add(owner + "/" + repo)
            if normalize_name(repo) not in GENERIC_REPO_NAMES:
                add(repo)
        elif host in ("npmjs.com", "www.npmjs.com"):
            match = re.match(r"/package/(.+?)/?$", parts.path)
            if match:
                package = unquote(match.group(1))
                add(package)
                if package.startswith("@") and "/" in package:
                    add(package.split("/", 1)[1])
        return variants

    # GitHub's scp-like clone syntax and plain owner/repo forms.
    if value_without_prefix.startswith("git@github.com:"):
        value_without_prefix = value_without_prefix.split(":", 1)[1]
    if value_without_prefix.lower().startswith("github.com/"):
        value_without_prefix = value_without_prefix[len("github.com/"):]
    value_without_prefix = value_without_prefix.split("?", 1)[0].split("#", 1)[0]
    value_without_prefix = value_without_prefix.removesuffix(".git")
    value_without_prefix = _strip_package_version(value_without_prefix)
    add(value_without_prefix)
    if value_without_prefix.startswith("@") and "/" in value_without_prefix:
        add(value_without_prefix.split("/", 1)[1])
    elif "/" in value_without_prefix:
        pieces = [part for part in value_without_prefix.split("/") if part]
        if len(pieces) >= 2:
            add("/".join(pieces[-2:]))
            if normalize_name(pieces[-1]) not in GENERIC_REPO_NAMES:
                add(pieces[-1])
    return variants


def _command_package_targets(value):
    """Extract package/repository operands only from recognizable CLI positions."""
    if isinstance(value, (list, tuple)):
        tokens = [str(token) for token in value]
    else:
        try:
            tokens = shlex.split(str(value or ""))
        except ValueError:
            tokens = []
    targets = set()

    def accept(token):
        token = str(token or "").strip().strip("`\"'")
        if token.startswith(("npm:", "git:", "git+", "http://", "https://", "git@github.com:")):
            targets.add(token)
        elif PACKAGE_TARGET_RE.fullmatch(token):
            targets.add(token)

    for index, token in enumerate(tokens):
        low = token.lower()
        if low.startswith("--package="):
            accept(token.split("=", 1)[1])
        elif low in ("--package", "--plugin") and index + 1 < len(tokens):
            accept(tokens[index + 1])
        elif low.startswith(("npm:", "git:", "git+", "https://github.com/", "http://github.com/", "git@github.com:")):
            accept(token)
        elif low in ("add", "install", "clone", "dlx", "uvx", "pipx", "npx", "bunx"):
            for target in tokens[index + 1:index + 5]:
                if target.startswith("-"):
                    continue
                accept(target)
                if target in targets:
                    break
        elif low in ("npm", "pnpm", "yarn") and index + 1 < len(tokens):
            next_token = tokens[index + 1].lower()
            if next_token in ("exec", "dlx"):
                for target in tokens[index + 2:index + 7]:
                    if target.startswith("-"):
                        continue
                    accept(target)
                    if target in targets:
                        break
    return targets


def recommendation_identity_candidates(rec):
    """Return exact catalog, package, repo, and explicit alias identifiers."""
    candidates = set()
    for key in ("name", "package", "package_name", "slug", "repo", "repository", "aliases"):
        value = rec.get(key, "")
        for item in value if isinstance(value, (list, tuple, set)) else (value,):
            candidates.update(identifier_variants(item))
    for target in _command_package_targets(rec.get("install_hint", "")):
        candidates.update(identifier_variants(target))
    for key in ("source_url", "url", "repository", "repo"):
        if rec.get(key):
            candidates.update(identifier_variants(rec[key]))
    name_key = normalize_name(rec.get("name"))
    for candidate in list(candidates | {name_key}):
        candidates.update(identifier_variants(candidate))
        for alias in RECOMMENDATION_ALIASES.get(candidate, set()):
            candidates.update(identifier_variants(alias))
    claude_slug = globals().get("CLAUDE_SLUGS", {}).get(name_key)
    if claude_slug:
        candidates.update(identifier_variants(claude_slug))
    return {candidate for candidate in candidates if candidate}


def artifact_identity_variants(value):
    """Names suitable for proving an artifact is present; keep aliases strict."""
    raw = str(value or "").strip().strip("`\"'")
    if not raw:
        return set()
    if raw.startswith(("npm:", "git:")):
        raw = raw.split(":", 1)[1]
    if raw.startswith("git+"):
        raw = raw[4:]
    if raw.startswith("git@github.com:"):
        raw = "https://github.com/" + raw.split(":", 1)[1]
    elif raw.startswith("ssh://git@github.com/"):
        raw = "https://github.com/" + raw.split("github.com/", 1)[1]
    elif raw.startswith("github.com/"):
        raw = "https://" + raw
    if raw.startswith(("http://", "https://")):
        parts = urlsplit(raw)
        host = (parts.hostname or "").lower()
        path_parts = [unquote(part) for part in parts.path.split("/") if part]
        if host in ("github.com", "www.github.com") and len(path_parts) >= 2:
            owner, repo = path_parts[0], path_parts[1].removesuffix(".git")
            result = {normalize_name(owner + "/" + repo)}
            if normalize_name(repo) not in GENERIC_REPO_NAMES:
                result.add(normalize_name(repo))
            return {x for x in result if x}
        if host in ("npmjs.com", "www.npmjs.com"):
            match = re.match(r"/package/(.+?)/?$", parts.path)
            raw = unquote(match.group(1)) if match else ""
        else:
            return set()
    raw = _strip_package_version(raw).removesuffix(".git").strip("/\\")
    if not raw:
        return set()
    result = {normalize_name(raw)}
    if raw.startswith("@") and "/" in raw:
        result.add(normalize_name(raw.split("/", 1)[1]))
    elif "/" in raw:
        parts = [piece for piece in raw.split("/") if piece]
        if len(parts) >= 2:
            result.add(normalize_name("/".join(parts[-2:])))
            if normalize_name(parts[-1]) not in GENERIC_REPO_NAMES:
                result.add(normalize_name(parts[-1]))
    return {x for x in result if x}


def recommendation_download_candidates(rec):
    """Strong identifiers suitable for proving a local package/repo was downloaded."""
    candidates = set()
    for key in ("name", "package", "package_name", "slug", "repo", "repository"):
        value = rec.get(key, "")
        for item in value if isinstance(value, (list, tuple, set)) else (value,):
            text = str(item or "").strip()
            if key == "name" and not (
                    text.startswith("@") or
                    (re.fullmatch(r"[A-Za-z0-9_.-]+", text) and re.search(r"[-_.]", text))):
                continue
            candidates.update(artifact_identity_variants(item))
    for target in _command_package_targets(rec.get("install_hint", "")):
        candidates.update(artifact_identity_variants(target))
    for key in ("source_url", "url", "repository", "repo"):
        if rec.get(key):
            candidates.update(artifact_identity_variants(rec[key]))
    slug = globals().get("CLAUDE_SLUGS", {}).get(normalize_name(rec.get("name")))
    if slug:
        candidates.update(artifact_identity_variants(slug))
    return candidates


def installed_identity_candidates(installed_entry):
    """Read every identity-bearing field emitted by client inventory collectors."""
    candidates = set()
    for key in ("name", "id", "serverName", "package", "package_name", "packageName",
                "slug", "repo", "repository", "url", "source_url"):
        value = installed_entry.get(key, "")
        if value:
            candidates.update(identifier_variants(value))
    command = installed_entry.get("command", "")
    args = installed_entry.get("args", [])
    if isinstance(command, (list, tuple)):
        command_tokens = [str(token) for token in command]
    else:
        try:
            command_tokens = shlex.split(str(command or ""))
        except ValueError:
            command_tokens = []
    arg_tokens = [str(token) for token in args] if isinstance(args, (list, tuple)) else []
    for target in _command_package_targets(command_tokens + arg_tokens):
        candidates.update(identifier_variants(target))
    if command_tokens:
        executable = Path(command_tokens[0]).name.lower()
        if executable not in {"npx", "npm", "pnpm", "yarn", "bunx", "uvx", "pipx",
                              "node", "python", "python3", "uv", "pip", "bash", "sh"}:
            candidates.update(identifier_variants(executable))
    # Pi checkout sources include github.com/OWNER/REPO even when the package
    # display name is a different registry identifier.
    source = str(installed_entry.get("source", "") or "")
    if "github.com/" in source.lower() or source.lower().startswith("git@github.com:"):
        candidates.update(identifier_variants(source))
    return candidates


def scoped_package_coordinates(record, installed=False):
    """Return explicit npm scope/package pairs used to prevent scope collisions."""
    values = []
    keys = (("name", "package", "package_name", "packageName", "slug", "repo", "repository",
             "source_url", "url") if installed else
            ("name", "package", "package_name", "slug", "repo", "repository", "source_url", "url"))
    for key in keys:
        value = record.get(key, "")
        values.extend(value if isinstance(value, (list, tuple, set)) else ([value] if value else []))
    for key in ("install_hint",):
        value = record.get(key, "")
        values.extend(_command_package_targets(value))
    if installed:
        command = record.get("command", "")
        try:
            command_tokens = (list(command) if isinstance(command, (list, tuple))
                              else shlex.split(str(command or "")))
        except ValueError:
            command_tokens = []
        args = record.get("args", [])
        if isinstance(args, (list, tuple)):
            command_tokens.extend(str(token) for token in args)
        values.extend(_command_package_targets(command_tokens))
    coordinates = set()
    for value in values:
        raw = str(value or "").strip().strip("`\"'")
        if raw.startswith(("npm:", "git:")):
            raw = raw.split(":", 1)[1]
        elif raw.startswith("git+"):
            raw = raw[4:]
        if raw.startswith(("http://", "https://")):
            parts = urlsplit(raw)
            if (parts.hostname or "").lower() in ("npmjs.com", "www.npmjs.com"):
                match = re.match(r"/package/(.+?)/?$", parts.path)
                raw = unquote(match.group(1)) if match else ""
        raw = _strip_package_version(raw)
        if raw.startswith("@") and "/" in raw:
            scope, package = raw[1:].split("/", 1)
            if scope and package:
                coordinates.add((normalize_name(scope), package.strip().lower()))
    return coordinates


def ambiguous_scoped_aliases(recommendations):
    """Bare artifact names shared by different npm scopes are not proof for either one."""
    scopes_by_alias = {}
    for rec in recommendations:
        for scope, package in scoped_package_coordinates(rec):
            for alias in identifier_variants(package):
                scopes_by_alias.setdefault(alias, set()).add(scope)
    return {alias for alias, scopes in scopes_by_alias.items() if len(scopes) > 1}


def _filter_scope_collisions(matches, rec, installed_entry):
    recommendation_scopes = scoped_package_coordinates(rec)
    installed_scopes = scoped_package_coordinates(installed_entry, installed=True)
    if not recommendation_scopes or not installed_scopes:
        return matches
    exact_scope_match = any(scope == other_scope and
                            normalize_name(package) == normalize_name(other_package)
                            for scope, package in recommendation_scopes
                            for other_scope, other_package in installed_scopes)
    if exact_scope_match:
        return matches
    # Both sides provide scoped package coordinates, but those coordinates do
    # not identify the same package. Ignore only aliases derived from the bare
    # package names; independently matching repo URLs/owner-repo IDs still count.
    blocked = set().union(*(identifier_variants(package)
                            for _, package in recommendation_scopes | installed_scopes))
    return matches - blocked


def recommendation_matches(rec, installed_entry):
    """Match same-category installed rows via exact normalized identifiers."""
    matches = recommendation_identity_candidates(rec) & installed_identity_candidates(installed_entry)
    return bool(_filter_scope_collisions(matches, rec, installed_entry))


def recommendation_cross_kind_matches(rec, installed_entry):
    """Allow exact cross-category identities and curated semantic aliases only."""
    installed_kind = installed_entry.get("kind")
    rec_name = normalize_name(rec.get("name"))
    entry_name = normalize_name(installed_entry.get("name"))
    if rec_name and rec_name == entry_name and len(rec_name) >= 4 and rec_name not in {
            "memory", "fetch", "time", "server", "servers", "plugin", "plugins",
            "skill", "skills", "mcp", "tools", "tool"}:
        return True

    # A shared package/repository coordinate is stronger evidence than the
    # inventory category label, which may reflect the client's storage model.
    rec_coordinates = set()
    for key in ("package", "package_name", "slug", "repo", "repository", "source_url", "url"):
        value = rec.get(key, "")
        for item in value if isinstance(value, (list, tuple, set)) else (value,):
            rec_coordinates.update(identifier_variants(item))
    for target in _command_package_targets(rec.get("install_hint", "")):
        rec_coordinates.update(identifier_variants(target))
    entry_coordinates = set()
    for key in ("package", "package_name", "packageName", "slug", "repo", "repository", "url", "source_url"):
        value = installed_entry.get(key, "")
        if value:
            entry_coordinates.update(identifier_variants(value))
    command = installed_entry.get("command", "")
    args = installed_entry.get("args", [])
    try:
        command_tokens = (list(command) if isinstance(command, (list, tuple))
                          else shlex.split(str(command or "")))
    except ValueError:
        command_tokens = []
    args = installed_entry.get("args", [])
    if isinstance(args, (list, tuple)):
        command_tokens.extend(str(token) for token in args)
    for target in _command_package_targets(command_tokens):
        entry_coordinates.update(identifier_variants(target))
    source = str(installed_entry.get("source", "") or "")
    if "github.com/" in source.lower() or source.lower().startswith("git@github.com:"):
        entry_coordinates.update(identifier_variants(source))
    if rec_coordinates & entry_coordinates:
        coordinate_matches = _filter_scope_collisions(
            rec_coordinates & entry_coordinates, rec, installed_entry)
        if coordinate_matches:
            return True

    allowed = set()
    rec_keys = recommendation_identity_candidates(rec) | {rec_name}
    for key in rec_keys:
        for target in CROSS_KIND_ALIASES.get(key, {}).get(installed_kind, set()):
            allowed.update(identifier_variants(target))
    return bool(_filter_scope_collisions(
        allowed & installed_identity_candidates(installed_entry), rec, installed_entry))


def recommendation_matches_for_scope(rec, installed_entry):
    if rec.get("kind") == installed_entry.get("kind"):
        return recommendation_matches(rec, installed_entry)
    return recommendation_cross_kind_matches(rec, installed_entry)


def _artifact_variants(name):
    raw = str(name or "").strip().strip("`\"'")
    for extension in (".tar.gz", ".tar.bz2", ".tar.xz", ".tgz", ".zip", ".vsix", ".whl", ".crate", ".gem"):
        if raw.lower().endswith(extension):
            raw = raw[:-len(extension)]
            break
    raw = re.sub(r"[-_.](?:main|master|develop|latest)$", "", raw, flags=re.I)
    raw = re.sub(r"[-_.]v?\d+(?:[._-]\d+)*(?:[-+][A-Za-z0-9.-]+)?$", "", raw)
    return artifact_identity_variants(raw)


def downloaded_artifact_index(home):
    """Index names in bounded conventional checkout/download roots, read-only."""
    home = Path(home)
    identifiers = set()
    simple_roots = [home / "Downloads", home / "Download", home / "storage" / "downloads",
                    home / "workspace", home / "src", home / "repos", home / "projects",
                    home / "git", Path("/storage/emulated/0/Download"), Path("/sdcard/Download")]
    nested_roots = [home / "workspace", home / "src", home / "repos", home / "projects", home / "git",
                    home / ".pi" / "agent" / "git" / "github.com"]
    for root in simple_roots:
        try:
            if not root.is_dir():
                continue
            for child in root.iterdir():
                identifiers.update(_artifact_variants(child.name))
        except OSError:
            continue
    # Repositories may be checked out as OWNER/REPO. Restrict nesting to known
    # source roots and one owner level rather than recursively crawling the home.
    for root in nested_roots:
        try:
            if not root.is_dir():
                continue
            for owner in root.iterdir():
                if not owner.is_dir():
                    continue
                for repo in owner.iterdir():
                    identifiers.update(_artifact_variants(repo.name))
        except OSError:
            continue
    return identifiers


def local_inventory_row(entry, client, installed=True):
    """Adapt a client-scoped local artifact into the common display row shape."""
    name = str(entry.get("name") or entry.get("id") or "").strip()
    if not name:
        return None
    kind = entry.get("kind") if entry.get("kind") in KINDS else "other"
    sources = entry.get("sources")
    if not isinstance(sources, (list, tuple)):
        sources = [entry.get("source") or "本地清单"]
    sources = list(dict.fromkeys(safe_text(source, 300) for source in sources if source))
    state = "installed" if installed else "downloaded_not_installed"
    label = "本地已装" if installed else "本地已下载"
    return {
        "id": stable_id(name, kind, [client]), "name": name, "kind": kind,
        "clients": [client], "score": 0, "tier": "optional",
        **specificity_for_clients([client]),
        "details": str(entry.get("description") or f"本地扫描发现此项；来源：{label}。"),
        "source_url": "", "install_hint": "", "origin": "local_inventory",
        "status": "installed" if installed else "missing",
        "download_state": state,
        "download_note": ("本地客户端清单中存在此项；已确认安装。" if installed else
                          "本地客户端关联的检出目录中存在此项；客户端安装清单未找到它。"),
        "local_inventory": True, "local_source": label, "local_sources": sources,
    }


class Recommender:
    def __init__(self, home=None, data_dir=None):
        self.home = Path(home or os.environ.get("TCR_HOME") or Path.home()).expanduser()
        base = data_dir or os.environ.get("TCR_DATA_DIR")
        default_data = Path(os.environ.get("XDG_DATA_HOME", self.home / ".local" / "share"))
        self.data_dir = Path(base).expanduser() if base else default_data / "termux-client-recommender"
        self.config_path = self.data_dir / "config.json"
        self.extra_path = self.data_dir / "recommendations.json"
        self.log_path = self.data_dir / "activity.jsonl"
        self._last_prune = 0.0
        self._prune_lock = threading.Lock()
        self._plans = {}
        self._plans_lock = threading.Lock()
        self.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            os.chmod(self.data_dir, 0o700)
        except OSError:
            pass
        self.config = self.load_config()
        self.prune_logs(force=True)

    def load_config(self):
        config = dict(DEFAULT_CONFIG)
        try:
            raw = json.loads(self.config_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                config.update({k: v for k, v in raw.items() if k in DEFAULT_CONFIG})
        except (OSError, ValueError):
            pass
        try:
            config["search_endpoint"] = clean_endpoint(config["search_endpoint"])
        except ValueError:
            config["search_endpoint"] = DEFAULT_CONFIG["search_endpoint"]
        for secret_name in ("remote_api_key", "search_api_key"):
            if any(ord(c) < 32 or ord(c) == 127 for c in str(config.get(secret_name, ""))):
                config[secret_name] = ""
        if config.get("llm_model") and not re.fullmatch(r"[A-Za-z0-9_.@:/+-]{1,200}", config["llm_model"]):
            config["llm_model"] = ""
        if config.get("llm_effort") not in ("", "off", "minimal", "low", "medium", "high", "xhigh", "max"):
            config["llm_effort"] = ""
        return config

    def safe_config(self):
        safe = {k: self.config.get(k, "") for k in DEFAULT_CONFIG
                if k not in ("remote_api_key", "search_api_key")}
        safe["has_remote_api_key"] = bool(self.config.get("remote_api_key"))
        safe["has_search_api_key"] = bool(self.config.get("search_api_key"))
        return safe

    def save_config(self, incoming):
        allowed = set(DEFAULT_CONFIG) | {"clear_remote_api_key", "clear_search_api_key"}
        for key in incoming:
            if key not in allowed:
                raise ValueError("Unknown config field")
        updated = dict(self.config)
        for key in ("clear_remote_api_key", "clear_search_api_key"):
            if key in incoming:
                if not isinstance(incoming[key], bool):
                    raise ValueError(key + " must be a boolean")
                if incoming[key]:
                    updated[key.removeprefix("clear_")] = ""
        for key, value in incoming.items():
            if key in ("clear_remote_api_key", "clear_search_api_key"):
                continue
            if not isinstance(value, str) or len(value) > 1200:
                raise ValueError("Configuration values must be short text")
            if key in ("remote_api_key", "search_api_key") and value == "":
                continue  # Blank secret fields retain the currently stored value.
            updated[key] = value.strip()
        updated["search_endpoint"] = clean_endpoint(updated["search_endpoint"])
        updated["remote_endpoint"] = clean_endpoint(updated["remote_endpoint"], allow_empty=True)
        for secret_name in ("remote_api_key", "search_api_key"):
            if any(ord(c) < 32 or ord(c) == 127 for c in updated[secret_name]):
                raise ValueError("API keys must be single-line text without control characters")
        if updated["llm_backend"] not in ("pi", "dsh", "codex", "remote"):
            raise ValueError("Unsupported LLM backend")
        if updated["llm_model"] and not re.fullmatch(r"[A-Za-z0-9_.@:/+-]{1,200}", updated["llm_model"]):
            raise ValueError("Model name must be a single safe argument")
        if updated["llm_effort"] and updated["llm_effort"] not in (
                "off", "minimal", "low", "medium", "high", "xhigh", "max"):
            raise ValueError("Unsupported reasoning effort")
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", updated["search_tool"]):
            raise ValueError("Invalid search tool name")
        if updated["fetch_tool"] and not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", updated["fetch_tool"]):
            raise ValueError("Invalid fetch tool name")
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", updated["dsh_profile"]):
            raise ValueError("Invalid DSH profile")
        for template_key in ("dsh_template", "codex_template"):
            template = updated[template_key]
            if "{prompt}" not in template or template.count("{prompt}") != 1:
                raise ValueError("LLM command template must contain one {prompt} placeholder")
            if any(word in template for word in (";", "&&", "||", "|", ">", "<", "`", "$")):
                raise ValueError("LLM command template cannot contain shell operators")
            parsed_template = shlex.split(template)
            if parsed_template.count("{prompt}") != 1:
                raise ValueError("The {prompt} placeholder must be one complete argument")
            if any(x not in ("{prompt}", "{model}", "{effort}") and
                   re.search(r"\{[^{}]+\}", x) for x in parsed_template):
                raise ValueError("Unknown LLM template placeholder")
            if template_key == "dsh_template" and any(
                    parsed_template.count(token) > 1 for token in ("{model}", "{effort}")):
                raise ValueError("DSH model/effort placeholders may appear at most once")
        if updated["llm_backend"] == "remote":
            if not updated["remote_endpoint"] or not updated["remote_model"] or not updated["remote_api_key"]:
                raise ValueError("Remote LLM needs an HTTPS endpoint, model name, and local API key")
            if urlsplit(updated["remote_endpoint"]).scheme != "https":
                raise ValueError("Remote LLM endpoint must use HTTPS")
        self.config = updated
        atomic_json(self.config_path, updated)
        return self.safe_config()

    def prune_logs(self, force=False):
        now = time.time()
        with self._prune_lock:
            if not force and now - self._last_prune < 24 * 60 * 60:
                return
            self._last_prune = now
            try:
                lines = self.log_path.read_text(encoding="utf-8").splitlines()
            except OSError:
                return
            cutoff = now_utc() - dt.timedelta(seconds=MAX_LOG_AGE)
            keep = []
            for line in lines:
                try:
                    obj = json.loads(line)
                    stamp = dt.datetime.fromisoformat(obj["timestamp"].replace("Z", "+00:00"))
                    if stamp.tzinfo is None:
                        stamp = stamp.replace(tzinfo=dt.timezone.utc)
                    if stamp >= cutoff:
                        keep.append(json.dumps(obj, ensure_ascii=False))
                except (ValueError, KeyError, TypeError):
                    continue
            if len(keep) != len(lines):
                temp = self.log_path.with_name(self.log_path.name + ".tmp")
                temp.write_text("\n".join(keep) + ("\n" if keep else ""), encoding="utf-8")
                try:
                    os.chmod(temp, 0o600)
                except OSError:
                    pass
                os.replace(temp, self.log_path)

    def log(self, event, **fields):
        self.prune_logs()
        row = {"timestamp": iso_now(), "event": event}
        for key, value in fields.items():
            if isinstance(value, str):
                row[key] = safe_text(value, 1600)
            elif isinstance(value, (bool, int, float)) or value is None:
                row[key] = value
            elif key == "argv" and isinstance(value, list):
                row[key] = [safe_text(x, 250) for x in value]
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(self.log_path), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as out:
            out.write(json.dumps(row, ensure_ascii=False) + "\n")

    def get_logs(self, limit=250):
        self.prune_logs()
        try:
            lines = self.log_path.read_text(encoding="utf-8").splitlines()[-limit:]
        except OSError:
            return []
        records = []
        for line in lines:
            try:
                records.append(json.loads(line))
            except ValueError:
                continue
        return list(reversed(records))

    def scan(self):
        detected_config, detection_info = inventory.detect_clients(self.home)
        detected = [c for c in CLIENT_IDS
                    if c in detected_config or detection_info.get(c, {}).get("binary_found")]
        installed = {c: [] for c in CLIENT_IDS}
        downloaded_inventory = {c: [] for c in CLIENT_IDS}
        scan_errors = {}
        for client in detected:
            try:
                raw = inventory.COLLECTORS[client](self.home)
                installed_rows = []
                for entry in raw:
                    # Pi's Git checkouts are useful download evidence, but a loose
                    # checkout alone is not proof that the package is configured.
                    if (client == "pi" and entry.get("kind") == "plugin" and
                            "~/.pi/agent/git/github.com" in str(entry.get("source", ""))):
                        downloaded_inventory[client].append(entry)
                    else:
                        installed_rows.append(entry)
                installed[client] = inventory.dedupe_within_client(installed_rows)
                downloaded_inventory[client] = inventory.dedupe_within_client(
                    downloaded_inventory[client])
            except Exception as exc:
                installed[client] = []
                downloaded_inventory[client] = []
                scan_errors[client] = safe_text(exc, 300)
        catalog = parse_catalog()
        extras = load_extra_recommendations(self.extra_path)
        combined = catalog + extras
        ambiguous_download_aliases = ambiguous_scoped_aliases(combined)
        package_specs = sorted({self.package_spec_for(rec, client)
                                for rec in combined
                                for client in rec.get("clients", [])
                                if client in detected} - {""})
        cache_results = self.npm_cache_lookup(package_specs)
        downloaded_artifacts = downloaded_artifact_index(self.home)
        clients = []
        totals = {"installed": 0, "seeded": 0, "missing": 0,
                  "unknown": 0, "not_applicable": 0}
        download_totals = {"installed": 0, "downloaded_not_installed": 0,
                           "not_downloaded": 0, "unknown": 0}
        catalog_state_counts = {"installed": 0, "downloaded_not_installed": 0,
                                "not_downloaded": 0, "unknown": 0}
        local_merge_counts = {"installed": 0, "downloaded_not_installed": 0}
        for client in CLIENT_IDS:
            groups = {kind: [] for kind in KINDS}
            seen = set()
            for rec in combined:
                if client not in rec.get("clients", CLIENT_IDS):
                    continue
                if rec["id"] in seen:
                    continue
                seen.add(rec["id"])
                matches = [e for e in installed[client]
                           if recommendation_matches_for_scope(rec, e)]
                if matches:
                    status = "installed"
                    totals["installed"] += 1
                elif client not in detected:
                    status = "not_applicable"
                    totals["not_applicable"] += 1
                elif client in scan_errors:
                    status = "unknown"
                    totals["unknown"] += 1
                else:
                    # Catalog annotations such as “already installed” are not
                    # local evidence. Only the current client inventory can prove installation.
                    status = "missing"
                    totals["missing"] += 1
                matched_downloads = [entry for entry in downloaded_inventory[client]
                                     if recommendation_matches_for_scope(rec, entry)]
                artifact_download_match = bool(
                    (recommendation_download_candidates(rec) - ambiguous_download_aliases)
                    & downloaded_artifacts)
                local_download_match = bool(matched_downloads or artifact_download_match)
                download_state, download_note = self.download_state(
                    rec, client, status, cache_results, scan_errors.get(client, ""),
                    local_download_match=local_download_match)
                if client in detected:
                    download_totals[download_state] += 1
                    catalog_state_counts[download_state] += 1
                local_sources = []
                if matches:
                    local_sources.append("本地已装")
                    for entry in matches:
                        local_sources.extend(entry.get("sources", [entry.get("source", "")]))
                elif matched_downloads:
                    local_sources.append("本地已下载")
                    for entry in matched_downloads:
                        local_sources.extend(entry.get("sources", [entry.get("source", "")]))
                elif artifact_download_match:
                    local_sources.append("本地下载目录/检出目录")
                local_metadata = {}
                if matches:
                    local_metadata = {"local_source": "本地已装",
                                      "local_sources": list(dict.fromkeys(local_sources)),
                                      "local_inventory": True}
                elif local_download_match:
                    local_metadata = {"local_source": "本地已下载",
                                      "local_sources": list(dict.fromkeys(local_sources)),
                                      "local_inventory": True}
                groups[rec["kind"]].append({**rec, "tier": rec.get("tier", tier_for_score(rec["score"])),
                                             **specificity_for_clients(rec.get("clients", [])),
                                             "status": status, "download_state": download_state,
                                             "download_note": download_note, **local_metadata})

            # Matching catalog rows already represent installed entries. Add
            # only local items that have no equivalent recommendation row.
            for entry in installed[client]:
                if any(recommendation_matches_for_scope(rec, entry)
                       for rec in combined if client in rec.get("clients", CLIENT_IDS)):
                    continue
                row = local_inventory_row(entry, client, installed=True)
                if row:
                    groups[row["kind"]].append(row)
                    local_merge_counts["installed"] += 1
                    if client in detected:
                        download_totals["installed"] += 1
                    totals["installed"] += 1

            # Pi Git checkouts are client-scoped download evidence, not installed
            # extensions. Surface unmatched checkouts without duplicating catalog rows.
            for entry in downloaded_inventory[client]:
                if any(recommendation_matches_for_scope(rec, entry)
                       for rec in combined if client in rec.get("clients", CLIENT_IDS)):
                    continue
                row = local_inventory_row(entry, client, installed=False)
                if row:
                    groups[row["kind"]].append(row)
                    local_merge_counts["downloaded_not_installed"] += 1
                    if client in detected:
                        download_totals["downloaded_not_installed"] += 1
                    totals["missing"] += 1
            for kind in KINDS:
                groups[kind].sort(key=lambda x: (-int(x.get("score", 0)), x["name"].lower()))
            client_download_counts = {name: sum(1 for group in groups.values() for item in group
                                                 if item["download_state"] == name)
                                      for name in ("installed", "downloaded_not_installed",
                                                   "not_downloaded", "unknown")}
            clients.append({
                "id": client, "name": CLIENT_NAMES[client],
                "detected": client in detected,
                "binary_found": bool(detection_info.get(client, {}).get("binary_found")),
                "config_found": bool(detection_info.get(client, {}).get("config_paths")),
                "recommendations": groups,
                "download_state_counts": client_download_counts,
                "installed_count": sum(1 for e in installed[client]),
            })
        common = global_recommendations(clients, combined, detected)
        self._last_scan = {"clients": clients, "detected": detected, "totals": totals,
                           "scan_errors": scan_errors,
                           "catalog_download_state_counts": catalog_state_counts,
                           "local_merge_counts": local_merge_counts,
                           "download_state_counts": download_totals,
                           "global_recommendations": common}
        return self._last_scan

    def install_argv(self, rec, client):
        """Return a strictly allowlisted argv vector; never interpret shell text."""
        if rec.get("kind") != "plugin":
            return None
        hint = rec.get("install_hint", "").strip().strip("`")
        try:
            tokens = shlex.split(hint)
        except ValueError:
            tokens = []
        if client == "pi" and len(tokens) >= 3 and tokens[:2] == ["pi", "install"]:
            package = tokens[2]
            if re.fullmatch(r"(?:npm:|git:)?[A-Za-z0-9@._/+:-]{2,180}", package):
                return [self.config.get("pi_command", "pi"), "install", package]
        if client == "opencode" and len(tokens) >= 4 and tokens[:3] == ["opencode", "plugin", "add"]:
            package = tokens[3]
            if re.fullmatch(r"[A-Za-z0-9@._/+:-]{2,180}", package):
                return ["opencode", "plugin", "add", package]
        if client == "gemini" and len(tokens) >= 4 and tokens[:3] == ["gemini", "extensions", "install"]:
            target = tokens[3]
            if re.fullmatch(r"(?:github\.com/)?[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", target):
                return ["gemini", "extensions", "install", target]
        if client == "dsh" and re.fullmatch(r"@[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", rec.get("name", "")):
            # Scoped names in the curated DSH catalog are explicit package specs;
            # DSH's own profile-aware plugin command is the installer.
            return ["dsh", "plugin", "--profile", self.config["dsh_profile"], "add", rec["name"]]
        if client == "dsh" and len(tokens) >= 6 and tokens[:2] == ["dsh", "plugin"]:
            if tokens[2] == "--profile" and tokens[4] == "add":
                target = tokens[5]
                if re.fullmatch(r"[A-Za-z0-9@._/+:-]{2,180}", target):
                    return ["dsh", "plugin", "--profile", self.config["dsh_profile"], "add", target]
        if client == "claude" and rec.get("source_url", "").startswith("https://claude.com/plugins"):
            slug = CLAUDE_SLUGS.get(normalize_name(rec["name"]))
            if slug:
                return ["claude", "plugin", "install", slug + "@claude-plugins-official",
                        "--scope", "user", "--yes"]
        return None

    def npm_cache_lookup(self, package_specs):
        """Inspect npm's local cache once for exact package tarball evidence (no network)."""
        specs = sorted(set(x for x in package_specs if x))
        if not specs:
            return {}
        npm = shutil.which("npm")
        if not npm:
            return {spec: None for spec in specs}
        found = {spec: False for spec in specs}
        package_names = {spec: self.npm_package_name(spec) for spec in specs}
        try:
            # Keep argv below typical exec limits while avoiding one npm startup per item.
            for start in range(0, len(specs), 40):
                batch = specs[start:start + 40]
                proc = subprocess.run([npm, "cache", "ls", *batch], cwd=str(self.home),
                                      capture_output=True, text=True, timeout=30, check=False,
                                      stdin=subprocess.DEVNULL)
                if proc.returncode != 0:
                    for spec in batch:
                        found[spec] = None
                    continue
                for line in proc.stdout.splitlines():
                    decoded = unquote(line).strip().lower()
                    marker = "registry.npmjs.org/"
                    if marker not in decoded:
                        continue
                    path = "/" + decoded.split(marker, 1)[1].lstrip("/")
                    # Metadata/index entries are not package downloads; require an
                    # actual npm tarball path and a complete package-name boundary.
                    if "/-/" not in path or not path.endswith((".tgz", ".tar.gz")):
                        continue
                    for spec in batch:
                        package = (package_names.get(spec) or "").lower()
                        if package and (path.startswith("/" + package + "/-/")):
                            found[spec] = True
        except (OSError, subprocess.TimeoutExpired):
            return {spec: None for spec in specs}
        return found

    @staticmethod
    def npm_package_name(package_spec):
        """Strip npm: and a version suffix without breaking scoped package names."""
        package = str(package_spec or "").strip()
        if package.startswith("npm:"):
            package = package[4:]
        if package.startswith("@") and "/" in package:
            slash = package.find("/")
            version_at = package.find("@", slash + 1)
            if version_at >= 0:
                package = package[:version_at]
        elif "@" in package:
            package = package.rsplit("@", 1)[0]
        return package.lower()

    def npm_cache_contains(self, package_spec):
        """Compatibility helper returning exact local npm tarball evidence."""
        return self.npm_cache_lookup([package_spec]).get(package_spec)

    def package_spec_for(self, rec, client):
        """Extract explicit npm coordinates from install commands or npm project URLs."""
        hint = str(rec.get("install_hint", "") or "").strip().strip("`")
        target = ""
        targets = _command_package_targets(hint)
        for candidate in sorted(targets):
            if candidate.startswith("npm:"):
                candidate = candidate[4:]
            if candidate.startswith("@"):  # scoped npm package; optionally versioned
                if re.fullmatch(r"@[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:@[A-Za-z0-9_.+-]+)?", candidate):
                    target = candidate
                    break
            elif re.fullmatch(r"[A-Za-z0-9_.-]+(?:@[A-Za-z0-9_.+-]+)?", candidate):
                target = candidate
                break
        if not target and client == "dsh" and str(rec.get("name", "")).startswith("@"):
            # DSH catalog entries use their explicit npm scope as the package ID.
            target = str(rec["name"])
        if not target:
            parts = urlsplit(str(rec.get("source_url", "") or ""))
            if (parts.hostname or "").lower() in ("npmjs.com", "www.npmjs.com"):
                match = re.match(r"/package/(.+?)/?$", parts.path)
                if match:
                    target = unquote(match.group(1))
        if re.fullmatch(r"(?:@[A-Za-z0-9_.-]+/)?[A-Za-z0-9_.-]+(?:@[A-Za-z0-9_.+-]+)?", target):
            return target
        return ""

    def download_state(self, rec, client, status, cache_results, scan_error="",
                       local_download_match=False):
        if status == "installed":
            return "installed", "本地客户端清单/安装目录中存在匹配项；已确认安装。"
        if status == "not_applicable":
            return "not_applicable", "客户端未检测到；不纳入本机状态计数。"
        if status == "unknown":
            reason = safe_text(scan_error, 240) if scan_error else "本地客户端清单读取失败，无法判断安装状态。"
            return "unknown", "检测不完整：" + reason
        if status != "missing":
            return "unknown", "状态值不受支持，无法判断。"
        if local_download_match:
            return "downloaded_not_installed", "本机常见下载目录或检出目录中存在与推荐项包名/仓库名完全对应的本地文件；客户端安装清单未找到它。"
        package = self.package_spec_for(rec, client)
        if package:
            if package not in cache_results:
                cache_results[package] = self.npm_cache_contains(package)
            cached = cache_results[package]
            if cached is True:
                return "downloaded_not_installed", "已查 npm 本机缓存并找到该包的 tarball；客户端安装清单未找到它，安装器仍可能联网或重新下载。"
            if cached is None:
                return "unknown", "有明确 npm 包坐标，但本机 npm 缓存不可读或 npm 命令不可用；下载状态无法判断。"
            return "not_downloaded", "已查客户端安装清单及 npm 本机缓存，均未发现该包。"
        # For non-npm items the client-specific configuration, plugin/extension
        # and skill roots have been scanned. A match would have been classified as
        # installed above; no local artifact record was found in those authoritative
        # locations. The note makes this bounded evidence scope explicit.
        return "not_downloaded", (
            "已扫描该客户端的配置、MCP、插件/扩展及 skill 安装位置，未发现对应本地记录；"
            "未识别到可精确查询的包缓存坐标。此结论限于这些标准位置，不声称任意自定义目录中没有副本。"
        )

    def build_plan(self, scopes, selected=None):
        if not isinstance(scopes, list) or not scopes or len(scopes) > 80:
            raise ValueError("Choose one or more client/category groups")
        selected_by_scope = None
        if selected is not None:
            if not isinstance(selected, list) or len(selected) > 100:
                raise ValueError("Invalid selected-item list")
            selected_by_scope = {}
            for entry in selected:
                if not isinstance(entry, dict):
                    raise ValueError("Invalid selected item")
                client, kind, rec_id = entry.get("client"), entry.get("kind"), entry.get("id")
                if client not in CLIENT_IDS or kind not in KINDS or not isinstance(rec_id, str):
                    raise ValueError("Invalid selected item")
                selected_by_scope.setdefault((client, kind), set()).add(rec_id)
        state = self.scan()
        lookup = {c["id"]: c for c in state["clients"]}
        planned = []
        cache_results = {}
        for scope in scopes:
            if not isinstance(scope, dict):
                continue
            client = scope.get("client")
            kind = scope.get("kind")
            if client not in CLIENT_IDS or kind not in KINDS:
                raise ValueError("Invalid install scope")
            for rec in lookup[client]["recommendations"][kind]:
                # Inventory-only rows are evidence, not install recommendations.
                if rec.get("origin") == "local_inventory":
                    continue
                wanted = selected_by_scope is not None and rec["id"] in selected_by_scope.get((client, kind), set())
                if selected_by_scope is None and rec["status"] != "missing":
                    continue
                if selected_by_scope is not None and not wanted:
                    continue
                download_state, download_note = self.download_state(
                    rec, client, rec["status"], cache_results)
                argv = self.install_argv(rec, client) if rec["status"] == "missing" else None
                skip = rec["status"] in ("installed", "seed-installed", "unknown")
                manual_hint = rec.get("install_hint", "")
                if not argv and client == "codex" and rec["kind"] == "plugin":
                    manual_hint = "Open the Codex CLI plugin directory with `codex /plugins`, inspect the marketplace entry, then install there."
                elif not argv and client == "dsh" and rec["kind"] == "plugin":
                    manual_hint = "Use DSH's plugin installer/market with the verified package or repository target and the selected profile. Do not guess a target from the display name."
                elif not argv and client == "claude" and rec["kind"] == "plugin":
                    manual_hint = "Use the Claude Code plugin marketplace. Official-market items use the /plugin panel or the documented shell installer."
                elif not argv and rec["kind"] == "mcp":
                    manual_hint = "MCP setup varies by server and may require credentials; use the client's MCP settings and never paste secrets into the recommendation list."
                elif not argv and rec["kind"] == "skill":
                    manual_hint = "Install the skill with the client's documented skill workflow; no filesystem write is guessed automatically."
                planned.append({"id": rec["id"], "client": client, "client_name": CLIENT_NAMES[client],
                                "kind": kind, "kind_label": KIND_LABEL[kind], "name": rec["name"],
                                "score": rec["score"], "tier": rec.get("tier", tier_for_score(rec["score"])),
                                "source_url": rec.get("source_url", ""),
                                "download_state": download_state, "download_note": download_note,
                                "skip": skip, "argv": argv, "automatic": bool(argv) and not skip,
                                "manual_hint": manual_hint if not argv else ""})
        # Deduplicate shared recommendations requested via overlapping scopes.
        unique, seen = [], set()
        for entry in planned:
            key = (entry["client"], entry["id"])
            if key not in seen:
                seen.add(key)
                unique.append(entry)
        plan_id = secrets.token_urlsafe(18)
        with self._plans_lock:
            self._plans[plan_id] = {"created": time.time(), "items": unique}
            self._plans = {k: v for k, v in self._plans.items()
                           if time.time() - v["created"] < 900}
        return {"plan_id": plan_id, "items": unique,
                "automatic_count": sum(bool(x["automatic"]) for x in unique),
                "manual_count": sum(not x["automatic"] and not x.get("skip") for x in unique),
                "skipped_count": sum(bool(x.get("skip")) for x in unique)}

    def execute_plan(self, plan_id, confirmed, risk_ack):
        if not confirmed or not risk_ack:
            raise ValueError("Confirm the displayed list and third-party package warning")
        with self._plans_lock:
            plan = self._plans.pop(plan_id, None)
        if not plan or time.time() - plan["created"] > 900:
            raise ValueError("Install plan expired; create it again")
        results = []
        for item in plan["items"]:
            if item.get("skip"):
                results.append({"name": item["name"], "client": item["client_name"],
                                "status": "skipped", "message": item.get("download_note", "Already installed")})
                continue
            argv = item.get("argv")
            if not argv:
                self.log("manual_required", client=item["client"], item=item["name"],
                         category=item["kind"], message="No verified automatic installer; no command was run")
                results.append({"name": item["name"], "client": item["client_name"],
                                "status": "manual", "message": "Needs the client's own installer/UI; no command was run"})
                continue
            executable = argv[0]
            if shutil.which(executable) is None:
                self.log("install_error", client=item["client"], item=item["name"],
                         category=item["kind"], argv=argv, exit_code=127,
                         message="Client installer executable was not found on PATH")
                results.append({"name": item["name"], "client": item["client_name"],
                                "status": "error", "message": "Installer command not found"})
                continue
            try:
                proc = subprocess.run(argv, cwd=str(self.home), capture_output=True,
                                      text=True, timeout=300, check=False, stdin=subprocess.DEVNULL)
                summary = safe_text(proc.stderr or proc.stdout, 1000)
                if proc.returncode == 0:
                    self.log("install_ok", client=item["client"], item=item["name"],
                             category=item["kind"], argv=argv, exit_code=0,
                             message=summary or "Installer exited successfully")
                    results.append({"name": item["name"], "client": item["client_name"],
                                    "status": "ok", "message": summary or "Installer exited successfully"})
                else:
                    self.log("install_error", client=item["client"], item=item["name"],
                             category=item["kind"], argv=argv, exit_code=proc.returncode,
                             message=summary or "Installer returned an error")
                    results.append({"name": item["name"], "client": item["client_name"],
                                    "status": "error", "message": summary or "Installer returned an error"})
            except subprocess.TimeoutExpired:
                self.log("install_error", client=item["client"], item=item["name"],
                         category=item["kind"], argv=argv, exit_code=124,
                         message="Installer timed out after five minutes")
                results.append({"name": item["name"], "client": item["client_name"],
                                "status": "error", "message": "Installer timed out after five minutes"})
            except OSError as exc:
                self.log("install_error", client=item["client"], item=item["name"],
                         category=item["kind"], argv=argv, exit_code=126,
                         message=safe_text(exc, 400))
                results.append({"name": item["name"], "client": item["client_name"],
                                "status": "error", "message": safe_text(exc, 400)})
        return results

    def mcp_request(self, payload, session_id=None):
        url = clean_endpoint(self.config["search_endpoint"])
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
                   "MCP-Protocol-Version": "2025-03-26"}
        if session_id:
            headers["Mcp-Session-Id"] = session_id
        search_key = self.config.get("search_api_key", "")
        if search_key:
            headers["Authorization"] = "Bearer " + search_key
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        try:
            import requests  # Optional transport; the application itself has no dependency.
            response = requests.post(url, data=body, headers=headers, timeout=(10, 90), allow_redirects=False)
            status, response_headers, response_body = response.status_code, response.headers, response.text
        except ImportError:
            curl = shutil.which("curl")
            if not curl:
                raise RuntimeError("Search needs Python requests or the existing curl command")
            cmd = [curl, "--silent", "--show-error", "--max-time", "90", "--request", "POST",
                   "--header", "Content-Type: application/json", "--header",
                   "Accept: application/json, text/event-stream", "--header",
                   "MCP-Protocol-Version: 2025-03-26", "--data-binary", body.decode("utf-8"),
                   "--dump-header", "-", "--write-out", "\nTCR_HTTP_STATUS:%{http_code}", url]
            if session_id:
                cmd[-1:-1] = ["--header", "Mcp-Session-Id: " + session_id]
            curl_config = ""
            if search_key:
                escaped_key = search_key.replace("\\", "\\\\").replace('"', '\\"')
                curl_config = 'header = "Authorization: Bearer ' + escaped_key + '"\n'
                cmd[-1:-1] = ["--config", "-"]
            proc = subprocess.run(cmd, input=curl_config, capture_output=True, text=True,
                                  timeout=100, check=False)
            if proc.returncode:
                raise RuntimeError("Search transport failed; inspect the local network and endpoint")
            raw_output, marker, status_text = proc.stdout.rpartition("\nTCR_HTTP_STATUS:")
            status = int(status_text.strip() or 0) if marker else 0
            response_headers, response_body = {}, raw_output
            header_end = raw_output.find("\n\n")
            separator = 2
            if header_end < 0:
                header_end = raw_output.find("\r\n\r\n")
                separator = 4
            if header_end >= 0 and raw_output.startswith("HTTP/"):
                header_block = raw_output[:header_end].splitlines()
                for header_line in header_block[1:]:
                    if ":" in header_line:
                        key, value = header_line.split(":", 1)
                        response_headers[key.strip()] = value.strip()
                response_body = raw_output[header_end + separator:]
        if status == 429:
            raise RuntimeError("Search service rate-limited this request (HTTP 429); no retry was made")
        if status < 200 or status >= 300:
            raise RuntimeError("Search MCP returned HTTP " + str(status))
        sid = response_headers.get("Mcp-Session-Id") if hasattr(response_headers, "get") else None
        if "id" not in payload and status in (200, 202, 204) and not response_body.strip():
            return {}, sid or session_id
        if "id" not in payload and status in (202, 204):
            return {}, sid or session_id
        if len(response_body) > 1_000_000:
            raise RuntimeError("Search response was too large")
        return parse_mcp_response(response_body), sid or session_id

    def mcp_call(self, tool, arguments, session_id):
        result, sid = self.mcp_request({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                                        "params": {"name": tool, "arguments": arguments}}, session_id)
        if "error" in result:
            raise RuntimeError("Search tool returned an MCP error")
        return result.get("result", {}), sid

    def search_evidence(self):
        # One actual user-triggered update request; no health checks, probing, or retries.
        init, sid = self.mcp_request({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                      "params": {"protocolVersion": "2025-03-26",
                                                 "capabilities": {},
                                                 "clientInfo": {"name": "termux-client-recommender", "version": "1.0"}}})
        if "error" in init:
            raise RuntimeError("Search MCP initialization failed")
        self.mcp_request({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}}, sid)
        listed, sid = self.mcp_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}, sid)
        if "error" in listed:
            raise RuntimeError("Search MCP tool listing failed")
        tools = listed.get("result", {}).get("tools", [])
        search_tool = self.config["search_tool"]
        fetch_tool = self.config["fetch_tool"]
        schemas = {t.get("name"): t.get("inputSchema") or {} for t in tools if isinstance(t, dict)}
        if search_tool not in schemas:
            raise RuntimeError("Configured search tool was not advertised by the MCP")
        queries = [
            "maintained AI coding agent plugins MCP servers skills 2026 no native build Termux",
            "high quality Claude Code Codex Pi OpenCode DSH plugins skills MCP current official",
            "Termux Android CLI developer agent extensions plugins skills maintained 2026",
        ]
        results = []
        for query in queries:
            args = build_tool_args(schemas[search_tool], query=query)
            result, sid = self.mcp_call(search_tool, args, sid)
            results.append({"query": query, "text": mcp_result_text(result)[:6000]})
        urls = []
        for result in results:
            for url in re.findall(r"https?://[^\s\]\[\"'<>]+", result["text"]):
                url = url.rstrip(".,);}")
                if url not in urls and urlsplit(url).scheme == "https":
                    urls.append(url)
                if len(urls) >= 3:
                    break
            if len(urls) >= 3:
                break
        fetched = []
        if fetch_tool and fetch_tool in schemas:
            for url in urls[:2]:
                args = build_tool_args(schemas[fetch_tool], url=url)
                result, sid = self.mcp_call(fetch_tool, args, sid)
                fetched.append({"url": url, "text": mcp_result_text(result)[:5000]})
        return {"search": results, "fetch": fetched}

    def llm_argv(self, prompt):
        """Build argument vectors without shell parsing of model, effort, or prompt values."""
        backend = self.config["llm_backend"]
        model, effort = self.config.get("llm_model", ""), self.config.get("llm_effort", "")
        if backend == "pi":
            cmd = self.config.get("pi_command", "pi")
            if not re.fullmatch(r"[A-Za-z0-9_./+-]{1,200}", cmd):
                raise RuntimeError("Invalid local Pi executable name")
            argv = [cmd]
            if model:
                argv.extend(["--model", model])
            if effort:
                argv.extend(["--thinking", effort])
            return argv + ["-p", "--", prompt]
        if backend in ("dsh", "codex"):
            template = self.config[backend + "_template"]
            parts = shlex.split(template)
            if not parts or parts.count("{prompt}") != 1 or not re.fullmatch(
                    r"[A-Za-z0-9_./+-]{1,200}", parts[0]):
                raise RuntimeError("Invalid local LLM command template")
            if backend == "dsh":
                if model and "{model}" not in parts:
                    raise RuntimeError("DSH has no verified headless model flag; add a {model} argument to the DSH template")
                if effort and "{effort}" not in parts:
                    raise RuntimeError("DSH has no verified headless effort flag; add an {effort} argument to the DSH template")
                values = {"{prompt}": prompt, "{model}": model, "{effort}": effort}
                return [values[x] if x in values else x for x in parts
                        if x not in ("{model}", "{effort}") or values[x]]
            prompt_at = parts.index("{prompt}")
            argv = [prompt if x == "{prompt}" else x for x in parts]
            overrides = []
            if model:
                overrides.extend(["--model", model])
            if effort:
                overrides.extend(["-c", "model_reasoning_effort=" + effort])
            argv[prompt_at:prompt_at] = overrides
            return argv
        raise RuntimeError("This backend does not use a local command vector")

    def llm(self, prompt):
        backend = self.config["llm_backend"]
        if backend in ("pi", "dsh", "codex"):
            argv = self.llm_argv(prompt)
            proc = subprocess.run(argv, cwd=str(self.home), capture_output=True,
                                  text=True, timeout=300, check=False, stdin=subprocess.DEVNULL)
            if proc.returncode:
                raise RuntimeError("Configured local LLM command failed; no automatic retry was made")
            return proc.stdout[:30000]
        if backend == "remote":
            return self.remote_llm(prompt)
        raise RuntimeError("Unknown LLM backend")

    def remote_llm(self, prompt):
        endpoint = clean_endpoint(self.config["remote_endpoint"])
        parts = urlsplit(endpoint)
        if parts.scheme != "https":
            raise RuntimeError("Remote LLM endpoint must use HTTPS")
        payload = json.dumps({"model": self.config["remote_model"],
                              "messages": [{"role": "user", "content": prompt}],
                              "temperature": 0}).encode("utf-8")
        path = parts.path or "/"
        if not path.rstrip("/").endswith("chat/completions"):
            if path.rstrip("/").endswith("/v1"):
                path = path.rstrip("/") + "/chat/completions"
            else:
                path = path.rstrip("/") + "/v1/chat/completions"
        if parts.query:
            path += "?" + parts.query
        conn = http.client.HTTPSConnection(parts.hostname, parts.port or 443, timeout=180)
        try:
            conn.request("POST", path, body=payload, headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer " + self.config["remote_api_key"],
            })
            response = conn.getresponse()
            body = response.read(1_000_000).decode("utf-8", "replace")
            if response.status < 200 or response.status >= 300:
                raise RuntimeError("Remote LLM returned HTTP " + str(response.status))
            data = json.loads(body)
            return data["choices"][0]["message"]["content"][:30000]
        finally:
            conn.close()

    def search_update(self):
        state = self.scan()
        self.log("search_started", backend=self.config["llm_backend"], message="User-triggered search/update started")
        try:
            evidence = self.search_evidence()
            installed_names = {c["id"]: {
                kind: sorted({e["name"] for e in inventory.dedupe_within_client(
                    inventory.COLLECTORS[c["id"]](self.home)) if e.get("kind") == kind})
                for kind in ("mcp", "plugin", "skill")
            } if c["id"] in state["detected"] else {} for c in state["clients"]}
            existing = [(r["name"], r["kind"], r["clients"]) for r in parse_catalog()]
            existing.extend((r["name"], r["kind"], r["clients"]) for r in load_extra_recommendations(self.extra_path))
            prompt = (
                "You are ranking public developer-agent extensions for a Termux Android device. "
                "Use only evidence in the search/fetch results. Return JSON only with top-level key items; "
                "each item has name, kind (plugin/mcp/other/skill), clients (IDs from the provided list), "
                "score (integer 1..5), summary, source_url (https URL). No commands, secrets, or invented facts. "
                "Do not repeat any existing recommendation or installed item. Omit weak or unsupported findings; "
                "an empty items list is correct when nothing qualifies.\nCLIENTS=" + json.dumps(CLIENT_NAMES, ensure_ascii=False) +
                "\nCURRENTLY_INSTALLED=" + json.dumps(installed_names, ensure_ascii=False)[:10000] +
                "\nEXISTING_RECOMMENDATIONS=" + json.dumps(existing, ensure_ascii=False)[:9000] +
                "\nSEARCH_EVIDENCE=" + json.dumps(evidence, ensure_ascii=False)[:22000]
            )
            output = self.llm(prompt)
            parsed = extract_json_object(output)
            evidence_urls = set()
            for result in evidence.get("search", []) + evidence.get("fetch", []):
                for found_url in re.findall(r"https?://[^\s\]\[\"'<>]+", result.get("text", "")):
                    evidence_urls.add(canonical_url(found_url.rstrip(".,);}")))
            suggestions = validate_suggestions(parsed.get("items", []), state, existing, evidence_urls)
            old = load_extra_recommendations(self.extra_path)
            old_keys = {(normalize_name(r["name"]), r["kind"], tuple(sorted(r["clients"]))) for r in old}
            added = []
            for rec in suggestions:
                key = (normalize_name(rec["name"]), rec["kind"], tuple(sorted(rec["clients"])))
                if key not in old_keys:
                    old_keys.add(key)
                    added.append(rec)
            if added:
                atomic_json(self.extra_path, old + added)
            self.log("search_completed", added=len(added), message="Search/update completed")
            return {"added": added, "count": len(added)}
        except Exception as exc:
            self.log("search_error", message=safe_text(exc, 500))
            raise

    def repair_latest(self):
        logs = self.get_logs(100)
        failed_index = next((i for i, row in enumerate(logs) if row.get("event") == "install_error"), None)
        failed = logs[failed_index] if failed_index is not None else None
        if not failed:
            return {"status": "none", "message": "No recorded install failure to repair"}
        for newer in logs[:failed_index]:
            if newer.get("client") == failed.get("client") and newer.get("item") == failed.get("item") and newer.get("event") in (
                    "repair_started", "repair_decision", "repair_retry_ok", "repair_retry_error"):
                return {"status": "already_attempted", "message": "This install failure already had one repair analysis/attempt; create a new install failure before retrying"}
        argv = failed.get("argv")
        if not isinstance(argv, list) or not argv:
            return {"status": "manual", "message": "The failed operation has no safe repeatable command"}
        context = [{"event": x.get("event"), "item": x.get("item"),
                    "client": x.get("client"), "message": safe_text(x.get("message", ""), 500),
                    "argv": x.get("argv", []), "exit_code": x.get("exit_code")} for x in logs[:20]
                   if x.get("event") in ("install_error", "install_ok", "repair_started", "repair_decision")]
        prompt = (
            "Diagnose this failed package install using only the redacted local log. "
            "Return JSON only: {\"action\":\"retry_last\" or \"manual\",\"explanation\":\"short\"}. "
            "Choose retry_last only if the same allowlisted command can reasonably succeed once more "
            "without changing configuration or adding a credential. Never invent or request secrets.\nLOG=" +
            json.dumps(context, ensure_ascii=False)
        )
        self.log("repair_started", client=failed.get("client"), item=failed.get("item"),
                 message="Repair analysis started from the latest install error")
        try:
            output = self.llm(prompt)
            decision = extract_json_object(output)
            action = decision.get("action")
            explanation = safe_text(decision.get("explanation", ""), 600)
        except Exception as exc:
            self.log("repair_error", message=safe_text(exc, 500))
            return {"status": "error", "message": "LLM repair analysis failed; see activity log"}
        if action != "retry_last":
            self.log("repair_decision", client=failed.get("client"), item=failed.get("item"),
                     message=explanation or "LLM recommends manual inspection")
            return {"status": "manual", "message": explanation or "Manual inspection is recommended"}
        # Only retry the exact previously displayed allowlisted command, once.
        if not all(isinstance(x, str) and len(x) < 256 for x in argv) or not re.fullmatch(r"[A-Za-z0-9_./+-]{1,200}", argv[0]):
            return {"status": "manual", "message": "Stored command did not pass the safety check"}
        if shutil.which(argv[0]) is None:
            return {"status": "manual", "message": "Installer is no longer available"}
        try:
            proc = subprocess.run(argv, cwd=str(self.home), capture_output=True, text=True,
                                  timeout=300, check=False, stdin=subprocess.DEVNULL)
            summary = safe_text(proc.stderr or proc.stdout, 800)
            event = "repair_retry_ok" if proc.returncode == 0 else "repair_retry_error"
            self.log(event, client=failed.get("client"), item=failed.get("item"), argv=argv,
                     exit_code=proc.returncode, message=explanation + ("; " + summary if summary else ""))
            return {"status": "ok" if proc.returncode == 0 else "error",
                    "message": explanation or "One approved repair attempt completed",
                    "result": summary or ("Install succeeded" if proc.returncode == 0 else "Install still failed")}
        except (OSError, subprocess.TimeoutExpired) as exc:
            self.log("repair_retry_error", client=failed.get("client"), item=failed.get("item"),
                     argv=argv, exit_code=124, message=safe_text(exc, 500))
            return {"status": "error", "message": "Repair attempt failed; see activity log"}

    def public_state(self):
        state = self.scan()
        return {"clients": state["clients"], "detected": state["detected"],
                "totals": state["totals"], "scan_errors": state.get("scan_errors", {}),
                "catalog_download_state_counts": state.get("catalog_download_state_counts", {}),
                "local_merge_counts": state.get("local_merge_counts", {}),
                "download_state_counts": state.get("download_state_counts", {}),
                "global_recommendations": state.get("global_recommendations", []),
                "config": self.safe_config(),
                "catalog_count": sum(sum(len(rows) for rows in c["recommendations"].values())
                                     for c in state["clients"])}


CLAUDE_SLUGS = {
    "frontenddesign": "frontend-design", "codereview": "code-review",
    "securityguidance": "security-guidance", "codesimplifier": "code-simplifier",
    "featuredev": "feature-dev", "commitcommands": "commit-commands",
    "playwright": "playwright", "chromedevtoolsmcp": "chrome-devtools-mcp",
    "github": "github", "hookify": "hookify", "ralphloop": "ralph-loop",
    "skillcreator": "skill-creator", "compoundengineering": "compound-engineering",
    "semgrep": "semgrep", "linear": "linear", "vercel": "vercel",
    "browserharness": "browser-harness", "notionpostmanfirebaseofficialplugins": "notion",
}


def parse_mcp_response(body):
    """Parse JSON or the data frames from a Streamable HTTP SSE response."""
    try:
        return json.loads(body)
    except ValueError:
        frames = []
        for line in body.splitlines():
            if line.startswith("data:"):
                payload = line[5:].strip()
                if payload and payload != "[DONE]":
                    try:
                        frames.append(json.loads(payload))
                    except ValueError:
                        continue
        if not frames:
            raise RuntimeError("Search MCP returned an unreadable response")
        return frames[-1]


def build_tool_args(schema, query=None, url=None):
    properties = schema.get("properties", {}) if isinstance(schema, dict) else {}
    if not isinstance(properties, dict):
        properties = {}
    args = {}
    if url:
        for key in properties:
            if key.lower() in ("url", "uri", "link"):
                args[key] = url
                return args
        if properties:
            first = next(iter(properties))
            args[first] = url
        else:
            args["url"] = url
        return args
    query_key = next((k for k in properties if k.lower() in
                      ("query", "search_query", "question", "q", "search")), None)
    if query_key:
        args[query_key] = query
    for key, spec in properties.items():
        low = key.lower()
        if low in ("num_results", "max_results", "limit", "count", "top_k"):
            args[key] = 5
        elif low in ("response_length", "detail"):
            args[key] = "short"
        elif low == "mode":
            enum = spec.get("enum") if isinstance(spec, dict) else None
            args[key] = enum[0] if enum else "fast"
    required = schema.get("required", []) if isinstance(schema, dict) else []
    for key in required:
        if key not in args:
            spec = properties.get(key, {})
            if isinstance(spec, dict) and spec.get("type") == "array":
                args[key] = [query]
            elif isinstance(spec, dict) and spec.get("type") == "boolean":
                args[key] = False
            else:
                args[key] = query
    if not args:
        args["query"] = query
    return args


def mcp_result_text(result):
    if isinstance(result, dict):
        structured = result.get("structuredContent")
        if structured is not None:
            return json.dumps(structured, ensure_ascii=False)
        content = result.get("content")
        if isinstance(content, list):
            return "\n".join(str(x.get("text", "")) for x in content if isinstance(x, dict))
        return json.dumps(result, ensure_ascii=False)
    return str(result)


def extract_json_object(text):
    text = str(text or "").strip()
    try:
        obj = json.loads(text)
        if isinstance(obj, dict):
            return obj
    except ValueError:
        pass
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        obj = json.loads(text[start:end + 1])
        if isinstance(obj, dict):
            return obj
    raise ValueError("LLM response did not contain a JSON object")


def canonical_url(value):
    parts = urlsplit(str(value))
    try:
        port = parts.port
    except ValueError:
        port = None
    return (parts.scheme.lower(), (parts.hostname or "").lower(), port,
            parts.path.rstrip("/"), parts.query)


def validate_suggestions(items, state, existing, evidence_urls=None):
    if not isinstance(items, list):
        return []
    existing_keys = {(normalize_name(name), kind) for name, kind, _ in existing}
    installed_keys = set()
    for client in state["clients"]:
        for kind_entries in client["recommendations"].values():
            for entry in kind_entries:
                if entry["status"] == "installed":
                    installed_keys.add((normalize_name(entry["name"]), entry["kind"]))
    accepted = []
    for item in items[:30]:
        if not isinstance(item, dict):
            continue
        name = re.sub(r"\s+", " ", str(item.get("name", ""))).strip()[:120]
        kind = item.get("kind")
        score = item.get("score")
        clients = item.get("clients")
        if not name or kind not in KINDS or not isinstance(score, int) or not 1 <= score <= 5:
            continue
        if not isinstance(clients, list):
            continue
        clients = list(dict.fromkeys(c for c in clients if c in CLIENT_IDS))
        if kind == "skill":
            clients = [c for c in clients if c in SUPPORTED_SKILL_CLIENTS]
        if not clients:
            continue
        key = (normalize_name(name), kind)
        if key in existing_keys or key in installed_keys:
            continue
        source_url = str(item.get("source_url", ""))[:500]
        try:
            source_url = clean_endpoint(source_url, allow_query=True)
        except ValueError:
            continue
        if urlsplit(source_url).scheme != "https" or URL_QUERY_SECRET_RE.search(source_url):
            continue
        if evidence_urls is not None and canonical_url(source_url) not in evidence_urls:
            continue
        summary = safe_text(item.get("summary", ""), 500)
        accepted.append({"id": stable_id(name, kind, clients), "name": name, "kind": kind,
                         "clients": clients, "score": score, "tier": tier_for_score(score),
                         **specificity_for_clients(clients), "details": summary,
                         "source_url": source_url, "install_hint": "", "origin": "search"})
        existing_keys.add(key)
    return accepted


HTML_PAGE = r'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><title>Termux 客户端推荐器</title>
<style>
:root{color-scheme:dark;--bg:#10151d;--panel:#1a2330;--line:#304052;--text:#edf2f8;--muted:#a5b3c3;--green:#65d69a;--orange:#ffbe6b;--red:#ff8585;--blue:#7eb8ff}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 system-ui,-apple-system,sans-serif}header{background:#121a24f5;border-bottom:1px solid var(--line);padding:12px 16px;z-index:3}main{max-width:1100px;margin:auto;padding:16px}h1{font-size:20px;margin:0 0 8px}h2{font-size:18px;margin:0 0 10px}h3{font-size:16px;margin:0}.bar,.row,.tabs,.actions{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.bar{justify-content:space-between}.tabs{margin:12px 0;overflow:auto}.tab{white-space:nowrap}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:8px;margin:12px 0}.card,.section,.plan,.config,.logs,.clientbox{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:12px;margin:10px 0}.card b{display:block;font-size:20px}.muted{color:var(--muted);font-size:13px}.status{padding:3px 8px;border-radius:20px;font-size:12px;border:1px solid var(--line)}.ok{color:var(--green)}.warn{color:var(--orange)}.bad{color:var(--red)}button{background:#294463;color:white;border:1px solid #426585;border-radius:9px;padding:9px 12px;font-size:14px;cursor:pointer}button.secondary{background:#27313d;border-color:#465565}button.danger{background:#673434;border-color:#9b5555}button:disabled{opacity:.55}.item{border-top:1px solid var(--line);padding:10px 0}.item:first-of-type{border-top:0}.itemtitle{display:flex;justify-content:space-between;gap:10px;align-items:flex-start}.score{color:#ffd479;white-space:nowrap}a{color:var(--blue);overflow-wrap:anywhere}input,select{background:#101720;color:var(--text);border:1px solid #435265;border-radius:7px;padding:8px;max-width:100%}label{display:block;margin:7px 0}.two{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:8px}.hidden{display:none}.notice{padding:9px;border-left:3px solid var(--orange);background:#29251d;margin:8px 0}.logrow{border-top:1px solid var(--line);padding:8px 0;font-size:13px;overflow-wrap:anywhere}pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:12px;color:#cfdae5}.selection{display:flex;gap:7px;align-items:center}.footer{margin:20px 0;color:var(--muted);font-size:12px}@media(max-width:600px){main{padding:10px}header{padding:10px}button{padding:8px 10px}.itemtitle{display:block}}

:root{--bg:#0b1118;--panel:#121c27;--panel2:#172331;--line:#273848;--text:#edf4fa;--muted:#94a8b8;--green:#7fe0ac;--orange:#ffd084;--red:#ff8c96;--blue:#88c8ff;--accent:#5bc59a}body{background:radial-gradient(1000px 500px at 85% -20%,#183044 0%,transparent 68%),var(--bg);letter-spacing:.01em}header{background:#0c141def;backdrop-filter:blur(16px);padding:14px max(14px,calc((100vw - 1120px)/2))}main{max-width:1120px;padding:18px 16px 40px}h1{font-size:21px;letter-spacing:-.02em}h2{font-size:16px;letter-spacing:-.01em}.card,.section,.plan,.config,.logs,.clientbox{background:linear-gradient(145deg,#152230,#111a24);border-color:var(--line);border-radius:16px;padding:16px;box-shadow:0 8px 28px #0002}.grid{gap:10px}.card b{font-size:22px}.tabs{display:flex;gap:7px;margin:12px 0;padding:4px 0;overflow-x:auto;scrollbar-width:thin}.tab{border-radius:999px}.tab.active{background:var(--accent);border-color:var(--accent);color:#07150f;font-weight:700}.filters{display:grid;grid-template-columns:minmax(180px,2fr) repeat(3,minmax(120px,1fr));gap:8px;align-items:end;padding:12px;border:1px solid var(--line);border-radius:14px;background:#101923}.filters label{margin:0;font-size:12px;color:var(--muted)}.filters input,.filters select,.two input,.two select{display:block;width:100%;margin-top:5px}.itemtitle{gap:12px}.itemtitle strong{font-size:16px;overflow-wrap:anywhere}.selection{flex-wrap:wrap}.score{font-size:12px}.status{display:inline-flex;align-items:center;margin:3px 3px 3px 0;background:#182431}.tier-required{color:#ffbd8a;border-color:#81543e}.tier-important{color:#92caff;border-color:#456986}.tier-optional{color:#c2a9ff;border-color:#65518a}.scope-exclusive{color:#ffc28a;border-color:#8b5937}.scope-common{color:#8be1b2;border-color:#3f7659}.install-row{display:flex;gap:7px;align-items:center;flex-wrap:wrap;margin-top:10px}.install-row select{min-width:160px}.clientbox{border-color:#35516a}.section{margin-top:14px}.config{margin-top:14px}.logs{margin-top:18px}.notice{border-radius:9px}.footer{line-height:1.8}.filtered-out{display:none!important}button{transition:transform .12s ease,filter .12s ease}button:hover:not(:disabled){filter:brightness(1.14);transform:translateY(-1px)}input,select{min-width:0}pre{border:1px solid #293b4c;border-radius:9px;padding:10px;background:#0c141c}.item-meta{display:flex;gap:5px;flex-wrap:wrap;margin:6px 0}.summary{line-height:1.8}.no-results{padding:18px;color:var(--muted)}@media(max-width:700px){header{padding:10px 12px}.bar{align-items:flex-start}.actions{width:100%}.actions button{flex:1 1 auto}.actions select{flex:1 1 100%;max-width:none}.filters{grid-template-columns:1fr 1fr}.filters label:first-child{grid-column:1/-1}.tabs{margin:8px 0}.card,.section,.plan,.config,.logs,.clientbox{padding:13px}.itemtitle{display:block}.score{display:inline-block;margin-top:5px}.install-row select{flex:1 1 100%}.install-row button{width:100%}}
/* Complete color-token sets keep every surface coherent while preserving the current default. */
:root[data-theme="default"]{color-scheme:dark;--bg:#0b1118;--panel:#121c27;--panel2:#172331;--line:#273848;--text:#edf4fa;--muted:#94a8b8;--green:#7fe0ac;--orange:#ffd084;--red:#ff8c96;--blue:#88c8ff;--accent:#5bc59a;--page-glow:#183044;--header-bg:#0c141def;--card-start:#152230;--card-end:#111a24;--filter-bg:#101923;--status-bg:#182431;--button-bg:#294463;--button-text:#ffffff;--button-border:#426585;--secondary-bg:#27313d;--secondary-text:#ffffff;--secondary-border:#465565;--danger-bg:#673434;--danger-text:#ffffff;--danger-border:#9b5555;--active-text:#07150f;--score:#ffd479;--input-bg:#101720;--input-border:#435265;--input-text:#edf4fa;--notice-bg:#29251d;--pre-bg:#0c141c;--pre-border:#293b4c;--pre-text:#cfdae5;--client-border:#35516a;--tier-required:#ffbd8a;--tier-required-border:#81543e;--tier-important:#92caff;--tier-important-border:#456986;--tier-optional:#c2a9ff;--tier-optional-border:#65518a;--scope-exclusive:#ffc28a;--scope-exclusive-border:#8b5937;--scope-common:#8be1b2;--scope-common-border:#3f7659;--shadow:#0002}
:root[data-theme="comfort"]{color-scheme:light;--bg:#f3f5ef;--panel:#ffffff;--panel2:#e9efe7;--line:#708574;--text:#24352b;--muted:#4c5f51;--green:#1e6b45;--orange:#795000;--red:#9b3030;--blue:#1b5680;--accent:#376b4e;--page-glow:#dce9d7;--header-bg:#fafcf7f5;--card-start:#ffffff;--card-end:#f8fbf6;--filter-bg:#e9efe8;--status-bg:#e4ece2;--button-bg:#376b4e;--button-text:#ffffff;--button-border:#2d5940;--secondary-bg:#e1eae1;--secondary-text:#283a2e;--secondary-border:#778c78;--danger-bg:#9b3030;--danger-text:#ffffff;--danger-border:#762020;--active-text:#ffffff;--score:#674c00;--input-bg:#ffffff;--input-border:#6d826f;--input-text:#24352b;--notice-bg:#f7f0d8;--pre-bg:#eff3ee;--pre-border:#778a78;--pre-text:#24352b;--client-border:#738873;--tier-required:#7f3b18;--tier-required-border:#7f3b18;--tier-important:#24527a;--tier-important-border:#24527a;--tier-optional:#60418a;--tier-optional-border:#60418a;--scope-exclusive:#7e421c;--scope-exclusive-border:#7e421c;--scope-common:#215c39;--scope-common-border:#215c39;--shadow:#24352b14}
:root[data-theme="deep-sea"]{color-scheme:dark;--bg:#2f4858;--panel:#3b5667;--panel2:#466174;--line:#a0b0b8;--text:#f5fafc;--muted:#d7e0e4;--green:#a9e5c1;--orange:#ffe2a8;--red:#ffd3d6;--blue:#b9dcff;--accent:#c1cdd2;--page-glow:#496477;--header-bg:#263e4cf5;--card-start:#3b5667;--card-end:#344f60;--filter-bg:#334d5d;--status-bg:#456071;--button-bg:#c1cdd2;--button-text:#233b49;--button-border:#e4edf1;--secondary-bg:#506979;--secondary-text:#f5fafc;--secondary-border:#a0b0b8;--danger-bg:#a5454c;--danger-text:#ffffff;--danger-border:#d7858a;--active-text:#233b49;--score:#ffe1a0;--input-bg:#2b4352;--input-border:#a4b4bc;--input-text:#f5fafc;--notice-bg:#554d3d;--pre-bg:#263e4c;--pre-border:#a0b0b8;--pre-text:#f5fafc;--client-border:#a0b0b8;--tier-required:#ffd5b2;--tier-required-border:#d8a47c;--tier-important:#b9dcff;--tier-important-border:#8eb7dc;--tier-optional:#e4d5ff;--tier-optional-border:#b39bd8;--scope-exclusive:#ffd5b2;--scope-exclusive-border:#d8a47c;--scope-common:#a9e5c1;--scope-common-border:#77bd91;--shadow:#10212c55}
:root[data-theme] body{background:radial-gradient(1000px 500px at 85% -20%,var(--page-glow) 0%,transparent 68%),var(--bg);color:var(--text)}
:root[data-theme] header{background:var(--header-bg);border-bottom-color:var(--line)}
:root[data-theme] .card,:root[data-theme] .section,:root[data-theme] .plan,:root[data-theme] .config,:root[data-theme] .logs,:root[data-theme] .clientbox{background:linear-gradient(145deg,var(--card-start),var(--card-end));border-color:var(--line);box-shadow:0 8px 28px var(--shadow)}
:root[data-theme] .filters{background:var(--filter-bg);border-color:var(--line)}
:root[data-theme] .status{background:var(--status-bg);border-color:var(--line)}
:root[data-theme] .tab.active{background:var(--accent);border-color:var(--accent);color:var(--active-text)}
:root[data-theme] .tier-required{color:var(--tier-required);border-color:var(--tier-required-border)}:root[data-theme] .tier-important{color:var(--tier-important);border-color:var(--tier-important-border)}:root[data-theme] .tier-optional{color:var(--tier-optional);border-color:var(--tier-optional-border)}
:root[data-theme] .scope-exclusive{color:var(--scope-exclusive);border-color:var(--scope-exclusive-border)}:root[data-theme] .scope-common{color:var(--scope-common);border-color:var(--scope-common-border)}
:root[data-theme] .clientbox{border-color:var(--client-border)}
:root[data-theme] button{background:var(--button-bg);color:var(--button-text);border-color:var(--button-border)}:root[data-theme] button.secondary{background:var(--secondary-bg);color:var(--secondary-text);border-color:var(--secondary-border)}:root[data-theme] button.danger{background:var(--danger-bg);color:var(--danger-text);border-color:var(--danger-border)}
:root[data-theme] .score{color:var(--score)}
:root[data-theme] input,:root[data-theme] select{background:var(--input-bg);color:var(--input-text);border-color:var(--input-border)}
:root[data-theme] .notice{background:var(--notice-bg)}:root[data-theme] pre{background:var(--pre-bg);color:var(--pre-text);border-color:var(--pre-border)}
</style></head><body><header><div class="bar"><h1>Termux 客户端推荐器</h1><div class="actions"><button id="themeBtn" class="secondary" type="button" aria-label="切换界面配色" title="切换界面配色">配色：默认</button><button id="scanBtn">查验 / 刷新</button><button id="searchBtn">搜索 / 更新推荐</button><button id="selectedBtn" class="secondary" disabled>安装所选项</button><select id="batchTarget" aria-label="批量安装目标"><option value="global">全局：所有适用客户端</option></select><button id="globalBtn" class="secondary">全局一键安装</button></div></div><div id="status" class="muted">正在读取本机客户端配置（只读）…</div></header>
<main><div class="grid" id="stats"></div><section class="config"><div class="bar"><h2>搜索与 LLM 配置</h2><button id="cfgToggle" class="secondary">显示 / 隐藏</button></div><div id="cfgBody" class="hidden"><p class="muted">搜索/修复只在你主动点击后联网。MCP 与远端 key 仅存在本机私有配置中，密码字段永不回显；留空保留原值，可用清除框删除。本机模型/推理强度留空时继承选中客户端自身配置。Pi 使用 --model / --thinking，Codex 使用 --model / model_reasoning_effort；DSH headless 无通用覆盖 flag，只有模板显式含 {model}/{effort} 才会作为安全的独立 argv 参数传入。</p><div class="two">
<label>搜索 MCP endpoint<input id="search_endpoint" autocomplete="off"></label><label>搜索工具名<input id="search_tool"></label><label>抓取工具名<input id="fetch_tool"></label><label>搜索 MCP key（密码；留空不改）<input id="search_api_key" type="password" autocomplete="new-password"></label><label><input id="clearSearchKey" type="checkbox">清除本机保存的搜索 MCP key</label><label>LLM 后端<select id="llm_backend"><option value="pi">本机 Pi（默认）</option><option value="dsh">本机 DSH 命令模板</option><option value="codex">本机 Codex 命令模板</option><option value="remote">远端兼容聊天 API</option></select></label><label>本机模型（留空继承所选客户端配置）<input id="llm_model" autocomplete="off"></label><label>推理强度（留空继承；off / low / medium / high / max 等）<input id="llm_effort" autocomplete="off"></label><label>Pi 命令<input id="pi_command"></label><label>DSH 模板（可用 {prompt}；覆盖模型/强度时须包含独立参数 {model}/{effort}）<input id="dsh_template"></label><label>Codex 模板（需保留 {prompt}）<input id="codex_template"></label><label>DSH profile<input id="dsh_profile"></label><label>远端 endpoint<input id="remote_endpoint" autocomplete="off"></label><label>远端模型名<input id="remote_model" autocomplete="off"></label><label>远端 API key（留空不改）<input id="remote_api_key" type="password" autocomplete="new-password"></label><label><input id="clearRemoteKey" type="checkbox">清除本机保存的远端 key</label></div><button id="saveCfg">保存配置</button></div></section>
<div class="tabs" id="clientTabs"></div><div class="filters" id="filters"><label>搜索推荐<input id="filterSearch" type="search" placeholder="名称、简介或客户端"></label><label>重要程度<select id="tierFilter"><option value="all">全部等级</option><option value="required">必备</option><option value="important">重要</option><option value="optional">可选</option></select></label><label>类别<select id="kindFilter"><option value="all">全部类别</option><option value="plugin">插件</option><option value="mcp">MCP 工具</option><option value="skill">skill</option><option value="other">其它</option></select></label><label>状态<select id="statusFilter"><option value="all">全部状态</option><option value="installed">已安装</option><option value="downloaded_not_installed">已下载但未安装</option><option value="not_downloaded">未下载</option><option value="unknown">未知</option><option value="not_applicable">客户端未检测</option></select></label></div><div id="clientView"></div><section class="plan hidden" id="planBox"><div class="bar"><h2>安装前确认清单</h2><button id="closePlan" class="secondary">关闭</button></div><div class="notice">只会运行下方逐项列明且标为“可自动”的命令。第三方安装包可能执行其维护者代码。未列为可自动的项目只记录为需手动安装，不会猜测命令。</div><div id="planItems"></div><label><input type="checkbox" id="riskAck"> 我已审阅安装清单与来源，理解第三方包会在本机执行代码。</label><div class="actions"><button id="confirmInstall" class="danger">确认并执行清单</button></div></section>
<section class="logs"><div class="bar"><h2>安装 / 修复日志（保留最近 7 天）</h2><div><button id="repairBtn" class="secondary">LLM 修复最近一次安装错误</button><button id="logsBtn" class="secondary">刷新日志</button></div></div><div id="logView" class="muted">日志会在本机保留最近 7 天。</div><div id="repairView"></div></section><div class="footer">仅监听本机回环地址。查验为只读；安装、搜索和修复只会在你点击对应确认按钮后运行。</div></main>
<script>
const TOKEN=__TOKEN__,KIND_LABEL=Object.freeze(__KIND_LABELS__),KINDS=Object.keys(KIND_LABEL);let state=null,currentClient=null,currentPlan=null,planReady=false,busy=false,currentTheme='default';
const THEME_STORAGE_KEY='tcr-theme';
const THEMES=Object.freeze([{id:'default',label:'默认'},{id:'comfort',label:'护眼舒适'},{id:'deep-sea',label:'深海蓝'}]);
const $=id=>document.getElementById(id);function esc(s){return String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
function applyTheme(themeId,persist=true){const theme=THEMES.find(item=>item.id===themeId)||THEMES[0];currentTheme=theme.id;document.documentElement.setAttribute('data-theme',currentTheme);const button=$('themeBtn');button.textContent='配色：'+theme.label;button.setAttribute('aria-label','切换界面配色，当前：'+theme.label);button.title='当前配色：'+theme.label;if(persist){try{localStorage.setItem(THEME_STORAGE_KEY,currentTheme)}catch{}}}
function initTheme(){let saved=null;try{saved=localStorage.getItem(THEME_STORAGE_KEY)}catch{}applyTheme(THEMES.some(item=>item.id===saved)?saved:'default',false)}
function cycleTheme(){const index=THEMES.findIndex(item=>item.id===currentTheme);applyTheme(THEMES[(index+1)%THEMES.length].id,true)}
initTheme();$('themeBtn').onclick=cycleTheme;
async function api(path,body){const opt={method:body===undefined?'GET':'POST',headers:{'X-TCR-Token':TOKEN}};if(body!==undefined){opt.headers['Content-Type']='application/json';opt.body=JSON.stringify(body)}const r=await fetch(path,opt);let d={};try{d=await r.json()}catch{}if(!r.ok)throw Error(d.error||('HTTP '+r.status));return d}
function setStatus(text,kind=''){ $('status').textContent=text;$('status').className='muted '+kind }
function setBusy(v){busy=v;const hasSelected=selectedItems().length>0;document.querySelectorAll('button').forEach(b=>b.disabled=v||(b.id==='confirmInstall'&&!planReady)||(b.id==='selectedBtn'&&!hasSelected))}
function showStats(){const t=state.download_state_counts||{};$('stats').innerHTML=`<div class="card"><b>${state.detected.length} / ${state.clients.length}</b><span class="muted">检测到客户端</span></div><div class="card"><b class="ok">${t.installed||0}</b><span class="muted">已安装（逐客户端）</span></div><div class="card"><b class="warn">${t.downloaded_not_installed||0}</b><span class="muted">已下载但未安装</span></div><div class="card"><b>${t.not_downloaded||0}</b><span class="muted">未下载</span></div><div class="card"><b>${t.unknown||0}</b><span class="muted">未知（证据不足）</span></div><div class="card"><b>${state.catalog_count}</b><span class="muted">可浏览推荐条目</span></div>`}
function fillBatchTargets(){const el=$('batchTarget'),old=el.value;el.innerHTML='<option value="global">全局：所有适用且已检测客户端</option>'+state.clients.filter(c=>c.detected).map(c=>`<option value="client:${esc(c.id)}">仅 ${esc(c.name)}</option>`).join('');if(Array.from(el.options||[]).some(o=>o.value===old))el.value=old;else el.value='global'}
function fillConfig(c){for(const k of ['search_endpoint','search_tool','fetch_tool','llm_backend','llm_model','llm_effort','pi_command','dsh_template','codex_template','remote_endpoint','remote_model','dsh_profile'])$(k).value=c[k]||'';$('remote_api_key').value='';$('search_api_key').value='';$('remote_api_key').placeholder=c.has_remote_api_key?'已保存；留空保留':'未设置';$('search_api_key').placeholder=c.has_search_api_key?'已保存；留空保留':'未设置';$('clearRemoteKey').checked=false;$('clearSearchKey').checked=false}
function renderTabs(){const tabs=$('clientTabs');tabs.innerHTML='';const common=document.createElement('button');common.className='tab '+(currentClient==='global'?'active':'secondary');common.textContent='全局通用 · '+(state.global_recommendations||[]).length;common.onclick=()=>{currentClient='global';renderClient()};tabs.appendChild(common);state.clients.forEach(c=>{const b=document.createElement('button');b.className='tab '+(currentClient===c.id?'active':'secondary');b.textContent=c.name+(c.detected?'':' ·未检测');b.onclick=()=>{currentClient=c.id;renderClient()};tabs.appendChild(b)})}
function installButton(client,kind){return `<button class="secondary" data-install="${client}" data-kind="${kind}">安装缺失的${KIND_LABEL[kind]}</button>`}
function selectedItems(){return Array.from(document.querySelectorAll('.pick:checked')).map(x=>({client:x.dataset.client,kind:x.dataset.kind,id:x.dataset.id,name:x.dataset.name,global:x.dataset.global==='true'}))}
function normName(s){return String(s||'').toLowerCase().replace(/^(npm:|git:)/,'').replace(/[^a-z0-9\u4e00-\u9fff]/g,'')}
function resolveBatchSelection(picks,target,currentState){const selected=[],scopes=[];for(const pick of picks){let source;if(pick.global){source=(currentState.global_recommendations||[]).find(r=>r.kind===pick.kind&&normName(r.name)===normName(pick.name))}else{const c=currentState.clients.find(x=>x.id===pick.client);source=c&&c.recommendations[pick.kind].find(r=>r.id===pick.id)}if(!source)continue;let targets=target==='global'?(source.clients||[]):[target.slice(7)];targets=targets.filter(cid=>currentState.detected.includes(cid)&&(source.clients||[]).includes(cid));for(const cid of targets){const c=currentState.clients.find(x=>x.id===cid),rec=c&&c.recommendations[pick.kind].find(r=>normName(r.name)===normName(source.name));if(!rec)continue;const key=[cid,pick.kind,rec.id].join('|');if(selected.some(x=>x._key===key))continue;selected.push({client:cid,kind:pick.kind,id:rec.id,_key:key});if(!scopes.some(x=>x.client===cid&&x.kind===pick.kind))scopes.push({client:cid,kind:pick.kind})}}return {scopes,selected:selected.map(({_key,...x})=>x)}}
function buildBatchPlan(){const result=resolveBatchSelection(selectedItems(),$('batchTarget').value,state);if(!result.selected.length){setStatus('所选条目在该安装目标上没有适用且已检测的客户端。','warn');return}makePlan(result.scopes,result.selected)}
function downloadLabel(code){return ({installed:'已安装',downloaded_not_installed:'已下载但未安装',not_downloaded:'未下载',unknown:'未知',not_applicable:'客户端未检测'})[code]||'未知'}
function itemHtml(client,kind,item,globalView=false){const tier=item.tier||'important',specificity=item.specificity||((item.clients||[]).length===1?'exclusive':'common'),clientStatuses=(item.client_statuses||[]).filter(x=>x.detected),downloadStates=globalView?clientStatuses.map(x=>x.download_state||'unknown'):[item.download_state||'unknown'];const stateText=globalView?clientStatuses.map(x=>`${esc(x.client_name)}：${downloadLabel(x.download_state)}`).join(' · '):downloadLabel(item.download_state);const targets=globalView?clientStatuses.filter(x=>x.id).map(x=>({client:x.client,id:x.id,name:x.client_name})):((item.clients||[]).filter(id=>state.detected.includes(id)).map(id=>{const c=state.clients.find(x=>x.id===id),rec=c&&c.recommendations[kind].find(r=>r.id===item.id||normName(r.name)===normName(item.name));return rec?{client:id,id:rec.id,name:c.name}:null}).filter(Boolean));const targetData=esc(JSON.stringify(targets));const options=`<option value="all">所有适用且已检测客户端</option>`+targets.map(t=>`<option value="${esc(t.client)}">仅 ${esc(t.name)}</option>`).join('');const targetControl=item.local_inventory?'<div class="muted">本地证据项不生成安装计划。</div>':targets.length?`<div class="install-row"><select class="item-target" aria-label="选择安装目标">${options}</select><button class="secondary onePlan" data-kind="${kind}" data-targets="${targetData}">单项安装计划</button></div>`:'<div class="muted">没有适用且已检测的安装目标。</div>';const applicable=(item.clients||[]).map(id=>state.clients.find(c=>c.id===id)?.name||id).join('、');const searchText=[item.name,item.details||'',applicable,KIND_LABEL[kind]].join(' ').toLowerCase();const canPick=!item.local_inventory&&(globalView?targets.length>0:state.detected.includes(client));const pick=canPick?`<input class="pick" type="checkbox" data-id="${esc(item.id)}" data-client="${esc(client)}" data-kind="${kind}" data-name="${esc(item.name)}" data-global="${globalView}">`:'';const stateClass=downloadStates.includes('installed')?'ok':downloadStates.includes('not_downloaded')||downloadStates.includes('downloaded_not_installed')?'warn':'';const summary=globalView?item.download_state_summary||{}:null;const stateSummary=globalView?`<div class="status-summary"><span>已安装 ${summary.installed||0}</span><span>已下载未安装 ${summary.downloaded_not_installed||0}</span><span>未下载 ${summary.not_downloaded||0}</span><span>未知 ${summary.unknown||0}</span></div>`:'';const evidenceNote=globalView?clientStatuses.filter(x=>x.download_state==='unknown'||x.download_state==='not_applicable').map(x=>`${x.client_name}：${x.download_note||'未检测到客户端'}`).join(' · '):(['unknown','not_applicable'].includes(item.download_state)?(item.download_note||''):'' );return `<article class="item rec-card" data-tier="${tier}" data-kind="${kind}" data-download="${downloadStates.join(',')}" data-search="${esc(searchText)}"><div class="itemtitle"><div class="selection">${pick}<strong>${esc(item.name)}</strong><span class="status ${stateClass}" title="${esc(globalView?'逐客户端状态':'本客户端状态')}">${stateText}</span></div>${item.local_inventory?'<span class="status">本地清单</span>':`<span class="score">${'★'.repeat(Math.max(0,Math.min(5,Number(item.score)||0)))} ${esc(item.score)}/5</span>`}</div><div class="item-meta"><span class="status tier-${tier}">${tier==='required'?'必备':tier==='optional'?'可选':'重要'}</span><span class="status scope-${specificity}">${specificity==='exclusive'?'客户端专属':'通用共享'}</span><span class="status">${esc(KIND_LABEL[kind])}</span>${item.local_source?`<span class="status">${esc(item.local_source)}</span>`:''}</div>${item.local_sources&&item.local_sources.length?`<div class="muted">本地来源：${esc(item.local_sources.join('；'))}</div>`:''}<div class="muted">适用客户端：${esc(applicable||'—')}${globalView?`<br>逐客户端状态：${stateText}`:`<br>本客户端状态：${stateText}`}</div>${stateSummary}${evidenceNote?`<div class="muted">状态说明：${esc(evidenceNote)}</div>`:''}<div class="summary">${esc(item.details||'')}</div>${item.source_url?`<div><a href="${esc(item.source_url)}" target="_blank" rel="noreferrer">来源 / 项目页</a></div>`:''}${item.origin==='search'?'<span class="status">搜索新增</span>':''}${targetControl}</article>`}
function bindItemPlans(){document.querySelectorAll('.onePlan').forEach(b=>b.onclick=()=>{const targets=JSON.parse(b.dataset.targets||'[]'),select=b.parentElement.querySelector('.item-target'),choice=select.value,chosen=choice==='all'?targets:targets.filter(t=>t.client===choice);const selected=chosen.map(t=>({client:t.client,kind:b.dataset.kind,id:t.id}));if(!selected.length)return;makePlan(selected.map(x=>({client:x.client,kind:x.kind})),selected)});document.querySelectorAll('.pick').forEach(x=>x.addEventListener('change',syncChosen));syncChosen()}
function applyFilters(){const search=($('filterSearch').value||'').trim().toLowerCase(),tier=$('tierFilter').value,kind=$('kindFilter').value,status=$('statusFilter').value;document.querySelectorAll('.rec-card').forEach(card=>{const states=(card.dataset.download||'').split(',');const visible=(!search||(card.dataset.search||'').includes(search))&&(tier==='all'||card.dataset.tier===tier)&&(kind==='all'||card.dataset.kind===kind)&&(status==='all'||states.includes(status));card.classList.toggle('filtered-out',!visible)});document.querySelectorAll('#clientView .section').forEach(sec=>sec.classList.toggle('filtered-out',!sec.querySelector('.rec-card:not(.filtered-out)')))}
function renderGlobal(){const rows=state.global_recommendations||[],counts=state.download_state_counts||{},sections=KINDS.map(kind=>{const items=rows.filter(x=>x.kind===kind);return `<section class="section"><div class="bar"><h2>${KIND_LABEL[kind]} · ${items.length}</h2><span class="muted">共用条目；专属项目已排除</span></div>${items.length?items.map(x=>itemHtml('global',kind,x,true)).join(''):'<p class="muted">本类暂无通用推荐。</p>'}</section>`}).join('');$('clientView').innerHTML=`<section class="clientbox"><div class="bar"><h2>全局通用推荐</h2><span class="status scope-common">${rows.length} 项 · 不含客户端专属</span></div><p class="muted">按名称与类别去重。状态汇总仅统计实际检测到且适用的客户端；未知状态不会当作缺失。</p><div class="status-summary"><span>本地已安装 ${counts.installed||0}（逐客户端）</span><span>已下载未安装 ${counts.downloaded_not_installed||0}</span><span>未下载 ${counts.not_downloaded||0}</span><span>未知 ${counts.unknown||0}</span></div></section>${sections}`;bindItemPlans();applyFilters()}
function renderClient(){if(!state)return;renderTabs();if(currentClient==='global'){renderGlobal();return}const c=state.clients.find(x=>x.id===currentClient);if(!c)return;const counts=c.download_state_counts||{},sections=Object.entries(c.recommendations).map(([kind,items])=>`<section class="section"><div class="bar"><h2>${KIND_LABEL[kind]} · ${items.length}</h2>${installButton(c.id,kind)}</div>${items.length?items.map(x=>itemHtml(c.id,kind,x)).join(''):'<p class="muted">本类暂无推荐。</p>'}</section>`).join('');$('clientView').innerHTML=`<section class="clientbox"><div class="bar"><h2>${esc(c.name)}</h2><span class="status ${c.detected?'ok':'warn'}">${c.detected?'已检测':'未检测到'}</span></div><p class="muted">${c.config_found?'发现配置目录/文件':c.binary_found?'仅在 PATH 中发现命令':'没有发现配置或可执行命令'}；盘点检测到 ${c.installed_count} 个本客户端已装项。${!c.detected?'未检测客户端推荐仅供浏览，不参与本地状态统计。':''}</p><div class="status-summary"><span>已安装 ${counts.installed||0}</span><span>已下载未安装 ${counts.downloaded_not_installed||0}</span><span>未下载 ${counts.not_downloaded||0}</span><span>未知 ${counts.unknown||0}</span></div></section>${sections}`;document.querySelectorAll('[data-install]').forEach(b=>b.onclick=()=>makePlan([{client:b.dataset.install,kind:b.dataset.kind}]));bindItemPlans();applyFilters()}
function syncChosen(){const selected=selectedItems();$('selectedBtn').disabled=selected.length===0||busy;$('selectedBtn').textContent=selected.length?`批量安装所选（${selected.length}）`:'安装所选项';if(selected.length)$('status').textContent=`已选择 ${selected.length} 项；目标：${$('batchTarget').selectedOptions?.[0]?.textContent||'全局'}；先预览，再确认执行。`}
async function refresh(){setBusy(true);setStatus('正在只读扫描客户端配置与本地包缓存…');try{state=await api('/api/scan',{});currentClient=currentClient||'global';showStats();fillBatchTargets();fillConfig(state.config);renderClient();setStatus('查验完成；没有修改客户端配置。','ok');await refreshLogs()}catch(e){setStatus('查验失败：'+e.message,'bad')}finally{setBusy(false)}}
async function makePlan(scopes,selected=null){setBusy(true);try{const d=await api('/api/plan',{scopes,selected});currentPlan=d.plan_id;planReady=d.items.some(x=>!x.skip);const labels={not_downloaded:'未下载',downloaded_not_installed:'已下载但未安装',installed:'已安装',unknown:'未知'};$('planItems').innerHTML=d.items.length?d.items.map(x=>`<div class="item"><strong>${esc(x.client_name)} / ${esc(KIND_LABEL[x.kind])} / ${esc(x.name)}</strong><div class="item-meta"><span class="status">${esc(labels[x.download_state]||'未知')}</span>${x.skip?'<span class="status ok">跳过，不重复安装</span>':x.automatic?'<span class="status warn">可自动执行</span>':'<span class="status">需手动处理</span>'}</div>${x.source_url?`<div><a href="${esc(x.source_url)}" target="_blank" rel="noreferrer">项目来源</a></div>`:''}<div class="muted">${esc(x.download_note||'')}</div><pre>${x.automatic?esc(x.argv.join(' ')):x.skip?'不会运行命令。':('不会运行未经验证的命令。 '+esc(x.manual_hint||'请使用客户端内置市场或官方安装说明。'))}</pre></div>`).join(''):'<p>没有符合条件的项目。</p>';$('planBox').classList.remove('hidden');$('riskAck').checked=false;$('confirmInstall').disabled=!planReady;setStatus(`预览清单：${d.items.length} 项，可自动 ${d.automatic_count}，需手动 ${d.manual_count}，跳过 ${d.skipped_count||0}。`)}catch(e){setStatus('生成安装清单失败：'+e.message,'bad')}finally{setBusy(false)}}
$('scanBtn').onclick=refresh;$('cfgToggle').onclick=()=>$('cfgBody').classList.toggle('hidden');$('selectedBtn').onclick=buildBatchPlan;$('globalBtn').onclick=()=>{if(!state)return;const scopes=[];state.clients.filter(c=>c.detected).forEach(c=>KINDS.forEach(k=>scopes.push({client:c.id,kind:k})));makePlan(scopes)};$('closePlan').onclick=()=>{$('planBox').classList.add('hidden');currentPlan=null;planReady=false;$('confirmInstall').disabled=true};$('confirmInstall').onclick=async()=>{if(!currentPlan)return;setBusy(true);try{const d=await api('/api/install',{plan_id:currentPlan,confirmed:true,risk_ack:$('riskAck').checked});currentPlan=null;planReady=false;$('planBox').classList.add('hidden');setStatus(`安装流程：成功 ${d.results.filter(x=>x.status==='ok').length}，失败 ${d.results.filter(x=>x.status==='error').length}，需手动 ${d.results.filter(x=>x.status==='manual').length}，跳过 ${d.results.filter(x=>x.status==='skipped').length}。`);await refresh()}catch(e){setStatus('安装未执行：'+e.message,'bad')}finally{setBusy(false)}};
$('saveCfg').onclick=async()=>{setBusy(true);try{const keys=['search_endpoint','search_tool','fetch_tool','llm_backend','llm_model','llm_effort','pi_command','dsh_template','codex_template','remote_endpoint','remote_model','dsh_profile'];const body={};keys.forEach(k=>body[k]=$(k).value);if($('remote_api_key').value)body.remote_api_key=$('remote_api_key').value;if($('search_api_key').value)body.search_api_key=$('search_api_key').value;body.clear_remote_api_key=$('clearRemoteKey').checked;body.clear_search_api_key=$('clearSearchKey').checked;const c=await api('/api/config',body);fillConfig(c);setStatus('配置已保存在本机私有目录；凭证未回显。','ok')}catch(e){setStatus('配置未保存：'+e.message,'bad')}finally{setBusy(false)}};
$('searchBtn').onclick=async()=>{if(!confirm('将按配置调用搜索 MCP 和 LLM，并把符合条件的新推荐保存在本机。继续？'))return;setBusy(true);setStatus('正在进行用户触发的搜索与更新；无自动重试…');try{const d=await api('/api/search',{});setStatus(`更新完成：新增 ${d.count} 项；未凑数。`,'ok');currentClient=currentClient||'pi';await refresh()}catch(e){setStatus('搜索/更新失败：'+e.message,'bad');await refreshLogs()}finally{setBusy(false)}};
async function refreshLogs(){try{const d=await api('/api/logs');$('logView').innerHTML=d.logs.length?d.logs.map(x=>`<div class="logrow"><strong>${esc(x.timestamp)} · ${esc(x.event)}</strong><div>${esc(x.client||'')} ${esc(x.item||'')} ${esc(x.message||'')}</div>${x.exit_code!==undefined?`<span class="muted">exit ${esc(x.exit_code)}</span>`:''}</div>`).join(''):'<p class="muted">暂无日志。</p>'}catch(e){$('logView').textContent='读取日志失败：'+e.message}}
$('logsBtn').onclick=refreshLogs;$('repairBtn').onclick=async()=>{if(!confirm('将把最近安装错误的脱敏摘要交给已配置 LLM。LLM 只能选择手动建议或重试同一条安全命令一次；继续？'))return;setBusy(true);$('repairView').textContent='正在诊断…';try{const d=await api('/api/repair',{});$('repairView').textContent=d.message+(d.result?' · '+d.result:'');setStatus('修复流程结束：'+d.status,d.status==='ok'?'ok':'warn');await refreshLogs()}catch(e){$('repairView').textContent=e.message;setStatus('修复失败：'+e.message,'bad')}finally{setBusy(false)}};
['filterSearch','tierFilter','kindFilter','statusFilter'].forEach(id=>{const el=$(id);el.addEventListener(id==='filterSearch'?'input':'change',applyFilters)});
refresh();
</script></body></html>'''


class Handler(__import__("http.server").server.BaseHTTPRequestHandler):
    server_version = "TCR/1.0"

    def log_message(self, fmt, *args):
        # Avoid writing client addresses, URLs, tokens, or request bodies to logs.
        return

    @property
    def app(self):
        return self.server.app

    def send_json(self, status, payload):
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(raw)

    def authorized(self):
        host = self.headers.get("Host", "").split(":", 1)[0].strip("[]").lower()
        if host not in ("127.0.0.1", "localhost", "::1"):
            return False
        return secrets.compare_digest(self.headers.get("X-TCR-Token", ""), self.server.token)

    def read_body(self):
        length = int(self.headers.get("Content-Length", "0"))
        if length < 0 or length > MAX_BODY:
            raise ValueError("Request too large")
        data = self.rfile.read(length) if length else b"{}"
        obj = json.loads(data.decode("utf-8"))
        if not isinstance(obj, dict):
            raise ValueError("JSON body must be an object")
        return obj

    def do_GET(self):
        if self.path == "/":
            page = HTML_PAGE.replace("__TOKEN__", json.dumps(self.server.token))
            page = page.replace("__KIND_LABELS__", json.dumps(KIND_LABEL, ensure_ascii=False))
            raw = page.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; img-src 'none'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(raw)
            return
        if not self.authorized():
            self.send_json(403, {"error": "Forbidden"})
            return
        if self.path == "/api/logs":
            self.send_json(200, {"logs": self.app.get_logs()})
        elif self.path == "/api/state":
            self.send_json(200, self.app.public_state())
        else:
            self.send_json(404, {"error": "Not found"})

    def do_POST(self):
        if not self.authorized():
            self.send_json(403, {"error": "Forbidden"})
            return
        try:
            body = self.read_body()
            if self.path == "/api/scan":
                result = self.app.public_state()
            elif self.path == "/api/config":
                result = self.app.save_config(body)
                result["has_remote_api_key"] = bool(self.app.config.get("remote_api_key"))
            elif self.path == "/api/plan":
                result = self.app.build_plan(body.get("scopes"), body.get("selected"))
            elif self.path == "/api/install":
                result = {"results": self.app.execute_plan(body.get("plan_id"),
                                                            body.get("confirmed") is True,
                                                            body.get("risk_ack") is True)}
            elif self.path == "/api/search":
                result = self.app.search_update()
            elif self.path == "/api/repair":
                result = self.app.repair_latest()
            else:
                self.send_json(404, {"error": "Not found"})
                return
            self.send_json(200, result)
        except (ValueError, RuntimeError, OSError, socket.timeout) as exc:
            self.send_json(400, {"error": safe_text(exc, 600)})
        except Exception:
            self.send_json(500, {"error": "Operation failed; inspect the local activity log"})


def run_server(app, host="127.0.0.1", port=8765):
    from http.server import ThreadingHTTPServer
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("Only a loopback bind address is allowed")
    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    server.app = app
    server.token = secrets.token_urlsafe(32)
    stop_janitor = threading.Event()
    def janitor():
        while not stop_janitor.wait(3600):
            app.prune_logs()
    janitor_thread = threading.Thread(target=janitor, name="tcr-log-cleaner", daemon=True)
    janitor_thread.start()
    print("Termux 客户端推荐器已启动： http://127.0.0.1:%d/" % server.server_address[1], flush=True)
    print("停止服务请在此终端按 Ctrl+C。服务仅监听本机回环地址。", flush=True)
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        stop_janitor.set()
        server.server_close()


def self_test():
    # Fast no-network checks for parser, IDs, endpoint policy, and seven-day retention.
    import tempfile
    from types import SimpleNamespace
    from unittest.mock import patch
    rows = parse_catalog()
    assert rows and all(r["kind"] in KINDS and r["score"] in range(1, 6) for r in rows)
    assert all(r["tier"] == tier_for_score(r["score"]) for r in rows)
    assert all(set(r["clients"]) <= set(CLIENT_IDS) for r in rows)
    assert [tier_for_score(x) for x in (5, 4, 3, 2, 1)] == ["required", "important", "important", "optional", "optional"]
    assert specificity_for_clients(["pi"]) == {"specificity": "exclusive", "specific_client": "pi"}
    assert specificity_for_clients(["pi", "codex"])["specificity"] == "common"
    assert set(KIND_LABEL) == set(KINDS) and "__KIND_LABELS__" in HTML_PAGE
    theme_css = HTML_PAGE.split("<style>", 1)[1].split("</style>", 1)[0]
    theme_blocks = {match.group(1): match.group(2) for match in re.finditer(
        r':root\[data-theme="([^"]+)"\]\{([^}]+)\}', theme_css)}
    expected_themes = {"default", "comfort", "deep-sea"}
    theme_tokens = {"--bg", "--panel", "--panel2", "--line", "--text", "--muted", "--green", "--orange", "--red", "--blue", "--accent", "--page-glow", "--header-bg", "--card-start", "--card-end", "--filter-bg", "--status-bg", "--button-bg", "--button-text", "--button-border", "--secondary-bg", "--secondary-text", "--secondary-border", "--danger-bg", "--danger-text", "--danger-border", "--active-text", "--score", "--input-bg", "--input-border", "--input-text", "--notice-bg", "--pre-bg", "--pre-border", "--pre-text", "--client-border", "--tier-required", "--tier-required-border", "--tier-important", "--tier-important-border", "--tier-optional", "--tier-optional-border", "--scope-exclusive", "--scope-exclusive-border", "--scope-common", "--scope-common-border", "--shadow"}
    assert set(theme_blocks) == expected_themes, set(theme_blocks)
    for theme_name, block in theme_blocks.items():
        assert set(re.findall(r"(--[a-z0-9-]+)\s*:", block)) == theme_tokens, theme_name
    def relative_luminance(color):
        value = color.lstrip("#")[:6]
        channels = [int(value[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        linear = [channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4
                  for channel in channels]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]
    def contrast_ratio(foreground, background):
        lighter, darker = sorted((relative_luminance(foreground), relative_luminance(background)), reverse=True)
        return (lighter + 0.05) / (darker + 0.05)
    contrast_pairs = [("--text", "--bg"), ("--text", "--panel"), ("--muted", "--panel"),
                      ("--green", "--status-bg"), ("--orange", "--status-bg"), ("--red", "--status-bg"),
                      ("--button-text", "--button-bg"), ("--secondary-text", "--secondary-bg"),
                      ("--danger-text", "--danger-bg"), ("--active-text", "--accent"),
                      ("--score", "--panel"), ("--input-text", "--input-bg"),
                      ("--pre-text", "--pre-bg"), ("--tier-required", "--status-bg"),
                      ("--tier-important", "--status-bg"), ("--tier-optional", "--status-bg"),
                      ("--scope-exclusive", "--status-bg"), ("--scope-common", "--status-bg")]
    for theme_name, block in theme_blocks.items():
        palette = dict(re.findall(r"(--[a-z0-9-]+):([^;]+)", block))
        assert min(contrast_ratio(palette[fg], palette[bg]) for fg, bg in contrast_pairs) >= 4.5, theme_name
    ui_script_for_theme = HTML_PAGE.split("<script>", 1)[1].split("</script>", 1)[0]
    for marker in ("THEME_STORAGE_KEY='tcr-theme'", "function applyTheme", "function initTheme", "function cycleTheme", "localStorage.getItem", "localStorage.setItem", "data-theme"):
        assert marker in ui_script_for_theme, marker
    assert 'id="themeBtn"' in HTML_PAGE and all(f"id:'{theme}'" in ui_script_for_theme for theme in expected_themes)
    for label in ("全局通用", "必备", "重要", "可选", "客户端专属", "通用共享",
                  "filterSearch", "tierFilter", "kindFilter", "statusFilter", "批量安装目标",
                  "未下载", "已下载但未安装", "已安装", "本地清单", "本地来源", "留空继承", "客户端未检测"):
        assert label in HTML_PAGE, label
    assert tier_label("required") == "必备" and tier_label("important") == "重要" and tier_label("optional") == "可选"
    repo_rec = {"name": "Friendly title", "kind": "plugin",
                "source_url": "https://github.com/ExampleOrg/unique-plugin.git"}
    assert recommendation_matches(repo_rec, {"name": "unique-plugin", "kind": "plugin"})
    scoped_rec = {"name": "Scoped Package", "kind": "plugin",
                  "install_hint": "pi install npm:@ExampleOrg/scoped-package"}
    assert recommendation_matches(scoped_rec,
                                  {"name": "@exampleorg/scoped_package", "kind": "plugin"})
    assert recommendation_matches({"name": "GitHub MCP Server", "kind": "mcp"},
                                  {"name": "github", "kind": "mcp"})
    match_fixtures = [
        ({"name": "MCP Toolbox for Databases", "kind": "mcp",
          "source_url": "https://github.com/googleapis/mcp-toolbox-sdk"},
         {"name": "toolbox", "kind": "mcp", "command": "npx",
          "args": ["-y", "@googleapis/mcp-toolbox-sdk"]}),
        ({"name": "OpenViking OpenCode Plugin", "kind": "plugin",
          "source_url": "https://www.npmjs.com/package/@openviking/opencode-plugin"},
         {"name": "@OpenViking/opencode_plugin@1.2.3", "kind": "plugin"}),
        ({"name": "pi-web-access", "kind": "plugin"},
         {"name": "web_access", "kind": "plugin"}),
        ({"name": "Code Review", "kind": "plugin", "source_url": "https://claude.com/plugins"},
         {"name": "code-review@claude-plugins-official", "kind": "plugin"}),
        ({"name": "Serena", "kind": "mcp", "source_url": "https://github.com/oraios/serena"},
         {"name": "custom-server", "kind": "mcp", "url": "https://github.com/oraios/serena"}),
        ({"name": "GitHub MCP Server", "kind": "mcp"},
         {"name": "github-plugin", "kind": "plugin"}),
        ({"name": "MCP Toolbox for Databases", "kind": "mcp",
          "source_url": "https://github.com/googleapis/mcp-toolbox-sdk"},
         {"name": "MCP_Toolbox_SDK", "kind": "mcp"}),
        ({"name": "Chrome DevTools MCP", "kind": "mcp",
          "source_url": "https://www.npmjs.com/package/chrome-devtools-mcp"},
         {"name": "chrome-devtools-plugin", "kind": "plugin"}),
        ({"name": "Superpowers", "kind": "skill",
          "source_url": "https://github.com/obra/superpowers"},
         {"name": "brainstorming", "kind": "skill"}),
        ({"name": "Serena", "kind": "mcp"},
         {"name": "Serena", "kind": "plugin"}),
        ({"name": "Serena", "kind": "mcp",
          "source_url": "https://github.com/oraios/serena"},
         {"name": "local-tool", "kind": "plugin",
          "repository": "https://github.com/oraios/serena"}),
        ({"name": "skillshare", "kind": "other"},
         {"name": "skillshare", "kind": "plugin"}),
    ]
    assert all(recommendation_matches_for_scope(rec, entry)
               for rec, entry in match_fixtures), [
                   (rec["name"], entry["name"])
                   for rec, entry in match_fixtures
                   if not recommendation_matches_for_scope(rec, entry)]
    assert not recommendation_matches_for_scope(
        {"name": "Serena", "kind": "mcp"}, {"name": "serenabot", "kind": "mcp"})
    assert not recommendation_matches_for_scope(
        {"name": "Serena", "kind": "mcp"}, {"name": "serena-helper", "kind": "plugin"})
    assert not recommendation_matches_for_scope(
        {"name": "@archcore/opencode-plugin", "kind": "plugin"},
        {"name": "@openviking/opencode-plugin", "kind": "plugin"})
    assert Recommender.__new__(Recommender).package_spec_for(
        {"name": "MCP Toolbox", "install_hint": "npx -y @googleapis/mcp-toolbox-sdk"},
        "codex") == "@googleapis/mcp-toolbox-sdk"
    with tempfile.TemporaryDirectory(dir=str(APP_DIR)) as artifact_root:
        artifact_home = Path(artifact_root) / "home"
        downloads = artifact_home / "Downloads"
        downloads.mkdir(parents=True)
        (downloads / "mcp-toolbox-sdk-main.zip").write_bytes(b"fixture")
        checkout = artifact_home / "workspace" / "oraios" / "serena"
        checkout.mkdir(parents=True)
        artifact_index = downloaded_artifact_index(artifact_home)
        assert recommendation_download_candidates(match_fixtures[0][0]) & artifact_index
        assert recommendation_download_candidates(match_fixtures[4][0]) & artifact_index
        memory_rec = {"name": "@hcflabs/pi-memory", "kind": "plugin"}
        assert not recommendation_download_candidates(memory_rec) & _artifact_variants("memory-main.zip")
        assert recommendation_download_candidates(memory_rec) & _artifact_variants("pi-memory-main.zip")
        assert not recommendation_download_candidates({
            "name": "Gmail", "kind": "plugin",
            "source_url": "https://developers.openai.com/codex/plugins"}) & _artifact_variants("gmail-main.zip")
        scoped_download_recs = [
            {"name": "@archcore/opencode-plugin", "kind": "plugin"},
            {"name": "@openviking/opencode-plugin", "kind": "plugin"},
        ]
        ambiguous = ambiguous_scoped_aliases(scoped_download_recs)
        assert "opencodeplugin" in ambiguous
        assert not ((recommendation_download_candidates(scoped_download_recs[0]) - ambiguous) &
                    _artifact_variants("opencode-plugin-main.zip"))
        generic_alias_rec = {"name": "modelcontextprotocol/servers 参考实现", "kind": "mcp",
                             "source_url": "https://github.com/modelcontextprotocol/servers"}
        assert not recommendation_download_candidates(generic_alias_rec) & {"memory"}
        assert Recommender.__new__(Recommender).download_state(
            match_fixtures[0][0], "codex", "missing", {}, local_download_match=True
        )[0] == "downloaded_not_installed"
    print("MATCH_FIXTURES_OK installed=%d/%d negative=3/3 download_artifact=1" %
          (len(match_fixtures), len(match_fixtures)))
    shared = {"id": "shared", "name": "Shared tool", "kind": "plugin", "clients": ["pi", "codex"],
              "score": 5, "tier": "required", "status": "missing", "download_state": "downloaded_not_installed",
              "install_hint": "pi install npm:shared-tool",
              "source_url": "https://example.test/shared", "details": "A shared entry"}
    exclusive = {**shared, "id": "exclusive", "name": "Pi-only", "clients": ["pi"]}
    duplicate = {**shared, "id": "shared-duplicate", "score": 4, "details": "duplicate presentation"}
    fixture_clients = [
        {"id": "pi", "recommendations": {"plugin": [{**shared}], "mcp": [], "skill": [], "other": []}},
        {"id": "codex", "recommendations": {"plugin": [{**shared, "download_state": "installed"}], "mcp": [], "skill": [], "other": []}},
    ]
    common_rows = global_recommendations(fixture_clients, [shared, duplicate, exclusive], ["pi", "codex"])
    assert len(common_rows) == 1 and common_rows[0]["name"] == "Shared tool"
    assert common_rows[0]["status_summary"]["missing"] == 2
    assert common_rows[0]["download_state_summary"]["downloaded_not_installed"] == 1
    assert common_rows[0]["download_state_summary"]["installed"] == 1
    assert {x["client"]: x["download_state"] for x in common_rows[0]["client_statuses"]} == {
        "pi": "downloaded_not_installed", "codex": "installed"}
    assert common_rows[0]["specificity"] == "common"
    repo_global = {**shared, "name": "Friendly title", "source_url": "https://github.com/ExampleOrg/unique-plugin.git"}
    repo_clients = [
        {"id": "pi", "recommendations": {"plugin": [{**shared, "name": "unique-plugin",
            "status": "installed", "download_state": "installed"}], "mcp": [], "skill": [], "other": []}},
        {"id": "codex", "recommendations": {"plugin": [{**shared, "name": "unique-plugin",
            "status": "missing", "download_state": "not_downloaded"}], "mcp": [], "skill": [], "other": []}},
    ]
    repo_summary = global_recommendations(repo_clients, [repo_global], ["pi", "codex"])[0]
    assert repo_summary["download_state_summary"]["installed"] == 1
    assert repo_summary["client_statuses"][0]["id"] == "shared"

    with tempfile.TemporaryDirectory(dir=str(APP_DIR)) as temp_root:
        root = Path(temp_root)
        home_root = root / "home"
        downloads = home_root / "Downloads"
        downloads.mkdir(parents=True)
        (downloads / "anthropics-skills-main.zip").write_bytes(b"fixture")
        app = Recommender(home=home_root, data_dir=root / "private")
        fake_inventory = {
            "dsh": lambda home: [
                {"name": "@anionex/dsh-vision-toolkit", "kind": "plugin"},
                {"name": "github-plugin", "kind": "plugin"},
            ],
            "codex": lambda home: [
                {"name": "database-toolbox", "kind": "mcp",
                 "repository": "https://github.com/googleapis/mcp-toolbox-sdk"},
            ],
            "pi": lambda home: [
                {"name": "pi-web-access", "kind": "plugin"},
                {"name": "toolbox", "kind": "mcp", "command": "npx",
                 "args": ["-y", "@googleapis/mcp-toolbox-sdk"]},
                {"name": "locally-installed-custom-plugin", "kind": "plugin",
                 "source": "~/.pi/agent/settings.json extensions"},
                {"name": "github.com/example/local-checkout-unique", "kind": "plugin",
                 "source": "~/.pi/agent/git/github.com"},
                {"name": "github.com/example/pi-todo", "kind": "plugin",
                 "source": "~/.pi/agent/git/github.com"},
            ],
            "opencode": lambda home: [
                {"name": "@OpenViking/opencode_plugin@1.2.3", "kind": "plugin"},
            ],
            "claude": lambda home: [
                {"name": "code-review@claude-plugins-official", "kind": "plugin"},
            ],
        }
        detected_fixture_clients = {client: True for client in fake_inventory}
        with patch.object(inventory, "detect_clients", return_value=(detected_fixture_clients, {})), \
             patch.object(inventory, "dedupe_within_client", side_effect=lambda entries: entries), \
             patch.dict(inventory.COLLECTORS, fake_inventory), \
             patch.object(app, "npm_cache_lookup", side_effect=lambda packages: {
                 package: package == "pi-mcp-adapter" for package in packages}):
            scan_state = app.scan()
        pi_all_rows = [r for group in scan_state["clients"][CLIENT_IDS.index("pi")]["recommendations"].values()
                       for r in group]
        pi_rows = {normalize_name(r["name"]): r for r in pi_all_rows}
        assert sum(normalize_name(r["name"]) == normalize_name("pi-web-access")
                   for r in pi_all_rows) == 1
        assert pi_rows["piwebaccess"]["download_state"] == "installed"
        assert pi_rows["piwebaccess"]["local_source"] == "本地已装"
        local_only = pi_rows["locallyinstalledcustomplugin"]
        assert local_only["status"] == "installed"
        assert local_only["download_state"] == "installed"
        assert local_only["local_source"] == "本地已装"
        local_download = pi_rows["githubcomexamplelocalcheckoutunique"]
        assert local_download["status"] == "missing"
        assert local_download["download_state"] == "downloaded_not_installed"
        assert local_download["local_source"] == "本地已下载"
        assert pi_rows["pimcpadapter"]["download_state"] == "downloaded_not_installed"
        assert pi_rows["pimcpextension"]["download_state"] == "not_downloaded"
        assert pi_rows["pitodo"]["status"] == "missing"
        assert pi_rows["pitodo"]["download_state"] == "downloaded_not_installed"
        assert pi_rows["mcptoolboxfordatabases"]["status"] == "installed"
        assert pi_rows["anthropicsskills"]["download_state"] == "downloaded_not_installed"
        assert scan_state["download_state_counts"]["installed"] == (
            scan_state["catalog_download_state_counts"]["installed"] +
            scan_state["local_merge_counts"]["installed"])
        assert scan_state["download_state_counts"]["downloaded_not_installed"] == (
            scan_state["catalog_download_state_counts"]["downloaded_not_installed"] +
            scan_state["local_merge_counts"]["downloaded_not_installed"])
        assert scan_state["local_merge_counts"]["installed"] == 1
        assert scan_state["local_merge_counts"]["downloaded_not_installed"] == 1
        assert scan_state["download_state_counts"]["installed"] >= 6
        assert scan_state["download_state_counts"]["downloaded_not_installed"] >= 2
        assert scan_state["download_state_counts"]["not_downloaded"] >= 1
        assert scan_state["download_state_counts"]["unknown"] == 0
        assert scan_state["totals"]["unknown"] == 0
        print("SYNTHETIC_SCAN_OK detected=%d installed_before_merge=%d installed_after_merge=%d local_installed_added=%d downloaded_before_merge=%d downloaded_after_merge=%d local_downloaded_added=%d unknown=%d" % (
            len(scan_state["detected"]), scan_state["catalog_download_state_counts"]["installed"],
            scan_state["download_state_counts"]["installed"], scan_state["local_merge_counts"]["installed"],
            scan_state["catalog_download_state_counts"]["downloaded_not_installed"],
            scan_state["download_state_counts"]["downloaded_not_installed"],
            scan_state["local_merge_counts"]["downloaded_not_installed"],
            scan_state["download_state_counts"]["unknown"]))
        codex_rows = {normalize_name(r["name"]): r for group in
                      scan_state["clients"][CLIENT_IDS.index("codex")]["recommendations"].values()
                      for r in group}
        assert codex_rows["mdxtomgptinstruct"]["status"] == "missing"
        assert codex_rows["mdxtomgptinstruct"]["download_state"] == "not_downloaded"
        dsh_rows = {normalize_name(r["name"]): r for group in
                    scan_state["clients"][CLIENT_IDS.index("dsh")]["recommendations"].values() for r in group}
        opencode_rows = {normalize_name(r["name"]): r for group in
                         scan_state["clients"][CLIENT_IDS.index("opencode")]["recommendations"].values() for r in group}
        claude_rows = {normalize_name(r["name"]): r for group in
                       scan_state["clients"][CLIENT_IDS.index("claude")]["recommendations"].values() for r in group}
        assert codex_rows["mcptoolboxfordatabases"]["status"] == "installed"
        assert dsh_rows["anionexdshvisiontoolkit"]["status"] == "installed"
        assert dsh_rows["githubmcpserver"]["status"] == "installed"
        assert opencode_rows["openvikingopencodeplugin"]["status"] == "installed"
        assert claude_rows["codereview"]["status"] == "installed"
        global_github = next(r for r in scan_state["global_recommendations"]
                             if r["name"] == "GitHub MCP Server")
        assert next(x for x in global_github["client_statuses"] if x["client"] == "dsh")["status"] == "installed"
        with patch.object(inventory, "detect_clients", return_value=({"pi": True}, {})), \
             patch.dict(inventory.COLLECTORS, {"pi": lambda home: (_ for _ in ()).throw(OSError("fixture read failure"))}), \
             patch.object(app, "npm_cache_lookup", return_value={}):
            failed_state = app.scan()
        failed_pi = next(c for c in failed_state["clients"] if c["id"] == "pi")
        failed_row = failed_pi["recommendations"]["plugin"][0]
        assert failed_row["status"] == "unknown"
        assert "fixture read failure" in failed_row["download_note"]
        with patch("shutil.which", return_value="/usr/bin/npm"), patch(
                "subprocess.run", return_value=SimpleNamespace(returncode=0,
                    stdout="make-fetch-happen:request-cache:https://registry.npmjs.org/shared-tool\n")):
            assert app.npm_cache_contains("shared-tool") is False  # Metadata is not a package tarball.
        with patch("shutil.which", return_value="/usr/bin/npm"), patch(
                "subprocess.run", return_value=SimpleNamespace(returncode=0,
                    stdout="make-fetch-happen:request-cache:https://registry.npmjs.org/shared-tool/-/shared-tool-1.2.3.tgz\n")):
            assert app.npm_cache_contains("shared-tool") is True
        with patch("shutil.which", return_value="/usr/bin/npm"), patch(
                "subprocess.run", return_value=SimpleNamespace(returncode=0,
                    stdout="make-fetch-happen:request-cache:https://registry.npmjs.org/@exampleorg%2fscoped-package/-/scoped-package-1.2.3.tgz\n")):
            assert app.npm_cache_contains("@ExampleOrg/scoped-package@1.2.3") is True
        secret = "offline-test-search-key-do-not-leak"
        saved = app.save_config({"search_api_key": secret})
        assert secret not in json.dumps(saved, ensure_ascii=False)
        assert secret not in json.dumps(app.safe_config(), ensure_ascii=False)
        app.save_config({"search_api_key": ""})
        assert app.config["search_api_key"] == secret
        posted = {}
        response = SimpleNamespace(status_code=200, headers={}, text='{"jsonrpc":"2.0","result":{"ok":true}}')
        fake_requests = SimpleNamespace(post=lambda url, **kwargs: (posted.update({"url": url, **kwargs}) or response))
        with patch.dict(sys.modules, {"requests": fake_requests}):
            mcp_result, _ = app.mcp_request({"jsonrpc": "2.0", "id": 9, "method": "initialize"})
        assert mcp_result["result"]["ok"] and posted["headers"]["Authorization"] == "Bearer " + secret
        assert secret not in json.dumps(app.safe_config(), ensure_ascii=False)
        app.save_config({"clear_search_api_key": True})
        assert app.config["search_api_key"] == "" and not app.safe_config()["has_search_api_key"]
        posted.clear()
        with patch.dict(sys.modules, {"requests": fake_requests}):
            app.mcp_request({"jsonrpc": "2.0", "id": 10, "method": "tools/list"})
        assert "Authorization" not in posted["headers"]
        app.log("offline_test", message="no credential data")
        assert secret not in app.log_path.read_text(encoding="utf-8")

        prompt = "hello; keep as one argv value"
        app.config.update(llm_backend="pi", llm_model="provider/model-a", llm_effort="high")
        pi_args = app.llm_argv(prompt)
        assert pi_args == ["pi", "--model", "provider/model-a", "--thinking", "high", "-p", "--", prompt]
        app.config.update(llm_model="", llm_effort="")
        assert app.llm_argv(prompt) == ["pi", "-p", "--", prompt]
        app.config.update(llm_backend="codex", codex_template="codex exec {prompt}",
                          llm_model="gpt-test", llm_effort="medium")
        codex_args = app.llm_argv(prompt)
        assert codex_args == ["codex", "exec", "--model", "gpt-test", "-c",
                              "model_reasoning_effort=medium", prompt]
        app.config.update(llm_backend="dsh", dsh_template="dsh --profile headless {model} {effort} {prompt}")
        assert app.llm_argv(prompt) == ["dsh", "--profile", "headless", "gpt-test", "medium", prompt]
        app.config.update(llm_model="", llm_effort="", dsh_template="dsh --profile headless {prompt}")
        assert app.llm_argv(prompt) == ["dsh", "--profile", "headless", prompt]

        planned_rec_pi = {**shared, "id": "pi-shared", "status": "missing"}
        planned_rec_codex = {**shared, "id": "codex-shared", "status": "missing"}
        plan_clients = []
        for cid, rec in (("pi", planned_rec_pi), ("codex", planned_rec_codex)):
            plan_clients.append({"id": cid, "recommendations": {"plugin": [rec], "mcp": [], "skill": [], "other": []}})
        plan_state = {"clients": plan_clients, "detected": ["pi", "codex"], "totals": {}}
        app.scan = lambda: plan_state
        app.npm_cache_contains = lambda package: False
        single = app.build_plan([{"client": "pi", "kind": "plugin"}],
                                [{"client": "pi", "kind": "plugin", "id": "pi-shared"}])
        assert len(single["items"]) == 1 and single["items"][0]["download_state"] == "not_downloaded"
        assert single["items"][0]["automatic"]
        global_plan = app.build_plan([{"client": c, "kind": "plugin"} for c in ("pi", "codex")],
                                     [{"client": "pi", "kind": "plugin", "id": "pi-shared"},
                                      {"client": "codex", "kind": "plugin", "id": "codex-shared"}])
        assert len(global_plan["items"]) == 2
        client_plan = app.build_plan([{"client": "pi", "kind": "plugin"}])
        assert len(client_plan["items"]) == 1 and client_plan["items"][0]["client"] == "pi"
        app.npm_cache_contains = lambda package: True
        cached_plan = app.build_plan([{"client": "pi", "kind": "plugin"}],
                                     [{"client": "pi", "kind": "plugin", "id": "pi-shared"}])
        assert cached_plan["items"][0]["download_state"] == "downloaded_not_installed"
        assert "仍可能联网" in cached_plan["items"][0]["download_note"]
        installed_rec = {**planned_rec_pi, "status": "installed"}
        plan_state["clients"][0]["recommendations"]["plugin"] = [installed_rec]
        installed_plan = app.build_plan([{"client": "pi", "kind": "plugin"}],
                                        [{"client": "pi", "kind": "plugin", "id": "pi-shared"}])
        assert installed_plan["items"][0]["download_state"] == "installed" and installed_plan["items"][0]["skip"]
        skipped = app.execute_plan(installed_plan["plan_id"], True, True)
        assert skipped[0]["status"] == "skipped"
        plan_state["clients"][0]["recommendations"]["plugin"] = [{
            **planned_rec_pi, "id": "local-download", "origin": "local_inventory",
            "local_inventory": True, "status": "missing",
            "download_state": "downloaded_not_installed"}]
        local_only_plan = app.build_plan([{"client": "pi", "kind": "plugin"}])
        assert local_only_plan["items"] == []
        assert app.download_state(shared, "pi", "unknown", {})[0] == "unknown"
        assert app.download_state(shared, "zed", "not_applicable", {})[0] == "not_applicable"

    assert parse_mcp_response('{"jsonrpc":"2.0","result":{"ok":true}}')["result"]["ok"]
    assert parse_mcp_response('event: message\ndata: {"jsonrpc":"2.0","result":{"ok":true}}\n\n')["result"]["ok"]
    assert build_tool_args({"properties": {"query": {"type": "string"}, "limit": {"type": "integer"}}}, query="q")["limit"] == 5
    try:
        clean_endpoint("https://u:p@localhost")
        raise AssertionError("userinfo endpoint accepted")
    except ValueError:
        pass
    with tempfile.TemporaryDirectory(dir=str(APP_DIR)) as tmp:
        path = Path(tmp) / "activity.jsonl"
        app = SimpleNamespace(log_path=path, _last_prune=0, _prune_lock=threading.Lock())
        path.write_text("\n".join([
            json.dumps({"timestamp": (now_utc()-dt.timedelta(days=8)).isoformat(), "event": "old"}),
            json.dumps({"timestamp": now_utc().isoformat(), "event": "new"}),
        ]) + "\n", encoding="utf-8")
        # Exercise the real pruning method without constructing paths under the user's home.
        Recommender.prune_logs(app, force=True)
        kept = [json.loads(x)["event"] for x in path.read_text(encoding="utf-8").splitlines()]
        assert kept == ["new"], kept
        shutil.rmtree(tmp)
    node = shutil.which("node")
    if node:
        ui_script = HTML_PAGE.split("<script>", 1)[1].split("</script>", 1)[0]
        ui_script = ui_script.replace("__TOKEN__", json.dumps("self-test-token"))
        ui_script = ui_script.replace("__KIND_LABELS__", json.dumps(KIND_LABEL, ensure_ascii=False))
        ui_script = ui_script.rsplit("\nrefresh();", 1)[0]
        harness = r'''const vm=require("node:vm");
const source=require("node:fs").readFileSync(0,"utf8");
const elements=new Map();
function element(){return {innerHTML:"",textContent:"",className:"",disabled:false,value:"all",dataset:{},onclick:null,title:"",setAttribute(name,value){this[name]=value},classList:{toggle(){},add(){},remove(){}},appendChild(){},addEventListener(){}}}
const document={documentElement:{dataset:{},setAttribute(name,value){this.dataset[name.replace(/^data-/,'')]=value}},getElementById(id){if(!elements.has(id))elements.set(id,element());return elements.get(id)},createElement(){return element()},querySelectorAll(){return []}};
const storedValues=new Map();const localStorage={getItem(key){return storedValues.has(key)?storedValues.get(key):null},setItem(key,value){storedValues.set(key,String(value))}};
const context={document,localStorage,fetch(){throw Error("unexpected network request")},confirm(){return true},console};
vm.runInNewContext(source+String.fromCharCode(10)+"globalThis.__test={renderClient,resolveBatchSelection,cycleTheme,initTheme,getTheme:()=>currentTheme,storageKey:THEME_STORAGE_KEY};",context);
if(context.__test.getTheme()!=="default"||document.documentElement.dataset.theme!=="default"||elements.get("themeBtn").textContent!=="配色：默认"||storedValues.has("tcr-theme"))throw Error("theme did not start at the unpersisted default");
elements.get("themeBtn").onclick();if(context.__test.getTheme()!=="comfort"||storedValues.get("tcr-theme")!=="comfort")throw Error("comfort theme did not persist");
context.__test.cycleTheme();if(context.__test.getTheme()!=="deep-sea"||storedValues.get("tcr-theme")!=="deep-sea")throw Error("deep-sea theme did not persist");
context.__test.cycleTheme();if(context.__test.getTheme()!=="default"||storedValues.get("tcr-theme")!=="default")throw Error("theme cycle did not wrap");
storedValues.set("tcr-theme","comfort");context.__test.initTheme();if(context.__test.getTheme()!=="comfort")throw Error("saved theme was not restored");
storedValues.set("tcr-theme","invalid");context.__test.initTheme();if(context.__test.getTheme()!=="default")throw Error("invalid saved theme did not fall back to default");
const sharedPi={id:"shared-pi",name:"Shared tool",kind:"plugin",clients:["pi","codex"],score:5,tier:"required",specificity:"common",status:"missing",download_state:"downloaded_not_installed",details:"shared fixture",source_url:""};
const sharedCodex={...sharedPi,id:"shared-codex",download_state:"installed"};
const exclusive={id:"pi-only",name:"Exclusive tool",kind:"plugin",clients:["pi"],score:3,tier:"important",specificity:"exclusive",status:"missing",download_state:"not_downloaded",details:"private fixture",source_url:""};
const localInstalled={id:"local-installed",name:"Local installed",kind:"plugin",clients:["pi"],score:0,tier:"optional",specificity:"exclusive",status:"installed",download_state:"installed",details:"local evidence",source_url:"",origin:"local_inventory",local_inventory:true,local_source:"本地已装",local_sources:["~/.pi/agent/settings.json"]};
const localDownloaded={id:"local-downloaded",name:"Local downloaded",kind:"plugin",clients:["pi"],score:0,tier:"optional",specificity:"exclusive",status:"missing",download_state:"downloaded_not_installed",details:"checkout evidence",source_url:"",origin:"local_inventory",local_inventory:true,local_source:"本地已下载",local_sources:["~/.pi/agent/git/github.com"]};
context.fixture={detected:["pi","codex"],download_state_counts:{installed:1,downloaded_not_installed:1,not_downloaded:1,unknown:0},global_recommendations:[{...sharedPi,client_statuses:[{client:"pi",client_name:"Pi",detected:true,id:"shared-pi",status:"missing",download_state:"downloaded_not_installed"},{client:"codex",client_name:"Codex",detected:true,id:"shared-codex",status:"installed",download_state:"installed"}],status_summary:{installed:1,missing:1,unknown:0,"seed-installed":0},download_state_summary:{installed:1,downloaded_not_installed:1,not_downloaded:0,unknown:0}}],clients:[{id:"pi",name:"Pi",detected:true,config_found:true,binary_found:false,installed_count:2,download_state_counts:{installed:1,downloaded_not_installed:1,not_downloaded:1,unknown:0},recommendations:{plugin:[sharedPi,exclusive,localInstalled,localDownloaded],mcp:[],other:[],skill:[]}},{id:"codex",name:"Codex",detected:true,config_found:true,binary_found:false,installed_count:1,download_state_counts:{installed:1,downloaded_not_installed:0,not_downloaded:0,unknown:0},recommendations:{plugin:[sharedCodex],mcp:[],other:[],skill:[]}}]};
vm.runInNewContext("state=fixture;currentClient='global';renderClient();",context);
const globalHtml=elements.get("clientView").innerHTML;
if(!globalHtml.includes("Shared tool")||globalHtml.includes("Exclusive tool")||!globalHtml.includes("通用共享")||!globalHtml.includes("单项安装计划")||!globalHtml.includes("Pi：已下载但未安装")||!globalHtml.includes("Codex：已安装")||!globalHtml.includes("本地已安装 1（逐客户端）"))throw Error("global view or per-client state missing");
vm.runInNewContext("currentClient='pi';renderClient();",context);
const clientHtml=elements.get("clientView").innerHTML;
if(!clientHtml.includes("Exclusive tool")||!clientHtml.includes("客户端专属")||!clientHtml.includes("通用共享")||!clientHtml.includes("本客户端状态：已下载但未安装")||!clientHtml.includes("本客户端状态：未下载")||!clientHtml.includes("本地已装")||!clientHtml.includes("本地已下载")||!clientHtml.includes("~/.pi/agent/settings.json"))throw Error("client specificity/status/local evidence labels missing");
const all=context.__test.resolveBatchSelection([{global:true,kind:"plugin",name:"Shared tool"},{global:false,client:"pi",kind:"plugin",id:"pi-only",name:"Exclusive tool"}],"global",context.fixture);
const one=context.__test.resolveBatchSelection([{global:true,kind:"plugin",name:"Shared tool"},{global:false,client:"pi",kind:"plugin",id:"pi-only",name:"Exclusive tool"}],"client:pi",context.fixture);
const crossClient=context.__test.resolveBatchSelection([{global:false,client:"pi",kind:"plugin",id:"shared-pi",name:"Shared tool"}],"client:codex",context.fixture);
if(all.selected.length!==3||one.selected.length!==2||one.selected.some(x=>x.client!=="pi")||crossClient.selected.length!==1||crossClient.selected[0].client!=="codex")throw Error("batch global/single-client target resolution failed");
for(const label of ["插件","MCP 工具","其它","skill"])if(!clientHtml.includes(label))throw Error("missing rendered category: "+label);
'''
        result = subprocess.run([node, "-e", harness], input=ui_script, text=True,
                                capture_output=True, timeout=15, check=False)
        assert result.returncode == 0, result.stderr or result.stdout
        print("UI_RUNTIME_OK theme=cycle,restore,fallback categories=%d" % len(KIND_LABEL))
    print("FEATURE_TESTS_OK groups=5 coverage=tier_global,mcp_auth,llm_argv,per_client_tri_state,batch_targets,plan_states")
    print("SELF_TEST_OK rows=%d" % len(rows))


def scan_json(app):
    return json.dumps(app.public_state(), ensure_ascii=False, indent=2)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Local Termux AI client recommender")
    parser.add_argument("--host", default="127.0.0.1", help="loopback address only")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--self-test", action="store_true", help="run offline checks and exit")
    parser.add_argument("--scan-json", action="store_true", help="read-only scan and JSON output")
    parser.add_argument("--home", help=argparse.SUPPRESS)
    parser.add_argument("--data-dir", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.port < 1 or args.port > 65535:
        parser.error("port must be in 1..65535")
    app = Recommender(home=args.home, data_dir=args.data_dir)
    if args.self_test:
        self_test()
        return 0
    if args.scan_json:
        print(scan_json(app))
        return 0
    run_server(app, args.host, args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
