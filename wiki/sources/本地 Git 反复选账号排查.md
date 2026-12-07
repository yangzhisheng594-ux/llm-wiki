---
id: "20261208-001"
title: "本地 Git 反复选账号排查"
type: "source"
created: "2026-12-08"
updated: "2026-12-08"
source: "[[本地 Git 反复选账号排查]]"
tags: ["Git", "排障"]
status: "active"
used: 1
---

## 一句话
本地 Git 推送时因凭据管理器重复弹出账号选择框，需排查并清理 Windows 凭据管理器中重复的 GitHub 账号凭据条目。

## 要点
- 现象：push 时 Git Credential Manager 反复弹出账号选择框
- 根因：Windows 凭据管理器中同一主机存了两份身份，分别为 git:https://github.com 和 git:https://x-access-token@github.com
- 成因：曾用带 token 的临时 URL 推送，导致凭据助手将 userinfo 保存为不同账号
- 区分：认证身份由 URL、credential.helper 和 Windows 凭据决定；user.name 与 user.email 仅用于 commit，不参与登录
- 其他诱因：system 与 user 两级均配置了 credential.helper=manager；本机存在 WorkBuddy PortableGit 和 D:/Git 两套 Git；代理或 token 失效导致 401 后重新认证
- 排查命令：where git、git config --show-origin --list、git config --get-all credential.helper、git remote -v、cmdkey /list | findstr github
- 处理方法：删除旧凭据条目，remote URL 去掉 @ 和 token，user 级 helper 只留一条，补全局提交身份，多账号用 credential.useHttpPath 或 SSH Host 别名
- 教训：不要在 remote URL 中写 token，凭据应由 helper 管理

## 关联
- [[Git Credential Manager]] — entity
- [[Windows 凭据管理器]] — entity
- [[Git URL]] — entity
- [[remote URL]] — entity
- [[credential.helper]] — concept
- [[Git 配置]] — concept
- [[Git 仓库]] — concept

## 回链
- 2026-12-08 摄入 raw/sources/本地 Git 反复选账号排查.md（编译方式：llm:qwen3:4b）- 2026-12-08 用于 回答用户 Git 账号问题
