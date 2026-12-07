# Schema · LLM Wiki 结构规则

> 本文件定义 Wiki "如何工作"。每次摄入、查询、复用前，Agent 必须先读它。
> 人负责策展与判断，LLM 负责编译与维护。

## 三层架构

| 层 | 目录 | 权限 | 作用 |
|---|---|---|---|
| Raw | `raw/sources/` | 只读，AI 不许改 | 原始证据，保留出处原文 |
| Wiki | `wiki/` | LLM 维护 | 编译后的概念、实体、来源页 |
| Schema | `schema.md` `purpose.md` `AGENTS.md` | 人定规则 | 定义为什么、怎么做 |

## Wiki 子目录

- `wiki/concepts/` 概念页：方法、模式、理论（如 `收集-检索-复用.md`）
- `wiki/entities/` 实体页：项目、工具、人物、组织（如 `Ollama.md`）
- `wiki/sources/` 来源页：每份 Raw 的原始资料对应一页摘要 + 观点
- `wiki/queries/` 查询页：有价值的问答沉淀，不是一次性对话

## 页面格式

每个 `.md` 必须有 YAML frontmatter：

```yaml
---
id: 20261208-001        # 日期+序号，唯一
title: 页面标题          # 用可搜索的关键词
type: concept           # concept | entity | source | query
created: 2026-12-08
updated: 2026-12-08
source: "[[sources/xxx]]"  # 仅 source 页必填，指向 raw 原文
tags: [知识管理, LLM]
status: active          # active | stable | stale | archive
used: 0                 # 复用次数，每次复用 +1
---
```

正文固定四段：

```markdown
## 一句话
这条笔记回答什么问题（自己的话）

## 要点
可核查的摘录、步骤、数据

## 关联
- [[相关概念]] — 关系说明
- [[相关实体]] — 关系说明

## 回链
- 2026-12-08 用于 XX：改写成 YY，有效 / 无效
```

## 命名规则

1. 文件名 = 标题，空格换连字符，不用斜杠。
2. 链接一律 `[[wiki/concepts/标题]]` 相对写法省略前缀时用 `[[标题]]`，工具会补全。
3. 新概念先搜 `index.md` 和 `wiki/` 全文；已有则**更新**，不新建重复页。
4. 观点冲突：两方都保留，写明来源与时间，不覆盖、不删除。
5. 过时内容打 `status: stale`，不删除；失效内容才 `archive`。

## LLM 配置

`config.json` 控制 Ollama 接入：

- `ollama_host`：默认 `http://127.0.0.1:11434`
- `model`：默认 `qwen3:4b`，可用 `python scripts/wiki.py models` 查看本机模型
- `enabled` / `ingest` / `query`：分别控制总开关、摄入编译、查询回答
- `timeout`：单次生成超时秒数，默认 90

环境变量覆盖：`LLM_WIKI_HOST`、`LLM_WIKI_MODEL`、`LLM_WIKI_TIMEOUT`。
Ollama 连不上或模型缺失时，自动降级为规则编译，`ingest` 与 `query --no-llm` 可强制规则模式。

## 三个操作

| 操作 | 输入 | 动作 | 输出 |
|---|---|---|---|
| Ingest | `inbox/` 或 `raw/sources/` 新资料 | 只读原文 → 抽取实体/概念 → 比对现有 Wiki → 建新页/补旧页/连双链/记冲突 | 来源页 + 概念/实体页 + index/log/overview 更新 |
| Query | 一个问题 | 文件名+标题+全文关键词扫描，返回候选页与摘录 | top-N 命中 + 一处可直接用的摘录 |
| Reuse | 命中的页 + 当前任务 | 改写 → 追加回链 → `used +1` → 过时打标 | 成品 + 被反哺的 Wiki |

## Lint 自检

每次批量摄入后运行 `python scripts/wiki.py lint`，检查：缺 frontmatter、断链、孤立页、重复标题、`used=0` 超过 30 天的页。

## 硬约束

- 不移动、不重命名用户已有文件。Raw 层永不修改。
- 不删除页面；只改 `status`。
- 知识必须留下变化痕迹：`log.md` 记录每次操作。
