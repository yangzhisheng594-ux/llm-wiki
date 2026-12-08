#!/usr/bin/env python3
"""LLM Wiki 桌面小窗口：双击快捷方式即可用，不用记命令。"""

from __future__ import annotations

import json
import subprocess
import sys
import webbrowser
from pathlib import Path
from tkinter import END, Scrollbar, Text, filedialog, ttk, Tk

ROOT = Path(__file__).resolve().parent
PY = sys.executable
CLI = ROOT / "scripts" / "wiki.py"
PAGE = ROOT / "site" / "index.html"
INBOX = ROOT / "inbox"

FONT = ("Microsoft YaHei UI", 10)


def run_cli(args: list[str], timeout: int = 180) -> str:
    cmd = [PY, str(CLI)] + args
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    out = (r.stdout or "").strip()
    err = (r.stderr or "").strip()
    return out or err or "(无输出)"


class App:
    def __init__(self, root: Tk):
        self.root = root
        root.title("LLM Wiki")
        root.geometry("760x560")
        root.minsize(620, 460)
        root.configure(bg="#FBF9F5")

        style = ttk.Style()
        style.configure("TButton", font=FONT, padding=8, background="#FFFFFF", foreground="#1D1B18")
        style.configure("TEntry", font=FONT, padding=6, fieldbackground="#FFFFFF")
        style.configure("TLabel", background="#FBF9F5", foreground="#4A453E")

        head = ttk.Frame(root, padding=(20, 18, 20, 10))
        head.pack(fill="x")
        ttk.Label(head, text="LLM Wiki", font=("Microsoft YaHei UI", 16, "bold"), foreground="#1D1B18").pack(anchor="w")
        ttk.Label(head, text="把资料丢进来，之后直接问它。", font=FONT, foreground="#8C8478").pack(anchor="w", pady=(4, 0))

        bar = ttk.Frame(root, padding=(20, 6, 20, 10))
        bar.pack(fill="x")
        ttk.Button(bar, text="1 选文件并摄入", command=self.ingest).grid(row=0, column=0, padx=(0, 8), pady=4, sticky="ew")
        ttk.Button(bar, text="2 打开索引页", command=self.open_page).grid(row=0, column=1, padx=(0, 8), pady=4, sticky="ew")
        ttk.Button(bar, text="3 检查 Wiki", command=self.check).grid(row=0, column=2, padx=(0, 8), pady=4, sticky="ew")
        ttk.Button(bar, text="4 刷新状态", command=self.status).grid(row=0, column=3, pady=4, sticky="ew")
        ttk.Button(bar, text="5 用 Obsidian 打开", command=self.open_obsidian).grid(row=1, column=0, columnspan=4, pady=4, sticky="ew")
        for i in range(4):
            bar.columnconfigure(i, weight=1)

        ask = ttk.Frame(root, padding=(20, 6, 20, 6))
        ask.pack(fill="x")
        ttk.Label(ask, text="问我：", font=FONT).pack(side="left")
        self.q = ttk.Entry(ask, font=FONT)
        self.q.insert(0, "知识库怎么复用")
        self.q.pack(side="left", fill="x", expand=True, padx=(8, 8))
        self.q.bind("<Return>", lambda _: self.ask())
        ttk.Button(ask, text="提问", command=self.ask).pack(side="left")

        mid = ttk.Frame(root, padding=(20, 6, 20, 6))
        mid.pack(fill="both", expand=True)
        ttk.Label(mid, text="结果", font=("Microsoft YaHei UI", 11, "bold"), foreground="#111315").pack(anchor="w")
        self.out = tk_text(mid)

        foot = ttk.Frame(root, padding=(20, 4, 20, 16))
        foot.pack(fill="x")
        ttk.Label(foot, text="流程：选文件 → 摄入 → 提问。文件放哪都行，不会移动或改名。", font=FONT, foreground="#B5ADA1").pack(anchor="w")

    def show(self, text: str) -> None:
        self.out.delete("1.0", END)
        self.out.insert(END, text)

    def busy(self) -> None:
        self.show("处理中，本地模型可能要等十几秒……")
        self.root.update_idletasks()

    def ingest(self) -> None:
        f = filedialog.askopenfilename(title="选一篇资料", initialdir=str(INBOX), filetypes=[("Markdown / 文本", "*.md *.txt"), ("所有文件", "*.*")])
        if not f:
            return
        self.busy()
        try:
            raw = run_cli(["ingest", f])
            data = json.loads(raw)
            lines = [
                f"已摄入：{data.get('title', Path(f).stem)}",
                f"编译方式：{data.get('engine', '?')}",
                f"新建 {len(data.get('created', []))} 页，更新 {len(data.get('updated', []))} 页",
                "",
                "新建页面：",
            ] + [f"- {x}" for x in data.get("created", [])]
            self.show("\n".join(lines))
            run_cli(["site"])
        except Exception as e:
            self.show(f"摄入失败：{e}")

    def ask(self) -> None:
        q = self.q.get().strip()
        if not q:
            return
        self.busy()
        try:
            raw = run_cli(["query", q, "--top", "5", "--json"])
            data = json.loads(raw)
            lines = [f"问：{q}", "", f"答：{data.get('answer') or '（本次没有生成回答）'}", "", "相关笔记："]
            for i, h in enumerate(data.get("hits", []), 1):
                lines.append(f"{i}. {h['title']}  [{h['path']}]")
            self.show("\n".join(lines))
        except Exception as e:
            self.show(f"提问失败：{e}")

    def open_page(self) -> None:
        try:
            run_cli(["site"])
            webbrowser.open(PAGE.as_uri())
            self.show(f"已打开索引页：\n{PAGE}")
        except Exception as e:
            self.show(f"打开失败：{e}")

    def open_obsidian(self) -> None:
        vault = ROOT / "wiki"
        exe = Path(r"C:\Users\yzs\AppData\Local\Programs\Obsidian\Obsidian.exe")
        try:
            if exe.exists():
                subprocess.Popen([str(exe), "-o", str(vault)])
                self.show(f"已用 Obsidian 打开仓库：\n{vault}")
            else:
                import urllib.parse
                uri = "obsidian://open?" + urllib.parse.urlencode({"path": str(vault)})
                webbrowser.open(uri)
                self.show(f"已请求 Obsidian 打开仓库：\n{vault}")
        except Exception as e:
            self.show(f"打开 Obsidian 失败：{e}\n目录：{vault}")

    def check(self) -> None:
        self.busy()
        self.show(run_cli(["lint"]))

    def status(self) -> None:
        self.show(run_cli(["status"]) + "\n\n" + run_cli(["models"]))


def tk_text(parent):
    frame = ttk.Frame(parent)
    frame.pack(fill="both", expand=True, pady=(6, 0))
    t = Text(frame, font=FONT, wrap="word", bg="#FFFFFF", fg="#1D1B18", relief="flat", height=12)
    s = Scrollbar(frame, orient="vertical", command=t.yview)
    t.configure(yscrollcommand=s.set)
    t.pack(side="left", fill="both", expand=True)
    s.pack(side="right", fill="y")
    return t


if __name__ == "__main__":
    root = Tk()
    App(root)
    root.mainloop()
