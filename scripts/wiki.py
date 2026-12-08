#!/usr/bin/env python3
"""LLM Wiki CLI — 标准库实现；Ollama 可用时启用 LLM 编译与综合回答。

命令:
  ingest <file>       摄入资料 → 编译来源页/概念页/实体页 → 重建索引
  reindex             重建 index.md 与 overview.md
  query <keywords>    关键词检索；LLM 可用时附综合回答
  reuse <page> <note> 复用回链：used+1、追加回链、更新 updated
  lint                健康检查：缺字段/断链/孤立页/重复标题/陈旧页
  site                生成 site/data.js 供本地 HTML 页面读取
  status              统计当前 Wiki 规模
  models              列出本机 Ollama 模型与当前配置

LLM 默认连接 http://127.0.0.1:11434，模型 qwen3:4b；可用 config.json 或环境变量覆盖。
Ollama 不可用时自动降级为规则编译，不中断工作流。

所有命令均不修改 raw/sources 下的原文，不移动、不重命名任何已有文件。
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import sys
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "raw" / "sources"
WIKI = ROOT / "wiki"
INBOX = ROOT / "inbox"
SITE = ROOT / "site"
LOG = ROOT / "log.md"
INDEX = ROOT / "index.md"
OVERVIEW = ROOT / "overview.md"

TYPE_DIR = {
    "concept": WIKI / "concepts",
    "entity": WIKI / "entities",
    "source": WIKI / "sources",
    "query": WIKI / "queries",
}

FM_ORDER = ["id", "title", "type", "created", "updated", "source", "tags", "status", "used"]
SECTIONS = {"一句话", "要点", "关联", "回链"}
STOP = {"一句话", "要点", "关联", "回链", "概念", "实体", "来源", "查询", "总结", "概述", "背景", "问题", "方法", "结论"}

CONFIG_PATH = ROOT / "config.json"
DEFAULT_CONFIG = {
    "ollama_host": "http://127.0.0.1:11434",
    "model": "qwen3:4b",
    "timeout": 90,
    "enabled": True,
    "ingest": True,
    "query": True,
}


def load_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    if CONFIG_PATH.is_file():
        try:
            user_cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(user_cfg, dict):
                cfg.update({k: v for k, v in user_cfg.items() if k in DEFAULT_CONFIG})
        except (json.JSONDecodeError, OSError):
            pass
    env_map = {
        "LLM_WIKI_HOST": "ollama_host",
        "LLM_WIKI_MODEL": "model",
        "LLM_WIKI_TIMEOUT": "timeout",
    }
    for k, field in env_map.items():
        if os.environ.get(k):
            cfg[field] = os.environ[k]
    cfg["timeout"] = int(cfg["timeout"])
    return cfg


def ollama_models(cfg: dict | None = None, timeout: int = 3) -> list[str] | None:
    cfg = cfg or load_config()
    url = cfg["ollama_host"].rstrip("/") + "/api/tags"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
        return [m.get("name", "") for m in data.get("models", []) if m.get("name")]
    except Exception:
        return None


def llm_generate(prompt: str, cfg: dict | None = None, timeout: int | None = None) -> str | None:
    cfg = cfg or load_config()
    if not cfg.get("enabled"):
        return None
    payload = json.dumps({
        "model": cfg["model"],
        "prompt": prompt,
        "stream": False,
        "format": "json",
        "think": False,
        "options": {"temperature": 0.2, "num_predict": 2000},
    }).encode("utf-8")
    req = urllib.request.Request(
        cfg["ollama_host"].rstrip("/") + "/api/generate",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout or cfg["timeout"]) as r:
            data = json.loads(r.read().decode("utf-8"))
        text = data.get("response", "").strip()
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text).strip()
        return text or None
    except Exception as e:
        print(f"[LLM] 调用失败，降级为规则模式：{e}")
        return None


def llm_json(prompt: str, cfg: dict | None = None) -> dict | None:
    text = llm_generate(prompt, cfg)
    if not text:
        return None
    try:
        obj = json.loads(text)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            return None
        try:
            obj = json.loads(m.group(0))
            return obj if isinstance(obj, dict) else None
        except json.JSONDecodeError:
            return None


def llm_enabled_for(stage: str) -> tuple[bool, dict]:
    cfg = load_config()
    if not (cfg.get("enabled") and cfg.get(stage)):
        return False, cfg
    models = ollama_models(cfg)
    if models is None:
        print(f"[LLM] Ollama 未连接（{cfg['ollama_host']}），{stage} 使用规则模式")
        return False, cfg
    if cfg["model"] not in models:
        available = ", ".join(models) or "无"
        print(f"[LLM] 模型 {cfg['model']} 不在本机（可用：{available}），{stage} 使用规则模式")
        return False, cfg
    return True, cfg


def llm_compile(text: str, title: str, existing_titles: list[str]) -> dict | None:
    sample = text[:6000]
    existing = "、".join(existing_titles[:100]) or "无"
    prompt = f"""你是个人知识库的编译助手。只依据下方原文，不要编造原文没有的事实。
任务：1) 用一句话说清这篇资料回答什么问题；2) 提取 3-8 条要点；3) 提取 2-12 个值得单独建页的概念或实体。
若某个概念已出现在【现有页面标题】中，仍列出它，但 related 中写它的标题，便于更新而非重复建页。
只输出合法 JSON，不要解释，不要 markdown 代码块。格式：
{{"summary":"一句话","points":["要点1","要点2"],"pages":[{{"title":"名称","type":"concept或entity","summary":"一句话","points":["要点"],"related":["已有页面标题"]}}]}}
type 规则：方法/理论/模式用 concept；工具/项目/人物/组织用 entity。
标题 2-24 字，不使用 ## 或 [[ ]]。

【现有页面标题】{existing}

【原文标题】{title}

【原文】
{sample}
"""
    return llm_json(prompt)


def llm_answer(question: str, hits: list[dict]) -> str | None:
    if not hits:
        return None
    evidence = "\n\n".join(
        f"### {h['title']}（{h['path']}）\n{h['snippet']}" for h in hits[:5]
    )
    prompt = f"""你是知识库问答助手。只依据下方摘录回答问题，不要编造摘录中没有的信息。
回答控制在 120 字内，先给结论，再给一句依据；若证据不足，直接说「现有笔记不足以回答」。
不要 markdown 代码块，只输出 JSON：{{"answer":"你的回答"}}

【问题】{question}

【笔记摘录】
{evidence}
"""
    obj = llm_json(prompt)
    return obj.get("answer") if obj else None



def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def stamp() -> str:
    return datetime.now().strftime("%Y%m%d")


def append_log(line: str) -> None:
    with LOG.open("a", encoding="utf-8") as f:
        f.write(f"- {now()} {line}\n")


def parse_fm(text: str) -> tuple[dict, str]:
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end < 0:
        return {}, text
    block = text[3:end].strip("\n")
    body = text[end + 4:].lstrip("\n")
    meta: dict = {}
    for line in block.splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        k, v = k.strip(), v.strip()
        if not k:
            continue
        if v.startswith(("[", '"')):
            try:
                v = json.loads(v)
            except json.JSONDecodeError:
                v = v.strip('"')
        elif v.isdigit():
            v = int(v)
        meta[k] = v
    return meta, body


def dump_fm(meta: dict) -> str:
    lines = ["---"]
    for k in FM_ORDER:
        if k not in meta:
            continue
        v = meta[k]
        if isinstance(v, (list, dict)):
            rendered = json.dumps(v, ensure_ascii=False)
        elif isinstance(v, str):
            rendered = json.dumps(v, ensure_ascii=False)
        else:
            rendered = str(v)
        lines.append(f"{k}: {rendered}")
    lines.append("---")
    return "\n".join(lines)


def write_page(path: Path, meta: dict, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    meta = dict(meta)
    meta.setdefault("created", today())
    meta["updated"] = today()
    meta.setdefault("status", "active")
    meta.setdefault("used", 0)
    meta.setdefault("tags", [])
    meta.setdefault("source", "")
    path.write_text(dump_fm(meta) + "\n\n" + body.strip() + "\n", encoding="utf-8")


def all_pages() -> list[dict]:
    pages = []
    for path in sorted(WIKI.rglob("*.md")):
        text = path.read_text(encoding="utf-8", errors="replace")
        meta, body = parse_fm(text)
        pages.append({"path": path, "meta": meta, "body": body, "text": text})
    return pages


def title_map(pages: list[dict]) -> dict[str, Path]:
    m: dict[str, Path] = {}
    for p in pages:
        title = p["meta"].get("title") or p["path"].stem
        m[normalize(title)] = p["path"]
        m[normalize(p["path"].stem)] = p["path"]
    return m


def normalize(s: str) -> str:
    return re.sub(r"[\s\-_/]+", "", s).lower()


def rel(path: Path) -> str:
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def safe_name(s: str) -> str:
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", s).strip(" .")
    return s[:80] or "untitled"


def next_id() -> str:
    prefix = stamp()
    nums = []
    for p in WIKI.rglob("*.md"):
        m = re.match(rf"^{prefix}-(\d+)", p.name)
        if m:
            nums.append(int(m.group(1)))
    return f"{prefix}-{max(nums, default=0) + 1:03d}"


def strip_md(s: str) -> str:
    s = re.sub(r"\[\[([^\]|]+)(?:\|[^\]]+)?\]\]", r"\1", s)
    s = re.sub(r"[`*_>#]", "", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def one_liner(body: str) -> str:
    m = re.search(r"##\s*一句话\s*\n+(.+?)(?=\n##|\Z)", body, re.S)
    if m:
        return strip_md(m.group(1))[:160]
    first = ""
    for line in body.splitlines():
        t = line.strip()
        if t and not t.startswith("#"):
            first = t
            break
    return strip_md(first)[:160]


def extract_heading_title(text: str, fallback: str) -> str:
    for line in text.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return fallback


def bullets(body: str) -> list[str]:
    return [m.group(1).strip() for m in re.finditer(r"^\s*[-*]\s+(.+)$", body, re.M)]


def split_sections(text: str) -> dict[str, str]:
    sections: dict[str, str] = {}
    current = "_lead"
    buf: list[str] = []
    for line in text.splitlines():
        m = re.match(r"^##\s+(.+)$", line)
        if m:
            sections[current] = "\n".join(buf).strip()
            current = m.group(1).strip()
            buf = []
        else:
            buf.append(line)
    sections[current] = "\n".join(buf).strip()
    return sections


def candidates(text: str, title: str) -> list[tuple[str, str, str]]:
    """返回 [(name, kind, evidence)]。kind = concept | entity。"""
    found: dict[str, tuple[str, str]] = {}

    for m in re.finditer(r"^#{2,4}\s+(.+)$", text, re.M):
        name = m.group(1).strip()
        if name in SECTIONS or len(name) < 2 or len(name) > 24:
            continue
        found.setdefault(name, ("concept", m.group(0)))

    for m in re.finditer(r"\*\*([^*\n]{2,16})\*\*", text):
        name = m.group(1).strip()
        if name in STOP or name in SECTIONS or name == title or len(name) < 2:
            continue
        if re.search(r"[，。；：、（）]", name):
            continue
        kind = "concept" if re.search(r"[\u4e00-\u9fff]", name) else "entity"
        if not found.get(name) or found[name][0] == "entity":
            found[name] = (kind, m.group(0))

    for line in text.splitlines():
        m = re.match(r"^\s*[-*]\s*(概念|实体)[:：]\s*(.+)$", line)
        if m:
            kind = "concept" if m.group(1) == "概念" else "entity"
            name = m.group(2).strip().rstrip("。")
            if 1 < len(name) <= 24:
                found.setdefault(name, (kind, line.strip()))
        m2 = re.match(r"^\s*[-*]\s+([\u4e00-\u9fff]{2,8})[：:]", line)
        if m2 and m2.group(1) not in SECTIONS and m2.group(1) not in STOP:
            found.setdefault(m2.group(1), ("concept", line.strip()))

    ranked = sorted(found.items(), key=lambda kv: (-text.count(kv[0]), kv[0]))
    return [(name, kind, ev) for name, (kind, ev) in ranked[:12]]


def evidence_for(text: str, term: str) -> str:
    for line in text.splitlines():
        if term in line and not line.strip().startswith("#"):
            return strip_md(line)[:200]
    return ""


def cmd_ingest(args) -> int:
    src = Path(args.file).expanduser().resolve()
    if not src.is_file():
        print(f"错误：找不到文件 {src}")
        return 1

    text = src.read_text(encoding="utf-8", errors="replace")
    title = extract_heading_title(text, src.stem)
    RAW.mkdir(parents=True, exist_ok=True)
    dest = RAW / f"{safe_name(title)}.md"
    if src != dest:
        shutil.copy2(src, dest)
        if src.parent == INBOX:
            append_log(f"ingest 原文 {rel(src)} → 复制到 {rel(dest)}（原件保留）")

    pages = all_pages()
    tmap = title_map(pages)
    created, updated = [], []

    source_path = WIKI / "sources" / f"{safe_name(title)}.md"
    source_id = next_id()
    source_meta = {
        "id": source_id,
        "title": title,
        "type": "source",
        "created": today(),
        "source": f"[[{title}]]",
        "tags": args.tags or [],
        "status": "active",
        "used": 0,
    }

    secs = split_sections(text)
    fallback_lead = strip_md(secs.get("_lead", ""))[:200] or f"原始资料：{title}"
    fallback_points = bullets(secs.get("要点", "")) or bullets(text) or [
        strip_md(line)[:200] for line in secs.get("_lead", "").splitlines() if line.strip()
    ][:5]

    use_llm, cfg = (False, {}) if getattr(args, "no_llm", False) else llm_enabled_for("ingest")
    compiled = llm_compile(text, title, list(tmap.keys())) if use_llm else None
    engine = f"llm:{cfg.get('model')}" if compiled else "rules"

    if compiled:
        lead = strip_md(str(compiled.get("summary", "")))[:200] or fallback_lead
        key_points = [strip_md(str(x))[:200] for x in compiled.get("points", []) if str(x).strip()][:10] or fallback_points
        raw_pages = compiled.get("pages", [])
        cands = []
        seen = set()
        for item in raw_pages if isinstance(raw_pages, list) else []:
            if not isinstance(item, dict):
                continue
            name = strip_md(str(item.get("title", ""))).strip()
            if not (2 <= len(name) <= 24) or normalize(name) in seen or normalize(name) == normalize(title):
                continue
            seen.add(normalize(name))
            kind = "entity" if item.get("type") == "entity" else "concept"
            points = [strip_md(str(x))[:200] for x in item.get("points", []) if str(x).strip()][:6]
            related = [strip_md(str(x))[:40] for x in item.get("related", []) if str(x).strip()][:6]
            cands.append({
                "name": name,
                "kind": kind,
                "evidence": strip_md(str(item.get("summary", "")))[:200] or evidence_for(text, name),
                "summary": strip_md(str(item.get("summary", "")))[:200],
                "points": points or [evidence_for(text, name) or f"来自《{title}》"],
                "related": related,
            })
        if not cands:
            cands = [
                {"name": n, "kind": k, "evidence": ev, "summary": "", "points": [], "related": []}
                for n, k, ev in candidates(text, title)
            ]
    else:
        lead, key_points = fallback_lead, fallback_points
        cands = [
            {"name": n, "kind": k, "evidence": ev, "summary": "", "points": [], "related": []}
            for n, k, ev in candidates(text, title)
        ]

    links = [f"[[{c['name']}]] — {c['kind']}" for c in cands]
    source_body = (
        f"## 一句话\n{lead or title}\n\n"
        f"## 要点\n" + "\n".join(f"- {p}" for p in key_points[:10]) + "\n\n"
        f"## 关联\n" + "\n".join(f"- {l}" for l in links) + "\n\n"
        f"## 回链\n- {today()} 摄入 {rel(dest)}（编译方式：{engine}）\n"
    )
    write_page(source_path, source_meta, source_body)
    created.append(rel(source_path))

    for c in cands:
        name, kind = c["name"], c["kind"]
        existing = tmap.get(normalize(name))
        evidence = c["evidence"] or evidence_for(text, name)
        related_lines = []
        for r in c["related"]:
            target = tmap.get(normalize(r))
            if target and normalize(target.stem) != normalize(name):
                related_lines.append(f"- [[{r}]] — LLM 识别的关联")
        if existing:
            meta, body = parse_fm(existing.read_text(encoding="utf-8"))
            if compiled:
                if c["summary"]:
                    body = re.sub(r"(##\s*一句话\s*\n)(.*?)(\n\n##|\Z)", rf"\1{c['summary']}\3", body, count=1, flags=re.S)
                if c["points"]:
                    old_points = bullets(re.search(r"##\s*要点\s*\n(.*?)(?=\n##|\Z)", body, re.S).group(1)) if re.search(r"##\s*要点\s*\n(.*?)(?=\n##|\Z)", body, re.S) else []
                    merged = []
                    for p in c["points"] + old_points:
                        if p and p not in merged:
                            merged.append(p)
                    body = re.sub(r"(##\s*要点\s*\n)(.*?)(?=\n##|\Z)", r"\1" + "\n".join(f"- {p}" for p in merged[:10]) + "\n\n", body, count=1, flags=re.S)
            extra = []
            if f"[[{title}]]" not in body:
                extra.append(f"- [[{title}]] — 来源引用")
            for line in related_lines:
                if line not in body:
                    extra.append(line)
            if extra:
                if "## 关联" not in body:
                    body = body.rstrip() + "\n\n## 关联\n"
                body = re.sub(r"(##\s*关联\s*\n)", r"\1" + "\n".join(extra) + "\n", body, count=1)
            write_page(existing, meta, body)
            updated.append(rel(existing))
            continue
        page_path = TYPE_DIR[kind] / f"{safe_name(name)}.md"
        meta = {
            "id": next_id(),
            "title": name,
            "type": kind,
            "created": today(),
            "source": "",
            "tags": args.tags or [],
            "status": "active",
            "used": 0,
        }
        point_lines = [f"- {p}" for p in (c["points"] or [evidence or "待补充"])]
        assoc_lines = [f"- [[{title}]] — 出处"] + related_lines
        body = (
            f"## 一句话\n{c['summary'] or evidence or name}\n\n"
            f"## 要点\n" + "\n".join(point_lines) + "\n\n"
            f"## 关联\n" + "\n".join(assoc_lines) + "\n\n"
            f"## 回链\n- {today()} 由摄入 {title} 自动编译（{engine}）\n"
        )
        write_page(page_path, meta, body)
        created.append(rel(page_path))

    cmd_reindex(argparse.Namespace())
    append_log(f"ingest {src.name} → 新建 {len(created)} 页 / 更新 {len(updated)} 页 / 编译 {engine}")
    result = {
        "source": rel(dest),
        "title": title,
        "engine": engine,
        "created": created,
        "updated": updated,
        "candidates": [c["name"] for c in cands],
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def cmd_reindex(args) -> int:
    pages = all_pages()
    grouped = defaultdict(list)
    for p in pages:
        grouped[p["meta"].get("type", "concept")].append(p)

    labels = [
        ("concept", "概念页"),
        ("entity", "实体页"),
        ("source", "来源页"),
        ("query", "查询沉淀"),
    ]
    lines = [
        "# Index · Wiki 目录",
        "",
        "> 由 `python scripts/wiki.py reindex` 自动生成，不要手工编辑。",
        "",
    ]
    for key, label in labels:
        lines.append(f"## {label}")
        items = sorted(grouped.get(key, []), key=lambda p: p["meta"].get("title", ""))
        if not items:
            lines.extend(["_暂无。_", ""])
            continue
        for p in items:
            t = p["meta"].get("title", p["path"].stem)
            desc = one_liner(p["body"]) or "-"
            lines.append(f"- [[{t}]] — {desc}")
        lines.append("")
    INDEX.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")

    total = sum(len(grouped[k]) for k, _ in labels)
    ov = [
        "# Overview · 全局摘要",
        "",
        "> 由 `python scripts/wiki.py reindex` 自动生成。",
        "",
        "## 规模",
        "",
        "- " + " · ".join(f"{label} {len(grouped.get(key, []))}" for key, label in labels),
        f"- 合计 {total} 页",
        "",
        "## 综合理解",
        "",
    ]
    if total == 0:
        ov.append("_待摄入首批资料后生成。_")
    else:
        for p in pages:
            t = p["meta"].get("title", p["path"].stem)
            ov.append(f"- **{t}**：{one_liner(p['body']) or '-'}")
    OVERVIEW.write_text("\n".join(ov).rstrip() + "\n", encoding="utf-8")
    print(f"reindex 完成：{total} 页 → {rel(INDEX)}, {rel(OVERVIEW)}")
    return 0


def tokenize(s: str) -> list[str]:
    s = s.lower()
    toks = re.findall(r"[a-z0-9]+", s)
    for run in re.findall(r"[\u4e00-\u9fff]+", s):
        toks.append(run)
        if len(run) >= 2:
            toks.extend(run[i:i + 2] for i in range(len(run) - 1))
    return toks


def cmd_query(args) -> int:
    keywords = " ".join(args.keywords)
    if not keywords.strip():
        print("错误：请提供检索关键词")
        return 1
    qtoks = tokenize(keywords)
    pages = [p for p in all_pages() if p["path"].name not in {"index.md", "overview.md"}]
    docs = []
    df: Counter = Counter()
    for p in pages:
        t = p["meta"].get("title", p["path"].stem)
        tags = p["meta"].get("tags", [])
        body_plain = strip_md(p["body"])
        toks = tokenize(f"{t} {' '.join(tags) if isinstance(tags, list) else ''} {body_plain}")
        c = Counter(toks)
        docs.append({"p": p, "title": t, "c": c, "plain": body_plain, "tags": tags})
        for tok in set(c):
            df[tok] += 1

    n = max(len(docs), 1)
    results = []
    for d in docs:
        score = 0.0
        title_low = normalize(d["title"])
        if normalize(keywords) and normalize(keywords) in title_low:
            score += 100
        for tok in set(qtoks):
            if tok in title_low or tok in d["title"].lower():
                score += 12
            if isinstance(d["tags"], list) and any(tok in str(tag).lower() for tag in d["tags"]):
                score += 8
            tf = d["c"].get(tok, 0)
            if tf:
                score += (1 + math.log(tf)) * math.log(1 + n / (1 + df[tok])) * 2
        if score <= 0:
            continue
        plain = d["plain"]
        pos = min((plain.find(tok) for tok in qtoks if plain.find(tok) >= 0), default=0)
        start = max(0, pos - 60)
        snippet = plain[start:start + 220].strip()
        results.append({
            "title": d["title"],
            "type": d["p"]["meta"].get("type", "concept"),
            "path": rel(d["p"]["path"]),
            "score": round(score, 2),
            "snippet": snippet,
            "used": d["p"]["meta"].get("used", 0),
        })
    results.sort(key=lambda r: -r["score"])
    results = results[: args.top]

    use_llm, cfg = (False, {}) if getattr(args, "no_llm", False) else llm_enabled_for("query")
    answer = llm_answer(keywords, results) if use_llm else None

    if args.json:
        print(json.dumps({"query": keywords, "answer": answer, "hits": results}, ensure_ascii=False, indent=2))
    else:
        if answer:
            print(f"回答：{answer}\n")
        print(f"检索「{keywords}」→ {len(results)} 条命中\n")
        for i, r in enumerate(results, 1):
            print(f"{i}. [{r['type']}] {r['title']}  (score {r['score']}, used {r['used']})")
            print(f"   路径：{r['path']}")
            print(f"   摘录：{r['snippet']}\n")
    return 0


def cmd_reuse(args) -> int:
    target = Path(args.page).expanduser().resolve()
    if not target.is_file():
        m = title_map(all_pages()).get(normalize(args.page))
        if not m:
            print(f"错误：找不到页面 {args.page}")
            return 1
        target = m.resolve()
    meta, body = parse_fm(target.read_text(encoding="utf-8"))
    meta["used"] = int(meta.get("used", 0) or 0) + 1
    note = args.note or "复用"
    body = body.rstrip()
    if "## 回链" not in body:
        body += "\n\n## 回链\n"
    body += f"- {today()} 用于 {note}\n"
    write_page(target, meta, body)
    append_log(f"reuse {rel(target)} → used={meta['used']}，用途：{note}")
    print(f"已回链：{rel(target)} · used={meta['used']}")
    return 0


def cmd_lint(args) -> int:
    pages = all_pages()
    tmap = title_map(pages)
    issues: list[str] = []
    required = {"id", "title", "type", "created", "updated", "tags", "status"}

    for p in pages:
        r = rel(p["path"])
        missing = required - set(p["meta"])
        if missing:
            issues.append(f"[字段缺失] {r}: {', '.join(sorted(missing))}")
        if not p["meta"].get("title"):
            issues.append(f"[标题缺失] {r}")
        for sec in SECTIONS:
            if f"## {sec}" not in p["body"]:
                issues.append(f"[段落缺失] {r}: ## {sec}")
        for link in re.findall(r"\[\[([^\]|]+)(?:\|[^\]]+)?\]\]", p["body"]):
            if normalize(link) not in tmap:
                issues.append(f"[断链] {r} → [[{link}]]")

    incoming = Counter()
    for p in pages:
        for link in re.findall(r"\[\[([^\]|]+)(?:\|[^\]]+)?\]\]", p["body"]):
            target = tmap.get(normalize(link))
            if target and target != p["path"]:
                incoming[normalize(target.stem)] += 1

    for p in pages:
        if p["path"].name in {"index.md", "overview.md"}:
            continue
        if incoming[normalize(p["path"].stem)] == 0 and int(p["meta"].get("used", 0) or 0) == 0:
            issues.append(f"[孤立页] {rel(p['path'])}：无入链且 used=0")

    titles = Counter(normalize(p["meta"].get("title", "")) for p in pages)
    for t, c in titles.items():
        if t and c > 1:
            issues.append(f"[重复标题] {t} × {c}")

    cutoff = datetime.now().timestamp() - 30 * 86400
    for p in pages:
        u = str(p["meta"].get("updated", ""))
        try:
            dt = datetime.strptime(u[:10], "%Y-%m-%d").timestamp()
            if dt < cutoff and int(p["meta"].get("used", 0) or 0) == 0:
                issues.append(f"[陈旧页] {rel(p['path'])}：30 天未更新且未复用")
        except ValueError:
            pass

    payload = {"pages": len(pages), "issues": issues}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"Lint：{len(pages)} 页，{len(issues)} 个问题\n")
        if not issues:
            print("全部通过。")
        for i in issues:
            print("- " + i)
    return 0


def cmd_site(args) -> int:
    SITE.mkdir(parents=True, exist_ok=True)
    pages = all_pages()
    tmap = title_map(pages)
    records = []
    for p in pages:
        links = []
        for link in re.findall(r"\[\[([^\]|]+)(?:\|[^\]]+)?\]\]", p["body"]):
            target = tmap.get(normalize(link))
            if target and target != p["path"]:
                links.append(target.stem)
        records.append({
            "title": p["meta"].get("title", p["path"].stem),
            "id": p["meta"].get("id", ""),
            "type": p["meta"].get("type", "concept"),
            "tags": p["meta"].get("tags", []),
            "status": p["meta"].get("status", "active"),
            "used": int(p["meta"].get("used", 0) or 0),
            "updated": p["meta"].get("updated", ""),
            "source": p["meta"].get("source", ""),
            "path": rel(p["path"]),
            "key": p["path"].stem,
            "links": sorted(set(links)),
            "body": p["body"],
            "summary": one_liner(p["body"]),
        })
    keys = {r["key"] for r in records}
    for r in records:
        r["backlinks"] = [o["key"] for o in records if r["key"] in o["links"] and o["key"] in keys]

    log_lines = []
    if LOG.is_file():
        log_lines = [line.strip("- ").strip() for line in LOG.read_text(encoding="utf-8").splitlines()
                     if line.startswith("- ")][:40]

    cfg = load_config()
    models = ollama_models(cfg, timeout=2)
    data = {
        "generated_at": now(),
        "pages": records,
        "log": log_lines,
        "llm": {
            "connected": models is not None,
            "model": cfg["model"],
            "ready": bool(models and cfg["model"] in models),
            "host": cfg["ollama_host"],
        },
    }
    out = SITE / "data.js"
    out.write_text("window.WIKI_DATA = " + json.dumps(data, ensure_ascii=False) + ";\n", encoding="utf-8")
    icon_src = ROOT / "wiki-icon.png"
    if icon_src.exists():
        shutil.copy2(icon_src, SITE / "icon.png")
    print(f"site 数据已生成：{rel(out)}（{len(records)} 页）")
    return 0


def cmd_status(args) -> int:
    pages = all_pages()
    by_type = Counter(p["meta"].get("type", "?") for p in pages)
    total_used = sum(int(p["meta"].get("used", 0) or 0) for p in pages)
    data = {
        "root": str(ROOT),
        "pages": len(pages),
        "by_type": dict(by_type),
        "total_used": total_used,
        "raw_files": len(list(RAW.glob("*.md"))) if RAW.exists() else 0,
    }
    print(json.dumps(data, ensure_ascii=False, indent=2))
    return 0


def cmd_models(args) -> int:
    cfg = load_config()
    models = ollama_models(cfg, timeout=5)
    data = {
        "connected": models is not None,
        "host": cfg["ollama_host"],
        "configured_model": cfg["model"],
        "model_ready": bool(models and cfg["model"] in models),
        "models": models or [],
        "enabled": cfg["enabled"],
        "ingest": cfg["ingest"],
        "query": cfg["query"],
        "timeout": cfg["timeout"],
    }
    print(json.dumps(data, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="LLM Wiki CLI（零依赖）")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("ingest", help="摄入资料并编译 Wiki")
    p.add_argument("file")
    p.add_argument("--tags", nargs="*", default=[])
    p.add_argument("--no-llm", action="store_true", help="强制使用规则模式")
    p.set_defaults(func=cmd_ingest)

    p = sub.add_parser("reindex", help="重建索引与概览")
    p.set_defaults(func=cmd_reindex)

    p = sub.add_parser("query", help="检索 Wiki")
    p.add_argument("keywords", nargs="+")
    p.add_argument("--top", type=int, default=5)
    p.add_argument("--json", action="store_true")
    p.add_argument("--no-llm", action="store_true", help="不生成 LLM 综合回答")
    p.set_defaults(func=cmd_query)

    p = sub.add_parser("reuse", help="记录复用回链")
    p.add_argument("page")
    p.add_argument("note", nargs="?")
    p.set_defaults(func=cmd_reuse)

    p = sub.add_parser("lint", help="健康检查")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_lint)

    p = sub.add_parser("site", help="生成本地页面数据")
    p.set_defaults(func=cmd_site)

    p = sub.add_parser("status", help="统计")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("models", help="查看 Ollama 模型与当前 LLM 配置")
    p.set_defaults(func=cmd_models)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
