# 本地 Git 反复选账号排查

> 来源：2026-12-08 本机实际排查记录

## 要点
- 现象：push 时 Git Credential Manager 反复弹出账号选择框。
- 根因：Windows 凭据管理器里同一主机存了两份身份，分别是 `git:https://github.com` 和 `git:https://x-access-token@github.com`。
- 成因：曾用带 token 的临时 URL 推送，凭据助手把 userinfo 当作不同账号保存。
- 区分：认证身份由 URL、credential.helper 和 Windows 凭据决定；`user.name` 与 `user.email` 只写进 commit，不参与登录。
- 其他诱因：system 与 user 两级都配置了 `credential.helper=manager`；本机存在 WorkBuddy PortableGit 和 D:/Git 两套 Git；代理或 token 失效导致 401 后重新认证。
- 排查命令：`where git`、`git config --show-origin --list`、`git config --get-all credential.helper`、`git remote -v`、`cmdkey /list | findstr github`。
- 处理方法：删除旧凭据条目，remote 去掉 @ 和 token，user 级 helper 只留一条，补全局提交身份，多账号用 `credential.useHttpPath` 或 SSH Host 别名。
- 教训：不要在 remote URL 里写 token，凭据交给 helper 管理。
