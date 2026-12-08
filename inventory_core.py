#!/usr/bin/env python3
"""termux-client-inventory.py — Termux 多客户端只读盘点工具。

扫描同一台设备上各编程客户端的 MCP、skill、插件/扩展，
去重后输出总表 + 每个客户端各自的表。

检测优先：先扫各客户端的配置目录/文件是否存在，只盘点已检测到的
客户端（--all 强制扫全部，--client <名字> 只看单个客户端）。

只读：只读文件，不写任何配置、不改任何文件、不联网。
只用 Python 标准库，零 pip 依赖：python3 termux-client-inventory.py 即可。

支持的客户端（缺哪个就跳过哪个，不报错）：
  DSH    ~/.dsh/mcp.json（mcpServers）
         ~/.dsh/mcp-servers.json（桥接列表 [{id, url}]）
         ~/.dsh/profiles/*/cordis.patch.yml（dsh-mcp-client 的 serverName 条目）
         ~/.dsh/skills/*/SKILL.md（frontmatter 的 name/description）
         ~/.dsh/profiles/*/package.json（dependencies + dsh.profile.bundles）
         ~/.dsh/local-plugins/*（本地插件目录名）
  Codex  ~/.codex/config.toml（[mcp_servers.*]）
         ~/.codex/skills/*/SKILL.md
         ~/.codex/plugins/*（目录名）
  Pi     ~/.pi/agent/mcp.json（mcpServers）
         ~/.pi/agent/settings.json（extensions + packages）
         ~/.pi/agent/git/github.com/*/*（git 装的扩展）
         ~/.pi/agent/agents/*（全局 agent 定义）
         ~/.pi/agent/skills/*/SKILL.md、~/.pi/skills/*/SKILL.md
  OpenCode  ~/.config/opencode/opencode.json（mcp）
         ~/.config/opencode/skills/*/SKILL.md
         ~/.config/opencode/plugins/*（目录或 .ts/.js 文件）
  Claude Code  ~/.claude.json（mcpServers）
         ~/.claude/skills/*/SKILL.md
         ~/.claude/plugins/*（含 .claude-plugin/plugin.json 的目录；
         marketplaces/<市场>/ 只记市场本身一项，不算目录里的插件）
  Cursor  ~/.cursor/mcp.json（mcpServers）
         ~/.cursor/skills/*/SKILL.md
         ~/.cursor/extensions/*、~/.cursor/plugins/local/*
  Gemini CLI  ~/.gemini/settings.json（mcpServers）
         ~/.gemini/skills/*/SKILL.md
         ~/.gemini/extensions/*（含 gemini-extension.json 的目录）
  GitHub Copilot CLI  ~/.copilot/mcp-config.json（mcpServers）
         ~/.copilot/skills/*/SKILL.md
         ~/.copilot/extensions/*、~/.copilot/installed-plugins/*/*
  Cline  ~/.cline/data/settings/cline_mcp_settings.json（mcpServers）
         ~/.cline/skills/*/SKILL.md
         ~/.cline/plugins/*
  Windsurf  ~/.config/devin/mcp_config.json
         （旧路径 ~/.codeium/windsurf/mcp_config.json）
  Zed  ~/.config/zed/settings.json（context_servers）
  共享   ~/.agents/skills/*/SKILL.md（列为 shared，不归属某一客户端）

去重规则：
  同一种类 + 同名（大小写不敏感）跨客户端只算一项，总表标出它在哪些客户端有；
  同名但实现不同（URL 或命令+参数不同）则拆成多行并标注“同名不同实现”；
  同一客户端内同一项来自多个配置文件时合并，来源全部列出。

用法：
  python3 termux-client-inventory.py [--home PATH] [--json] [--all]
                                     [--client dsh|codex|pi|opencode|claude|cursor|gemini|copilot|cline|windsurf|zed|shared]
"""

import argparse
import json
import os
import re
import sys
from pathlib import Path

VERSION = "1.1.0"
CLIENTS = ("dsh", "codex", "pi", "opencode", "claude", "cursor",
           "gemini", "copilot", "cline", "windsurf", "zed", "shared")
KINDS = ("mcp", "skill", "plugin")
KIND_LABEL = {"mcp": "MCP", "skill": "Skill", "plugin": "插件/扩展"}
CLIENT_LABEL = {
    "dsh": "DSH",
    "codex": "Codex",
    "pi": "Pi",
    "opencode": "OpenCode",
    "claude": "Claude Code",
    "cursor": "Cursor",
    "gemini": "Gemini CLI",
    "copilot": "GitHub Copilot CLI",
    "cline": "Cline",
    "windsurf": "Windsurf",
    "zed": "Zed",
    "shared": "共享 ~/.agents/skills",
}

SECRET_KEY_RE = re.compile(
    r"(api[_-]?key|apikey|token|secret|passwd|password|auth|credential|bearer|session|cookie)",
    re.IGNORECASE,
)
FLAG_SECRET_RE = re.compile(
    r"^--?(api[_-]?key|token|secret|password|auth|bearer)$", re.IGNORECASE
)
BARE_TOKEN_RE = re.compile(r"^[A-Za-z0-9_\-]{24,}$")


def redact_url(url):
    """去掉 URL 里的 userinfo（user:pass@），其余原样。"""
    if not isinstance(url, str):
        return url
    return re.sub(r"(://[^/:\s]+:)[^@\s]+@", r"\1***@", url)


def redact_args(args):
    """命令参数脱敏：密钥类 key=value 只留 key；密钥 flag 的下一个值打码；裸长 token 打码。"""
    out = []
    mask_next = False
    for a in args:
        a = str(a)
        if mask_next:
            out.append("***")
            mask_next = False
            continue
        if FLAG_SECRET_RE.match(a):
            out.append(a)
            mask_next = True
            continue
        if "=" in a:
            k, _, v = a.partition("=")
            if SECRET_KEY_RE.search(k):
                out.append(k + "=***")
                continue
        if BARE_TOKEN_RE.match(a) and "/" not in a and "." not in a:
            out.append("***")
            continue
        out.append(a)
    return out


def norm_name(name):
    return str(name).strip().lower()


def norm_plugin(name):
    n = str(name).strip().lower()
    for prefix in ("npm:", "git:"):
        if n.startswith(prefix):
            n = n[len(prefix):]
    return n


def mcp_signature(entry):
    """MCP 的实现指纹：URL 或 命令+参数（小写归一）。"""
    url = entry.get("url")
    if url:
        return ("url", re.sub(r"/+$", "", url.strip().lower()))
    cmd = (entry.get("command") or "").strip().lower()
    args = " ".join(entry.get("args") or []).strip().lower()
    return ("cmd", (cmd + " " + args).strip())


def entry_detail(entry):
    """人类可读的一行详情：命令或 URL 或描述。"""
    if entry["kind"] == "mcp":
        url = entry.get("url")
        if url:
            return redact_url(url)
        cmd = entry.get("command") or ""
        args = redact_args(entry.get("args") or [])
        return (cmd + (" " + " ".join(args) if args else "")).strip() or "(未注明)"
    if entry["kind"] == "skill":
        return entry.get("description") or "(无描述)"
    return entry.get("description") or "(无描述)"


# ---------------- 文件读取小工具（只读，失败即跳过） ----------------

def read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def read_text(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return None


def parse_skill_md(path):
    """读 SKILL.md 开头的 --- frontmatter，取 name / description。"""
    text = read_text(path)
    if not text:
        return None
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    name = description = None
    for line in lines[1:]:
        if line.strip() == "---":
            break
        m = re.match(r"\s*name:\s*(.+?)\s*$", line)
        if m:
            name = m.group(1).strip().strip("\"'")
            continue
        m = re.match(r"\s*description:\s*(.+?)\s*$", line)
        if m:
            description = m.group(1).strip().strip("\"'")
    if not name:
        return None
    return {"name": name, "description": description or ""}


def scan_skills_dir(skills_root, client, source_prefix):
    """扫描 <root>/*/SKILL.md（含符号链接），返回 skill 条目。"""
    entries = []
    if not skills_root.is_dir():
        return entries
    for sub in sorted(skills_root.iterdir()):
        try:
            skill_file = sub / "SKILL.md"
            if not skill_file.is_file():
                continue
        except OSError:
            continue
        meta = parse_skill_md(skill_file)
        if not meta:
            continue
        entries.append({
            "name": meta["name"],
            "kind": "skill",
            "client": client,
            "source": f"{source_prefix}/{sub.name}/SKILL.md",
            "description": meta["description"],
        })
    return entries


def parse_cordis_patch(path, client):
    """解析 cordis.patch.yml 里的 dsh-mcp-client 条目（行扫描，不依赖 PyYAML）。

    兼容两种写法：
      A（真机）：- id: mcp-xxx / name: '@deepseek-ai/dsh-mcp-client' / serverName: xxx
      B：- insert: / serverName: xxx
    只取 serverName 附近 10 行内出现 dsh-mcp-client 或 - insert: 的条目。
    """
    text = read_text(path)
    if not text:
        return []
    lines = text.splitlines()
    entries = []
    for i, line in enumerate(lines):
        m = re.match(r"\s*serverName:\s*[\"']?([^\"'#\s]+)[\"']?\s*$", line)
        if not m:
            continue
        name = m.group(1)
        window_back = "\n".join(lines[max(0, i - 10):i])
        if "dsh-mcp-client" not in window_back and "insert:" not in window_back:
            continue
        transport = url = command = None
        args = []
        j = i + 1
        while j < len(lines) and j < i + 15:
            l = lines[j]
            if re.match(r"\s*-\s*id:\s*", l):
                break
            tm = re.match(r"\s*transport:\s*[\"']?([^\"'#\s]+)", l)
            if tm:
                transport = tm.group(1)
            um = re.match(r"\s*url:\s*[\"']?([^\"'#\s]+)", l)
            if um:
                url = um.group(1)
            cm = re.match(r"\s*command:\s*[\"']?(.+?)[\"']?\s*$", l)
            if cm:
                command = cm.group(1)
            am_flow = re.match(r"\s*args:\s*\[(.*)\]\s*(#.*)?$", l)
            if am_flow:
                inner = am_flow.group(1).strip()
                if inner:
                    args = [a or b for a, b in
                            re.findall(r"[\"']([^\"']+)[\"']|([^,\s\]]+)", inner)]
                break
            if re.match(r"\s*args:\s*(#.*)?$", l):
                k = j + 1
                while k < len(lines) and k < j + 12:
                    am = re.match(r"\s*-\s+(.+?)\s*$", lines[k])
                    if not am:
                        break
                    args.append(am.group(1).strip("\"'"))
                    k += 1
                break
            j += 1
        entry = {
            "name": name, "kind": "mcp", "client": client,
            "source": str(path),
            "transport": transport,
        }
        if url:
            entry["url"] = url
        if command:
            entry["command"] = command
        if args:
            entry["args"] = args
        entries.append(entry)
    return entries


def parse_codex_toml(path, client):
    """解析 ~/.codex/config.toml 的 [mcp_servers.*]（优先 tomllib，缺失则正则兜底）。"""
    entries = []
    try:
        import tomllib
    except ImportError:
        tomllib = None
    if tomllib is not None:
        try:
            with open(path, "rb") as f:
                data = tomllib.load(f)
        except (OSError, ValueError):
            return entries
        servers = data.get("mcp_servers") or {}
        for name, cfg in servers.items():
            if not isinstance(cfg, dict):
                continue
            entry = {"name": name, "kind": "mcp", "client": client,
                     "source": str(path)}
            if cfg.get("url"):
                entry["url"] = cfg["url"]
            if cfg.get("command"):
                entry["command"] = cfg["command"]
            if cfg.get("args"):
                entry["args"] = [str(a) for a in cfg["args"]]
            entries.append(entry)
        return entries
    # 正则兜底：只认 [mcp_servers.NAME] 小节内的 command/args/url
    text = read_text(path)
    if not text:
        return entries
    current = None
    for line in text.splitlines():
        hm = re.match(r"\s*\[mcp_servers\.([^\]]+)\]\s*$", line)
        if hm:
            current = {"name": hm.group(1).strip("\"'"), "kind": "mcp",
                       "client": client, "source": str(path)}
            entries.append(current)
            continue
        if re.match(r"\s*\[", line):
            current = None
            continue
        if current is None:
            continue
        cm = re.match(r"\s*command\s*=\s*[\"'](.+?)[\"']\s*$", line)
        if cm:
            current["command"] = cm.group(1)
        um = re.match(r"\s*url\s*=\s*[\"'](.+?)[\"']\s*$", line)
        if um:
            current["url"] = um.group(1)
        am = re.match(r"\s*args\s*=\s*\[(.+?)\]\s*$", line)
        if am:
            current["args"] = re.findall(r"[\"']([^\"']+)[\"']", am.group(1))
    return entries


def collect_mcp_json(path, client, key="mcpServers", source=None):
    """通用 JSON MCP 读取：{"mcpServers": {"名字": {"command"/"args"/"url"/"description"}}}。"""
    entries = []
    data = read_json(path)
    if not isinstance(data, dict):
        return entries
    servers = data.get(key) or {}
    if not isinstance(servers, dict):
        return entries
    for name, cfg in servers.items():
        if not isinstance(cfg, dict):
            continue
        e = {"name": name, "kind": "mcp", "client": client,
             "source": source or str(path)}
        if cfg.get("url"):
            e["url"] = cfg["url"]
        if cfg.get("command"):
            cmd = cfg["command"]
            if isinstance(cmd, list):
                cmd = " ".join(str(x) for x in cmd)
            e["command"] = str(cmd)
        if cfg.get("args"):
            e["args"] = [str(a) for a in cfg["args"]]
        if cfg.get("description"):
            e["description"] = cfg["description"]
        entries.append(e)
    return entries


def scan_plugin_dirs(root, client, source):
    """扫描 <root> 下的子目录名作为插件/扩展。"""
    entries = []
    if not root.is_dir():
        return entries
    for sub in sorted(root.iterdir()):
        try:
            if sub.is_dir():
                entries.append({
                    "name": sub.name, "kind": "plugin", "client": client,
                    "source": source,
                })
        except OSError:
            continue
    return entries


def scan_opencode_plugins(root, client, source):
    """OpenCode 插件目录：子目录或 .ts/.js/.mjs/.cjs 文件都算一个插件。"""
    entries = []
    if not root.is_dir():
        return entries
    for sub in sorted(root.iterdir()):
        try:
            if sub.is_dir():
                entries.append({
                    "name": sub.name, "kind": "plugin", "client": client,
                    "source": source,
                })
            elif sub.is_file() and sub.suffix in (".ts", ".js", ".mjs", ".cjs"):
                entries.append({
                    "name": sub.stem, "kind": "plugin", "client": client,
                    "source": source,
                })
        except OSError:
            continue
    return entries


def scan_claude_plugins(root, client, source):
    """Claude Code 插件：含 .claude-plugin/plugin.json 的目录（支持一层 marketplace 嵌套）。

    注意：~/.claude/plugins/marketplaces/<市场>/ 是 marketplace 的 git 检出，
    里面 plugins/、external_plugins/ 下的几十个 plugin.json 是市场目录，
    不是已安装的插件——只把市场本身记为一项（marketplace:<市场名>），
    不把目录里的插件都算成已安装。
    """
    entries = []
    if not root.is_dir():
        return entries

    def _one(plugin_dir):
        manifest = read_json(plugin_dir / ".claude-plugin" / "plugin.json")
        name = None
        if isinstance(manifest, dict):
            name = manifest.get("name")
        entries.append({
            "name": name or plugin_dir.name, "kind": "plugin",
            "client": client, "source": source,
        })

    for sub in sorted(root.iterdir()):
        try:
            if not sub.is_dir():
                continue
        except OSError:
            continue
        if (sub / ".claude-plugin" / "plugin.json").is_file():
            _one(sub)
            continue
        if sub.name == "marketplaces":
            for market in sorted(sub.iterdir()):
                try:
                    if market.is_dir() and (
                            market / ".claude-plugin" / "marketplace.json").is_file():
                        entries.append({
                            "name": f"marketplace:{market.name}",
                            "kind": "plugin", "client": client,
                            "source": source,
                            "description": "插件市场（marketplace 检出，内含插件目录，不代表已安装）",
                        })
                except OSError:
                    continue
            continue
        for nested in sorted(sub.iterdir()):
            try:
                if nested.is_dir() and (nested / ".claude-plugin" / "plugin.json").is_file():
                    _one(nested)
            except OSError:
                continue
    return entries


# ---------------- 各客户端采集 ----------------

def collect_dsh(home):
    base = home / ".dsh"
    entries = []
    src = lambda p: str(p).replace(str(home) + "/", "~/")
    # 1) mcp.json
    data = read_json(base / "mcp.json")
    if isinstance(data, dict):
        for name, cfg in (data.get("mcpServers") or {}).items():
            if not isinstance(cfg, dict):
                continue
            e = {"name": name, "kind": "mcp", "client": "dsh",
                 "source": src(base / "mcp.json")}
            if cfg.get("url"):
                e["url"] = cfg["url"]
            if cfg.get("command"):
                e["command"] = cfg["command"]
            if cfg.get("args"):
                e["args"] = [str(a) for a in cfg["args"]]
            entries.append(e)
    # 2) mcp-servers.json（桥接列表）
    data = read_json(base / "mcp-servers.json")
    if isinstance(data, list):
        for item in data:
            if isinstance(item, dict) and item.get("id"):
                e = {"name": item["id"], "kind": "mcp", "client": "dsh",
                     "source": src(base / "mcp-servers.json")}
                if item.get("url"):
                    e["url"] = item["url"]
                entries.append(e)
    # 3) 各 profile 的 cordis.patch.yml + package.json（另兼容顶层一份）
    patch_files = []
    top_patch = base / "cordis.patch.yml"
    if top_patch.is_file():
        patch_files.append((top_patch, "顶层"))
    profiles = base / "profiles"
    if profiles.is_dir():
        for prof in sorted(profiles.iterdir()):
            if not prof.is_dir():
                continue
            patch_files.append((prof / "cordis.patch.yml", f"profile {prof.name}"))
            pkg = read_json(prof / "package.json")
            if isinstance(pkg, dict):
                for dep in (pkg.get("dependencies") or {}):
                    entries.append({
                        "name": dep, "kind": "plugin", "client": "dsh",
                        "source": src(prof / "package.json") + " dependencies",
                    })
                dsh_field = pkg.get("dsh") or {}
                profile = dsh_field.get("profile") or {}
                for b in (profile.get("bundles") or []):
                    entries.append({
                        "name": b, "kind": "plugin", "client": "dsh",
                        "source": src(prof / "package.json") + " bundles",
                    })
    for patch, label in patch_files:
        for e in parse_cordis_patch(patch, "dsh"):
            e["source"] = src(patch) + f"（{label}）"
            entries.append(e)
    # 4) 本地插件目录
    local_plugins = base / "local-plugins"
    if local_plugins.is_dir():
        for sub in sorted(local_plugins.iterdir()):
            if sub.is_dir():
                entries.append({
                    "name": sub.name, "kind": "plugin", "client": "dsh",
                    "source": src(local_plugins),
                })
    # 5) skills
    entries.extend(scan_skills_dir(base / "skills", "dsh", "~/.dsh/skills"))
    return entries


def collect_codex(home):
    base = home / ".codex"
    entries = []
    src = lambda p: str(p).replace(str(home) + "/", "~/")
    for e in parse_codex_toml(base / "config.toml", "codex"):
        e["source"] = "~/.codex/config.toml"
        entries.append(e)
    entries.extend(scan_skills_dir(base / "skills", "codex", "~/.codex/skills"))
    plugins = base / "plugins"
    if plugins.is_dir():
        for sub in sorted(plugins.iterdir()):
            if sub.is_dir():
                entries.append({
                    "name": sub.name, "kind": "plugin", "client": "codex",
                    "source": src(plugins),
                })
    return entries


def collect_pi(home):
    base = home / ".pi" / "agent"
    entries = []
    src = lambda p: str(p).replace(str(home) + "/", "~/")
    data = read_json(base / "mcp.json")
    if isinstance(data, dict):
        for name, cfg in (data.get("mcpServers") or {}).items():
            if not isinstance(cfg, dict):
                continue
            e = {"name": name, "kind": "mcp", "client": "pi",
                 "source": src(base / "mcp.json")}
            if cfg.get("url"):
                e["url"] = cfg["url"]
            if cfg.get("command"):
                e["command"] = cfg["command"]
            if cfg.get("args"):
                e["args"] = [str(a) for a in cfg["args"]]
            if cfg.get("description"):
                e["description"] = cfg["description"]
            entries.append(e)
    settings = read_json(base / "settings.json")
    if isinstance(settings, dict):
        for ext in (settings.get("extensions") or []):
            entries.append({
                "name": str(ext), "kind": "plugin", "client": "pi",
                "source": src(base / "settings.json") + " extensions",
            })
        for pkg in (settings.get("packages") or []):
            entries.append({
                "name": str(pkg), "kind": "plugin", "client": "pi",
                "source": src(base / "settings.json") + " packages",
            })
    git_root = base / "git" / "github.com"
    if git_root.is_dir():
        for org in sorted(git_root.iterdir()):
            if not org.is_dir():
                continue
            for repo in sorted(org.iterdir()):
                if repo.is_dir():
                    entries.append({
                        "name": f"github.com/{org.name}/{repo.name}",
                        "kind": "plugin", "client": "pi",
                        "source": src(git_root),
                    })
    agents_dir = base / "agents"
    if agents_dir.is_dir():
        for sub in sorted(agents_dir.iterdir()):
            if sub.is_dir():
                entries.append({
                    "name": sub.name, "kind": "plugin", "client": "pi",
                    "source": src(agents_dir) + "（全局 agent 定义）",
                })
    entries.extend(scan_skills_dir(base / "skills", "pi", "~/.pi/agent/skills"))
    entries.extend(scan_skills_dir(home / ".pi" / "skills", "pi", "~/.pi/skills"))
    return entries


def collect_opencode(home):
    base = home / ".config" / "opencode"
    entries = []
    src = lambda p: str(p).replace(str(home) + "/", "~/")
    # opencode.json：mcp 键（local: command 数组；remote: url）+ plugins 数组
    cfg = read_json(base / "opencode.json")
    if isinstance(cfg, dict):
        servers = cfg.get("mcp") or {}
        if isinstance(servers, dict):
            for name, scfg in servers.items():
                if not isinstance(scfg, dict):
                    continue
                e = {"name": name, "kind": "mcp", "client": "opencode",
                     "source": src(base / "opencode.json")}
                if scfg.get("url"):
                    e["url"] = scfg["url"]
                if scfg.get("command"):
                    cmd = scfg["command"]
                    if isinstance(cmd, list):
                        cmd = " ".join(str(x) for x in cmd)
                    e["command"] = str(cmd)
                if scfg.get("args"):
                    e["args"] = [str(a) for a in scfg["args"]]
                if scfg.get("description"):
                    e["description"] = scfg["description"]
                entries.append(e)
        for pkg in (cfg.get("plugins") or []):
            entries.append({
                "name": str(pkg), "kind": "plugin", "client": "opencode",
                "source": src(base / "opencode.json") + " plugins",
            })
    entries.extend(scan_skills_dir(base / "skills", "opencode",
                                   "~/.config/opencode/skills"))
    entries.extend(scan_opencode_plugins(base / "plugins", "opencode",
                                         src(base / "plugins")))
    return entries


def collect_claude(home):
    entries = []
    src = lambda p: str(p).replace(str(home) + "/", "~/")
    entries.extend(collect_mcp_json(home / ".claude.json", "claude",
                                    source=src(home / ".claude.json")))
    entries.extend(scan_skills_dir(home / ".claude" / "skills", "claude",
                                   "~/.claude/skills"))
    entries.extend(scan_claude_plugins(home / ".claude" / "plugins", "claude",
                                       src(home / ".claude" / "plugins")))
    return entries


def collect_cursor(home):
    base = home / ".cursor"
    entries = []
    src = lambda p: str(p).replace(str(home) + "/", "~/")
    entries.extend(collect_mcp_json(base / "mcp.json", "cursor",
                                    source=src(base / "mcp.json")))
    entries.extend(scan_skills_dir(base / "skills", "cursor",
                                   "~/.cursor/skills"))
    entries.extend(scan_plugin_dirs(base / "extensions", "cursor",
                                    src(base / "extensions")))
    entries.extend(scan_plugin_dirs(base / "plugins" / "local", "cursor",
                                    src(base / "plugins" / "local")))
    return entries


def collect_gemini(home):
    base = home / ".gemini"
    entries = []
    src = lambda p: str(p).replace(str(home) + "/", "~/")
    entries.extend(collect_mcp_json(base / "settings.json", "gemini",
                                    source=src(base / "settings.json")))
    entries.extend(scan_skills_dir(base / "skills", "gemini",
                                   "~/.gemini/skills"))
    ext_root = base / "extensions"
    if ext_root.is_dir():
        for sub in sorted(ext_root.iterdir()):
            try:
                if sub.is_dir() and (sub / "gemini-extension.json").is_file():
                    entries.append({
                        "name": sub.name, "kind": "plugin", "client": "gemini",
                        "source": src(ext_root),
                    })
            except OSError:
                continue
    return entries


def collect_copilot(home):
    base = home / ".copilot"
    entries = []
    src = lambda p: str(p).replace(str(home) + "/", "~/")
    entries.extend(collect_mcp_json(base / "mcp-config.json", "copilot",
                                    source=src(base / "mcp-config.json")))
    entries.extend(scan_skills_dir(base / "skills", "copilot",
                                   "~/.copilot/skills"))
    entries.extend(scan_plugin_dirs(base / "extensions", "copilot",
                                    src(base / "extensions")))
    installed = base / "installed-plugins"
    if installed.is_dir():
        for market in sorted(installed.iterdir()):
            try:
                if not market.is_dir():
                    continue
            except OSError:
                continue
            for plug in sorted(market.iterdir()):
                try:
                    if plug.is_dir():
                        entries.append({
                            "name": f"{market.name}/{plug.name}",
                            "kind": "plugin", "client": "copilot",
                            "source": src(installed),
                        })
                except OSError:
                    continue
    return entries


def collect_cline(home):
    base = home / ".cline"
    entries = []
    src = lambda p: str(p).replace(str(home) + "/", "~/")
    entries.extend(collect_mcp_json(
        base / "data" / "settings" / "cline_mcp_settings.json", "cline",
        source=src(base / "data" / "settings" / "cline_mcp_settings.json")))
    entries.extend(scan_skills_dir(base / "skills", "cline",
                                   "~/.cline/skills"))
    entries.extend(scan_plugin_dirs(base / "plugins", "cline",
                                    src(base / "plugins")))
    return entries


def collect_windsurf(home):
    entries = []
    src = lambda p: str(p).replace(str(home) + "/", "~/")
    for path in (home / ".config" / "devin" / "mcp_config.json",
                 home / ".codeium" / "windsurf" / "mcp_config.json"):
        if not path.is_file():
            continue
        data = read_json(path)
        if not isinstance(data, dict):
            continue
        if isinstance(data.get("mcpServers"), dict):
            entries.extend(collect_mcp_json(path, "windsurf",
                                            source=src(path)))
        else:
            # 兜底：顶层每个含 command/url 的字典都算一个 MCP
            for name, cfg in data.items():
                if isinstance(cfg, dict) and (cfg.get("command") or cfg.get("url")):
                    e = {"name": name, "kind": "mcp", "client": "windsurf",
                         "source": src(path)}
                    if cfg.get("url"):
                        e["url"] = cfg["url"]
                    if cfg.get("command"):
                        cmd = cfg["command"]
                        if isinstance(cmd, list):
                            cmd = " ".join(str(x) for x in cmd)
                        e["command"] = str(cmd)
                    if cfg.get("args"):
                        e["args"] = [str(a) for a in cfg["args"]]
                    entries.append(e)
    return entries


def collect_zed(home):
    path = home / ".config" / "zed" / "settings.json"
    entries = []
    src = lambda p: str(p).replace(str(home) + "/", "~/")
    data = read_json(path)
    if not isinstance(data, dict):
        return entries
    servers = data.get("context_servers") or {}
    if not isinstance(servers, dict):
        return entries
    for name, cfg in servers.items():
        if not isinstance(cfg, dict):
            continue
        e = {"name": name, "kind": "mcp", "client": "zed",
             "source": src(path)}
        cmd = cfg.get("command")
        if isinstance(cmd, dict):
            if cmd.get("path"):
                e["command"] = str(cmd["path"])
            if cmd.get("args"):
                e["args"] = [str(a) for a in cmd["args"]]
        elif isinstance(cmd, str):
            e["command"] = cmd
        if cfg.get("url"):
            e["url"] = cfg["url"]
        entries.append(e)
    return entries


def collect_shared(home):
    return scan_skills_dir(home / ".agents" / "skills", "shared", "~/.agents/skills")


COLLECTORS = {
    "dsh": collect_dsh,
    "codex": collect_codex,
    "pi": collect_pi,
    "opencode": collect_opencode,
    "claude": collect_claude,
    "cursor": collect_cursor,
    "gemini": collect_gemini,
    "copilot": collect_copilot,
    "cline": collect_cline,
    "windsurf": collect_windsurf,
    "zed": collect_zed,
    "shared": collect_shared,
}


# ---------------- 检测 ----------------

DETECT_PATHS = {
    "dsh": [".dsh"],
    "codex": [".codex"],
    "pi": [".pi/agent"],
    "opencode": [".config/opencode"],
    "claude": [".claude.json", ".claude"],
    "cursor": [".cursor"],
    "gemini": [".gemini"],
    "copilot": [".copilot"],
    "cline": [".cline"],
    "windsurf": [".config/devin/mcp_config.json",
                 ".codeium/windsurf/mcp_config.json"],
    "zed": [".config/zed/settings.json"],
    "shared": [".agents/skills"],
}

BINARIES = {
    "dsh": "dsh",
    "codex": "codex",
    "pi": "pi",
    "opencode": "opencode",
    "claude": "claude",
    "cursor": "cursor",
    "gemini": "gemini",
    "copilot": "copilot",
    "cline": "cline",
    "zed": "zed",
}


def detect_clients(home):
    """检测优先：配置文件/目录存在即算检测到；二进制在不在只作参考信息。"""
    import shutil
    detected = []
    info = {}
    for client in CLIENTS:
        found = [p for p in DETECT_PATHS.get(client, [])
                 if (home / p).exists()]
        binary = BINARIES.get(client)
        has_binary = bool(binary and shutil.which(binary))
        if found:
            detected.append(client)
        info[client] = {"config_paths": found, "binary_found": has_binary}
    return detected, info


# ---------------- 去重 ----------------

def entry_signature(entry):
    """同一项的去重指纹：种类 + 归一化名 + 实现（MCP 看 URL/命令，skill/plugin 看名字）。"""
    kind = entry["kind"]
    if kind == "mcp":
        return (kind, norm_name(entry["name"]), mcp_signature(entry))
    if kind == "plugin":
        return (kind, norm_plugin(entry["name"]), ())
    return (kind, norm_name(entry["name"]), ())


def dedupe_within_client(entries):
    """同一客户端内去重（同一项来自多个配置文件时合并来源）。"""
    merged = {}
    order = []
    for e in entries:
        key = entry_signature(e)
        if key not in merged:
            merged[key] = dict(e)
            merged[key]["sources"] = [e["source"]]
            order.append(key)
        else:
            if e["source"] not in merged[key]["sources"]:
                merged[key]["sources"].append(e["source"])
            if not merged[key].get("description") and e.get("description"):
                merged[key]["description"] = e["description"]
    return [merged[k] for k in order]


def build_total(per_client):
    """跨客户端去重总表：同名同实现只算一项，标出所在客户端；同名不同实现拆行标注。"""
    groups = {}
    order = []
    for client in CLIENTS:
        for e in per_client.get(client, []):
            gkey = (e["kind"], norm_name(e["name"]) if e["kind"] != "plugin"
                    else norm_plugin(e["name"]))
            if gkey not in groups:
                groups[gkey] = {}
                order.append(gkey)
            sig = entry_signature(e)
            groups[gkey].setdefault(sig, {"entries": [], "clients": set()})
            groups[gkey][sig]["entries"].append(e)
            groups[gkey][sig]["clients"].add(client)
    total = []
    for gkey in order:
        subgroups = groups[gkey]
        conflict = len(subgroups) > 1
        for sig, data in subgroups.items():
            first = data["entries"][0]
            sources = {}
            for e in data["entries"]:
                sources.setdefault(e["client"], [])
                for s in e["sources"]:
                    if s not in sources[e["client"]]:
                        sources[e["client"]].append(s)
            total.append({
                "name": first["name"],
                "kind": first["kind"],
                "clients": sorted(data["clients"], key=CLIENTS.index),
                "detail": entry_detail(first),
                "description": first.get("description", ""),
                "sources": sources,
                "same_name_conflict": conflict,
            })
    return total


# ---------------- 输出 ----------------

def print_human(home, per_client, total, only_client=None, detected=None,
                forced_all=False):
    print(f"Termux 多客户端盘点（只读，v{VERSION}）")
    print(f"扫描目录：{home}")
    detected = detected if detected is not None else list(CLIENTS)
    missing = [c for c in CLIENTS if c not in detected]
    if forced_all:
        print(f"已检测到客户端（{len(detected)} 个）："
              f"{'、'.join(CLIENT_LABEL[c] for c in detected) or '无'}")
        print("强制扫描全部客户端（--all），未检测到的也扫了")
    elif only_client is not None:
        status = "已检测到" if only_client in detected else "未检测到，仍按要求扫描"
        print(f"只看单个客户端：{CLIENT_LABEL[only_client]}（{status}）")
    else:
        print(f"已检测到客户端（{len(detected)} 个）："
              f"{'、'.join(CLIENT_LABEL[c] for c in detected) or '无'}")
        if missing:
            print(f"未检测到（未发现配置文件，已跳过）："
                  f"{'、'.join(CLIENT_LABEL[c] for c in missing)}")
    print()
    total_count = len(total)
    if only_client is None:
        print(f"== 总表（去重后）：{total_count} 项 ==")
        for kind in KINDS:
            items = [t for t in total if t["kind"] == kind]
            if not items:
                continue
            print(f"  {KIND_LABEL[kind]}（{len(items)} 项）：")
            for t in sorted(items, key=lambda x: norm_name(x["name"])):
                clients = "、".join(CLIENT_LABEL[c] for c in t["clients"])
                flag = "  ※同名不同实现" if t["same_name_conflict"] else ""
                print(f"    - {t['name']} [{clients}]{flag}")
                print(f"      {t['detail']}")
                if t["kind"] == "mcp" and t["description"]:
                    print(f"      说明：{t['description']}")
                for c in t["clients"]:
                    print(f"      来源（{CLIENT_LABEL[c]}）：{'; '.join(t['sources'][c])}")
        print()
    for client in CLIENTS:
        if only_client is not None and client != only_client:
            continue
        items = per_client.get(client, [])
        print(f"== {CLIENT_LABEL[client]}（{len(items)} 项）==")
        if not items:
            print("    （空：未发现 MCP、skill 或插件）")
        for kind in KINDS:
            kind_items = [e for e in items if e["kind"] == kind]
            if not kind_items:
                continue
            print(f"  {KIND_LABEL[kind]}（{len(kind_items)} 项）：")
            for e in sorted(kind_items, key=lambda x: norm_name(x["name"])):
                print(f"    - {e['name']}")
                print(f"      {entry_detail(e)}")
                if e["kind"] == "mcp" and e.get("description"):
                    print(f"      说明：{e['description']}")
                print(f"      来源：{'; '.join(e['sources'])}")
        print()


def build_json(home, per_client, total, detected=None, forced_all=False,
               detect_info=None):
    def pub_entry(e):
        d = {"name": e["name"], "kind": e["kind"], "client": e["client"],
             "detail": entry_detail(e), "sources": e["sources"]}
        if e.get("description"):
            d["description"] = e["description"]
        return d
    import datetime
    return {
        "tool": "termux-client-inventory",
        "version": VERSION,
        "generated_at": datetime.datetime.now().astimezone().isoformat(),
        "home": str(home),
        "detected": detected if detected is not None else list(CLIENTS),
        "forced_all": forced_all,
        "detection": detect_info or {},
        "clients": {
            c: [pub_entry(e) for e in per_client.get(c, [])] for c in CLIENTS
        },
        "total": [
            {
                "name": t["name"], "kind": t["kind"], "clients": t["clients"],
                "detail": t["detail"],
                "description": t["description"],
                "sources": t["sources"],
                "same_name_conflict": t["same_name_conflict"],
            }
            for t in total
        ],
        "stats": {
            "total_unique": len(total),
            "per_client": {c: len(per_client.get(c, [])) for c in CLIENTS},
            "per_kind_total": {
                k: len([t for t in total if t["kind"] == k]) for k in KINDS
            },
        },
    }


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Termux 多客户端只读盘点：各编程客户端的 MCP、skill、插件去重总表 + 分表（检测优先，只盘点已检测到的客户端）。")
    ap.add_argument("--home", default=str(Path.home()),
                    help="要扫描的 home 目录（默认当前用户 home，便于测试时指向 mock 目录）")
    ap.add_argument("--json", action="store_true", help="输出机器可读 JSON")
    ap.add_argument("--all", action="store_true",
                    help="强制扫描全部客户端（不只检测到的）")
    ap.add_argument("--client", choices=list(CLIENTS),
                    help="只看单个客户端（dsh/codex/pi/opencode/claude/cursor/gemini/copilot/cline/windsurf/zed/shared）")
    args = ap.parse_args(argv)
    home = Path(args.home).expanduser()
    detected, detect_info = detect_clients(home)
    if args.client:
        selected = [args.client]
        forced_all = False
    elif args.all:
        selected = list(CLIENTS)
        forced_all = True
    else:
        selected = detected
        forced_all = False
    per_client = {}
    for client in CLIENTS:
        if client not in selected:
            per_client[client] = []
            continue
        try:
            raw = COLLECTORS[client](home)
        except Exception as exc:  # 单个客户端出错不影响其他
            print(f"警告：{client} 采集失败：{exc}", file=sys.stderr)
            raw = []
        per_client[client] = dedupe_within_client(raw)
    total = build_total(per_client)
    if args.json:
        print(json.dumps(build_json(home, per_client, total, detected,
                                    forced_all, detect_info),
                         ensure_ascii=False, indent=2))
    else:
        print_human(home, per_client, total, only_client=args.client,
                    detected=detected, forced_all=forced_all)
    return 0


if __name__ == "__main__":
    sys.exit(main())
