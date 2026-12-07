# AGENTS.md · 给 AI 维护者的执行规则

## 必读顺序

每次任务开始，先读：`purpose.md` → `schema.md` → `index.md` → 相关 Wiki 页。

## Ingest（摄入）

1. 确认 Ollama 状态：`python scripts/wiki.py models`。未连接时 CLI 自动降级规则模式，不影响摄入。
2. 读 `inbox/` 或 `raw/sources/` 的新资料。原文只读，不改、不移动、不重命名。
3. 运行 `python scripts/wiki.py ingest <文件>`，由 LLM 编译（可用 `--no-llm` 强制规则模式）。
4. 提取：关键概念、实体、论点、与现有 Wiki 的冲突或呼应。
3. 搜 `wiki/` 全文，判断每个概念是否已有页。**有则更新，无则新建**。
4. 创建 `wiki/sources/<来源标题>.md`：一句话、要点、关联、回链。
5. 更新或创建概念/实体页，补 `[[双链]]`；冲突处两方并列、注明来源和时间。
6. 调用 `python scripts/wiki.py reindex` 重建 `index.md` 和 `overview.md`。
7. 追加一行到 `log.md`：`- YYYY-MM-DD HH:mm ingest <文件名> → 新建 N 页 / 更新 M 页`。

## Query（检索）

1. 读用户问题，提取 2–5 个关键词（含同义改写）。
2. 运行 `python scripts/wiki.py query "关键词1 关键词2"`，LLM 可用时自动给综合回答；`--no-llm` 只返回命中。
3. 返回 top 命中页 + 一段可直接用的摘录；说明出处页路径。
4. 有价值的多页综合答案，写入 `wiki/queries/`，按 schema 格式建页。

## Reuse（复用）

1. 用户把某页用于实际任务后，运行 `python scripts/wiki.py reuse <页路径> "用途说明"`。
2. 工具自动 `used +1`、追加回链、更新 `updated` 日期。
3. 发现内容过时：把 `status` 改为 `stale`，不要删除。

## Lint（自检）

批量摄入后运行 `python scripts/wiki.py lint`，按报告修复断链、孤立页、缺字段。

## 禁止

- 修改或重命名 `raw/sources/` 下的任何文件。
- 移动或重命名用户已有文件。
- 删除 Wiki 页（只改 status）。
- 凭空编造来源；所有要点必须能追溯到 Raw。
