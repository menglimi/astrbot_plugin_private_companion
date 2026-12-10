"""Mirror the selected source files of astrbot_plugin_bili_scroll into the V2 bili extension.

This is a local development tool. It never runs inside the plugin and it is not
part of the release archive: it copies bytes from the B站 plugin checkout into
``astrbot_host/native_extensions/bili/source`` and records a baseline
fingerprint, so later upstream changes can be listed instead of guessed.

Usage:
    python tools/sync_bili_source.py --check   # 只报告差异，不写任何文件
    python tools/sync_bili_source.py --sync    # 复制文件并更新基线

退出码：0 无差异 / 成功；1 有差异或执行失败。
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
# 源仓库位置因机器而异，不写死本机路径：优先 --source，其次环境变量 BILI_SOURCE_ROOT。
DEFAULT_SOURCE = Path(os.environ.get("BILI_SOURCE_ROOT") or ".")
DEFAULT_DEST = ROOT / "astrbot_host" / "native_extensions" / "bili" / "source"
BASELINE_NAME = "SYNC_BASELINE.json"
SOURCE_PACKAGE = "core"
SCHEMA = "companion.bili-sync.v1"

# 只同步实际需要的模块。用排除清单而不是包含清单，源仓库新增的文件才会自动进来。
#
# 判断依据是**可达性**，不是「看着像死代码」：从 host / runtime / sources /
# reply_service / private_service 出发沿 import 走一遍，走不到的文件不会被任何
# 运行路径加载。留着的代价是实打实的——源码包上限 16 MiB。
# core/live_danmaku.py 收录但**只用品它的发送链路**：监听、回复、好感度那一半
# 由 PC 的 live 扩展独家负责（四套客户端 + 亚秒级 WS，比这里的 5 秒轮询强得多）。
# 两套监听并行的代价是两次模型调用、两份记忆和翻倍的风控命中，所以这里只接
# `_send_live_danmaku_text` 一族。
EXCLUDED_FILES = frozenset({
    "core/tools.py",          # AstrBot FunctionTool ABI，V2 用 native provider 声明
    "core/webui_bridge.py",   # AstrBot WebUI，V2 有自己的 page_api
    # 分享解析与本地视频分析整块没接。分享解析器不只是「发解析卡片」——它还有
    # 「这条消息该怎么处理」的判断，但那个判断只有 local_video 在用；而本地视频
    # 分析由 runtime.analyze_local_video 自己做（走 `_analyze_video_media` 的本地
    # 分支），不经过 LocalVideoMixin。两个文件一起排除：谁也不加载谁。
    "core/share.py",
    "core/local_video.py",
    # B 站插件自己的对外接口：给别的插件按 star 名取它的记忆（memory_api）、第三方
    # 扩展的注册与分发（extension_api + extensions/）。内置成能力后没有 star 对象，
    # 也没有第三方扩展要注册。lm_bridge 是往 livingmemory 端点写观片记录，而它的
    # 调用方在被排除的 proactive.py 里。
    "core/memory_api.py",
    "core/extension_api.py",
    "core/lm_bridge.py",
    # 下面这些能力还没有接到宿主上（动态、私信、独立的评论回复、
    # 自主日程、周报、好感度、人格演化、记忆整合）。它们的 mixin 没有任何
    # 活代码可达——只被 core/__init__.py 的懒导出表提到，而那个表是
    # __getattr__ 触发的，不 import 就用不到。
    #
    # 留着的代价是实打实的：源码包上限 16 MiB，而这些加起来 0.53 MiB。
    # 等对应链路真接上时再从这张表里删掉，随那条改动一起进来。
    # （番剧已经接上了，所以 core/bangumi.py 不在这张表里。）
    "core/affection.py",
    "core/consolidation.py",
    "core/dynamic.py",
    "core/personality.py",
    "core/private_messages.py",
    "core/proactive.py",
    "core/reply.py",
    "core/schedule_mixin.py",
    "core/weekly.py",
})
# 整目录排除：扩展机制是给第三方注册的，能力内置后连入口都没有。
EXCLUDED_PREFIXES = ("core/extensions/",)
# 非 .py 但必须一起搬的（SQLite DDL、扩展接口清单）
EXTRA_SUFFIXES = frozenset({".sql", ".json"})

# 镜像后必须施加的最小补丁。用字节替换而非重写，源仓库零改动，
# 因此在 B 站插件里不会出现「为宿主让路」的分支。
#   core/config.py 的 DATA_DIR 是导入即固化的模块常量，被 32 个文件绑走；
#   默认值取 StarTools.get_data_dir()，而它基于 os.getcwd()，
#   直接导入会在测试时把 data/ 写进仓库根。
PATCHES: dict[str, tuple[tuple[bytes, bytes], ...]] = {
    "core/config.py": ((
        b"DATA_DIR = str(StarTools.get_data_dir(PLUGIN_NAME))",
        b'DATA_DIR = os.environ.get("ASTRBOT_BILI_DATA_DIR") or str(StarTools.get_data_dir(PLUGIN_NAME))',
    ),),
    # core/proactive.py 的池权重日志在 f-string 表达式里复用了外层的双引号，
    # 这是 PEP 701（Python 3.12+）才允许的写法。本仓库声明 requires-python >=3.10、
    # CI 跑 3.11，那行会让 `compile()` 直接 SyntaxError，整个包打不出来。
    # 换成单引号语义不变——它只是一行日志。
    "core/proactive.py": ((
        b'{", ".join(kept)}',
        b"{', '.join(kept)}",
    ),),
}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def collect(source: Path) -> dict[str, Path]:
    """Map 'core/xxx.py' -> absolute path for every file that must be synced."""
    package = source / SOURCE_PACKAGE
    if not package.is_dir():
        raise SystemExit(f"源仓库缺少 {SOURCE_PACKAGE}/ 目录：{package}")
    found: dict[str, Path] = {}
    for path in sorted(package.rglob("*")):
        if not path.is_file() or "__pycache__" in path.parts or path.suffix == ".bak":
            continue
        if path.suffix != ".py" and path.suffix not in EXTRA_SUFFIXES:
            continue
        relative = path.relative_to(source).as_posix()
        if relative in EXCLUDED_FILES or relative.startswith(EXCLUDED_PREFIXES):
            continue
        found[relative] = path
    return found


def git_state(source: Path) -> tuple[str, list[str]]:
    """Return (HEAD commit, porcelain lines). Missing git is not fatal."""
    def run(*args: str) -> str:
        try:
            completed = subprocess.run(("git", "-C", str(source), *args),
                                       capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            return ""
        return completed.stdout.strip() if completed.returncode == 0 else ""

    commit = run("rev-parse", "--short", "HEAD")
    status = [line for line in run("status", "--porcelain").splitlines() if line.strip()]
    return commit, status


def baseline_path(dest: Path) -> Path:
    return dest.parent / BASELINE_NAME


def load_baseline(dest: Path) -> dict:
    path = baseline_path(dest)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        print(f"警告：基线文件无法解析，按空基线处理：{path}")
        return {}
    return data if isinstance(data, dict) else {}


def compare(current: dict[str, Path], baseline: dict) -> tuple[list[str], list[str], list[str]]:
    recorded = baseline.get("files") if isinstance(baseline.get("files"), dict) else {}
    added = sorted(name for name in current if name not in recorded)
    removed = sorted(name for name in recorded if name not in current)
    changed = sorted(name for name in current
                     if name in recorded and digest(current[name]) != recorded[name])
    return added, changed, removed


def describe(source: Path) -> str:
    commit, dirty = git_state(source)
    if not commit:
        return "源仓库：无法读取 git 状态"
    suffix = "" if not dirty else f"，工作区脏（{len(dirty)} 项未提交）"
    return f"源仓库：{source} @ {commit}{suffix}"


def do_check(source: Path, dest: Path) -> int:
    current = collect(source)
    baseline = load_baseline(dest)
    print(describe(source))
    if not baseline:
        print(f"尚无基线，共 {len(current)} 个文件待首次同步。请运行 --sync。")
        return 1

    added, changed, removed = compare(current, baseline)
    recorded_commit = baseline.get("source_commit") or "?"
    print(f"基线：{recorded_commit}，{len(baseline.get('files') or {})} 个文件")
    if not (added or changed or removed):
        print("无差异，本地副本与基线一致。")
        return 0

    for label, items in (("新增", added), ("修改", changed), ("删除", removed)):
        if not items:
            continue
        print(f"\n{label} {len(items)} 个：")
        for name in items:
            print(f"  {label[0]}  {name}")
    print("\n以上差异尚未同步。确认要跟随后运行 --sync。")
    return 1


def do_sync(source: Path, dest: Path) -> int:
    current = collect(source)
    commit, dirty = git_state(source)
    if dirty:
        print(f"警告：源仓库有 {len(dirty)} 项未提交改动，本次基线将记录为脏状态：")
        for line in dirty[:12]:
            print(f"  {line}")
        if len(dirty) > 12:
            print(f"  ...（另有 {len(dirty) - 12} 项）")

    added, changed, removed = compare(current, load_baseline(dest))
    for name, path in current.items():
        target = dest / name
        target.parent.mkdir(parents=True, exist_ok=True)
        # 二进制复制：避免换行符被重编码，源仓库是 CRLF/LF 混排。
        target.write_bytes(path.read_bytes())

    patched = []
    for name, replacements in PATCHES.items():
        target = dest / name
        if not target.is_file():
            continue
        raw = target.read_bytes()
        applied = 0
        for old, new in replacements:
            if old in raw:
                raw = raw.replace(old, new)
                applied += 1
        if applied:
            target.write_bytes(raw)
            patched.append(name)

    # 镜像根必须是个包，否则 core/ 的相对导入起不来；它也在打包清单里，
    # 少了这一行「从零 sync」出来的副本会直接 import 失败。
    package_init = dest / "__init__.py"
    if not package_init.exists():
        package_init.parent.mkdir(parents=True, exist_ok=True)
        package_init.write_text(
            '"""Mirrored source of astrbot_plugin_bili_scroll, kept by tools/sync_bili_source.py."""\n',
            encoding="utf-8", newline="\n")

    removed_left = [name for name in removed if (dest / name).exists()]

    payload = {
        "schema": SCHEMA,
        "source_repository": source.name,
        "source_commit": commit,
        "source_dirty": bool(dirty),
        "source_dirty_paths": dirty,
        "synced_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "excluded": sorted(EXCLUDED_FILES) + sorted(EXCLUDED_PREFIXES),
        "patched": patched,
        "files": {name: digest(path) for name, path in current.items()},
    }
    path = baseline_path(dest)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8", newline="\n")

    print(describe(source))
    print(f"已同步 {len(current)} 个文件到 {dest}")
    print(f"基线已写入 {path}")
    if patched:
        print(f"已施加镜像补丁：{', '.join(patched)}")
    if added or changed:
        print(f"本次变动：新增 {len(added)}，修改 {len(changed)}")
    if removed_left:
        print(f"\n以下 {len(removed_left)} 个文件源端已不存在，目标端保留未删（删文件由人确认）：")
        for name in removed_left:
            print(f"  -  {name}")
    return 0


def _use_utf8_console() -> None:
    """Python 在 Windows 上默认按 cp936 写 stdout，而 pwsh / Windows Terminal 读 UTF-8。"""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if not callable(reconfigure):
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            pass


def main(argv: list[str]) -> int:
    _use_utf8_console()
    parser = argparse.ArgumentParser(description="同步 B站插件源码到 V2 bili 内置能力")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE, help="B站插件仓库路径")
    parser.add_argument("--dest", type=Path, default=DEFAULT_DEST, help="镜像目标目录")
    parser.add_argument("--sync", action="store_true", help="复制文件并更新基线")
    parser.add_argument("--check", action="store_true", help="只报告差异，不写文件")
    args = parser.parse_args(argv)

    if args.sync == args.check:
        parser.error("必须且只能指定 --check 或 --sync 其中一个")
    if not (args.source / SOURCE_PACKAGE).is_dir():
        parser.error(
            f"源仓库路径无效：{args.source}\n"
            "用 --source 或环境变量 BILI_SOURCE_ROOT 指向 B站插件仓库（含 core/ 的根目录）。")
    source, dest = args.source.resolve(), args.dest.resolve()
    return do_sync(source, dest) if args.sync else do_check(source, dest)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
