# -*- coding: utf-8 -*-
"""学习库根目录的解析 —— 一处定义，程序与测试共用。

为什么单独拎出来：库的位置是**用户的决定**，不该埋在代码的相对路径里。
最早写死成 `../学习库`，也就是把讲义和 Obsidian 笔记塞在**插件开发工作区内部** ——
位置本身就摆错了。

解析优先级（先命中先用）：

1. 环境变量 `COURSE_LIB`（测试用它把产物导进临时沙箱）
2. 程序目录下的 `library.path` 文件（一行路径，**本机配置，不入库**）
3. **往上找一层或两层，哪层像学习库就用它** —— 2026-10-11 程序搬进
   `<库>\\_程序\\` 之后，库根在**上两层**；没有这一档的话下面那条兜底会算成
   `<库>\\_程序\\学习库`（不存在）
4. 兜底：`<程序目录>/../学习库`（保持仓库克隆下来就能跑）

把库放到别处之后，`library.path` 里写一行即可，不用改代码、不用每次设环境变量。
"""
from __future__ import annotations

import os

#: 配置文件的名字（放在程序目录下）
CONFIG_NAME = "library.path"

#: 环境变量名
ENV_NAME = "COURSE_LIB"


def looks_like_library(d: str) -> bool:
    """这个目录像不像「学习库根」？

    两个判据，命中一个就算（都是**实际存在**的东西，不猜）：
      - 有 `.obsidian`（它本来就是 Obsidian 库）；
      - 或者底下有一门带账本的课（`<课>/.ledger/study.json`）。

    为什么需要这一档：程序搬进 `<库>\\_程序\\` 之后，库根在**上两层**，
    而老兜底 `<程序目录>\\..\\学习库` 会算成 `<库>\\_程序\\学习库`（不存在）——
    配置在的时候看不出来，**换台电脑/重新克隆**就会踩到。
    """
    if not d or not os.path.isdir(d):
        return False
    # 盘符根（`D:\\`）永远不算 —— 认错了就是把整个盘当库，后果太荒谬
    if os.path.dirname(os.path.abspath(d)) == os.path.abspath(d):
        return False
    if os.path.isdir(os.path.join(d, ".obsidian")):
        return True
    try:
        names = os.listdir(d)
    except OSError:
        return False
    for c in names:
        if os.path.isfile(os.path.join(d, c, ".ledger", "study.json")):
            return True
    return False


def find_library_above(project_dir: str, levels: int = 2) -> str:
    """从程序目录往上找 1~2 层，返回第一个"像学习库"的那层；找不到返回 ""。"""
    d = os.path.abspath(project_dir)
    for _ in range(levels):
        parent = os.path.dirname(d)
        if not parent or parent == d:
            break
        if looks_like_library(parent):
            return parent
        d = parent
    return ""


def config_file(project_dir: str) -> str:
    return os.path.join(project_dir, CONFIG_NAME)


def read_config(project_dir: str) -> str:
    """读 `library.path` 里的路径；没有/空/注释行 → 返回 ""。"""
    p = config_file(project_dir)
    if not os.path.isfile(p):
        return ""
    try:
        with open(p, encoding="utf-8-sig") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#"):
                    return line
    except OSError:
        return ""
    return ""


def resolve(project_dir: str) -> str:
    """按优先级解析出学习库根目录（绝对路径）。"""
    v = os.environ.get(ENV_NAME)
    if v and v.strip():
        return os.path.abspath(v.strip())
    c = read_config(project_dir)
    if c:
        # 支持相对路径（相对程序目录），但推荐写绝对路径
        return os.path.abspath(os.path.join(project_dir, c)
                               if not os.path.isabs(c) else c)
    up = find_library_above(project_dir)
    if up:
        return up
    return os.path.abspath(os.path.join(project_dir, "..", "学习库"))


def write_config(project_dir: str, path: str) -> str:
    """把库位置写进 `library.path`，返回写好的文件路径。"""
    p = config_file(project_dir)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write("# 学习库（讲义 + Obsidian 笔记 + Anki 账本）的根目录。\n")
        f.write("# 本机配置，不入库。改这里即可换库位置，不用改代码。\n")
        f.write(os.path.abspath(path) + "\n")
    return p
