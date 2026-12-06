"""Run in the logged-in desktop session; return screenshots and coarse presence only, never chat or schedule."""

from __future__ import annotations

import argparse
import asyncio
import atexit
import base64
from collections import OrderedDict
import ctypes
from ctypes.util import find_library
from datetime import datetime, timezone
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import inspect
import io
import json
import logging
import math
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import threading
import time
from urllib.parse import unquote, urlsplit
from uuid import uuid4


PROTOCOL = "companion.screen-capture.v1"
PRESENCE_PROTOCOL = "companion.screen-presence.v1"
MAX_BYTES = 5 * 1024 * 1024
MAX_IDLE_SECONDS = 30 * 24 * 3600  # 2592000 (30-day clamp)
MAX_PRESENCE_GAPS = 16
MAX_PRESENCE_GAP_CHARS = 512
MAX_TELEMETRY_TEXT_CHARS = 80

ALLOWED_PRESENCE_STATES = frozenset((
    "active", "watching_media", "idle", "afk", "locked", "screen_off", "unknown",
))
ALLOWED_DISPLAY_POWER = frozenset(("on", "off", "dim", "unknown"))
ALLOWED_APP_CATEGORIES = frozenset((
    "coding", "browser", "video", "music", "game", "reading",
    "office", "chat", "system", "private", "other", "unknown",
))
ALLOWED_MEDIA_STATUSES = frozenset(("playing", "paused", "stopped", "unknown"))
ALLOWED_PRESENCE_PRIVACY_MODES = frozenset(("strict", "credentials_only", "off"))
DEFAULT_PRESENCE_PRIVACY_MODE = "strict"
MEDIA_RESPONSE_KEYS = frozenset(("status", "title", "artist", "source_app"))
POWER_RESPONSE_KEYS = frozenset((
    "has_battery", "on_ac", "battery_percent", "charging", "battery_saver",
))
PRESENCE_RESPONSE_KEYS = frozenset((
    "schema", "device_id", "captured_at", "state", "idle_seconds",
    "display_power", "app_category", "app_name", "window_title",
    "privacy_redacted", "media_active", "media", "power", "gaps",
))
_OTP_WORD_RE = re.compile(r"(?:^|[\s\-_:|/()\[\]])(?:otp|totp|2fa|mfa)(?:$|[\s\-_:|/()\[\]])")
_DOTENV_RE = re.compile(r"""(?:^|[\s/\\(\["'`])\.env(?:\.[a-z0-9_-]+)?(?:$|[\s/\\)\]"'`:,\-*])""")
_IOREG_POWER_RE = re.compile(r'"DevicePowerState"\s*=\s*(\d+)')
_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff\x00-\x1f\x7f]")
_URL_RE = re.compile(r"(?i)\b(?:https?|file|ftp|wss?)://[^\s\"'<>|]+|\bwww\.[^\s\"'<>|]+")
_QUERY_RE = re.compile(r"\?[A-Za-z0-9_=&%.:+-]{3,}")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_IPV4_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}(?::\d{1,5})?\b")
_IPV6_RE = re.compile(r"\b(?:[0-9a-fA-F]{1,4}:){3,7}[0-9a-fA-F]{1,4}\b")
_WIN_PATH_RE = re.compile(r"""(?:(?<![A-Za-z0-9])[A-Za-z]:\\|\\\\[^\\\s"'<>|]+\\)[^\s"'<>|*?]+""")
_POSIX_PATH_RE = re.compile(
    r"""(?<![A-Za-z0-9])/(?:Users|home|root|etc|var|tmp|opt|mnt|Volumes|Library|private|srv|usr|proc|run)/[^\s"'<>|]+"""
)
_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}(?:\.[A-Za-z0-9_-]*)?\b")
_KEY_KV_RE = re.compile(
    r"(?i)\b(?:bearer|token|api[_-]?key|access[_-]?token|secret[_-]?key|client[_-]?secret|auth(?:orization)?)\s*[:= ]\s*[A-Za-z0-9._+/=-]{8,}"
)
_KEY_PREFIX_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:sk-(?:proj-)?|gh[pousr]_|github_pat_|glpat-|xox[baprs]-|AIza|AKIA|abk_)[A-Za-z0-9._-]{8,}"
)
_LONG_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9])[A-Za-z0-9_+/=-]{28,}(?![A-Za-z0-9])")
_CARD_OR_PHONE_RE = re.compile(r"(?<!\d)\d(?:[\s-]?\d){10,18}(?!\d)")
_EDGE_MORE_PAGES_RE = re.compile(
    r"(?:\s*(?:和另外\s*\d+\s*个页面|and\s+\d+\s+more\s+pages?))\s*$",
    re.IGNORECASE,
)
_REDUNDANT_TITLE_SUFFIX_RE = re.compile(
    r"\s*(?:[-–—|]\s*(?:"
    r"Google Chrome|Microsoft Edge|Mozilla Firefox|Brave|Opera|Vivaldi|Arc|Safari|"
    r"Visual Studio Code|Cursor|Windsurf|Antigravity|PyCharm|IntelliJ IDEA|WebStorm|"
    r"VLC media player|PotPlayer|Obsidian|Notion|Microsoft Word|Microsoft Excel|PowerPoint"
    r"))\s*$",
    re.IGNORECASE,
)

log = logging.getLogger("companion.screen.collector")

# Credential/secret markers enforced in both "strict" and "credentials_only" modes.
_CREDENTIAL_PROCESS_EXACT = frozenset((
    "1password", "bitwarden", "keepass", "keepassxc", "enpass", "dashlane",
    "lastpass", "roboform", "nordpass", "protonpass", "vaultwarden",
    "passbolt", "keychain", "keychain access", "seahorse", "kwalletmanager",
    "kwalletmanager5", "authy", "ente_auth", "enteauth", "2fas",
    "authenticator", "yubico authenticator", "yubioath-desktop",
))
_CREDENTIAL_PROCESS_SUBSTRINGS = (
    "1password", "bitwarden", "keepass", "enpass", "lastpass", "dashlane",
    "nordpass", "protonpass", "vaultwarden", "keychain", "kwallet",
    "authenticator",
)
_CREDENTIAL_TITLE_SUBSTRINGS = (
    # Password managers & authenticators
    "1password", "bitwarden", "keepass", "enpass", "lastpass", "dashlane",
    "proton pass", "nordpass", "vaultwarden", "password manager",
    "password vault", "key vault", "hashicorp vault",
    "密码管理", "密码库", "钥匙串", "authenticator", "验证器", "身份验证器",
    "一次性密码", "动态口令",
    # Secrets, keys, credentials
    "id_rsa", "id_ed25519", "id_ecdsa", "id_dsa", "authorized_keys",
    "credentials", "secrets", "secret_key", "api_key", "apikey",
    "private_key", "private key", "access_token", "client_secret",
    ".pem", ".p12", ".pfx", ".kdbx", "keystore",
    "密钥", "凭据", "私钥", "助记词", "recovery phrase", "seed phrase",
)

# Privacy markers checked BEFORE any normal category mapping in "strict" mode.
_PRIVATE_PROCESS_EXACT = _CREDENTIAL_PROCESS_EXACT | frozenset((
    "tor", "torbrowser", "mullvadbrowser",
    "alipay", "wechatpay", "unionpay", "upclient",
    "ledger live", "trezor-suite", "exodus", "electrum",
))
_PRIVATE_PROCESS_SUBSTRINGS = _CREDENTIAL_PROCESS_SUBSTRINGS + (
    "alipay", "wechatpay", "unionpay", "torbrowser",
)
_PRIVATE_TITLE_SUBSTRINGS = _CREDENTIAL_TITLE_SUBSTRINGS + (
    # Incognito / private browsing
    "incognito", "inprivate", "private browsing", "private window",
    "tor browser", "无痕", "隐私浏览", "隐私模式", "隐私窗口",
    "私密浏览", "隐身模式", "隐身窗口",
    # Banking & payment
    "alipay", "支付宝", "wechat pay", "wechatpay", "微信支付",
    "unionpay", "云闪付", "银联", "paypal", "online banking",
    "internet banking", "netbank", "网银", "网上银行", "手机银行",
    "银行登录", "收银台", "支付密码", "付款码", "银行卡", "信用卡",
    "招商银行", "工商银行", "建设银行", "中国银行", "农业银行",
    "交通银行", "平安银行", "民生银行", "浦发银行", "中信银行",
    "兴业银行", "光大银行", "邮储银行", "bank of ", "chase.com",
    "wellsfargo", "citibank", "hsbc",
    # Crypto wallets
    "metamask", "phantom wallet", "ledger live", "trezor", "加密钱包",
)

_CHAT_PROCESSES = frozenset((
    "qq", "qqnt", "tim", "wechat", "weixin", "wechatappex",
    "telegram", "telegram-desktop", "unigram",
    "discord", "discordptb", "discordcanary",
    "slack", "feishu", "lark", "dingtalk", "dingtalklauncher",
    "teams", "ms-teams", "signal", "whatsapp", "line", "skype",
    "element", "element-desktop", "zoom", "wemeet", "wemeetapp",
    "tencentmeeting", "viber", "kakaotalk", "messages", "ichat",
))
_CODING_PROCESSES = frozenset((
    "code", "code-insiders", "code - insiders", "cursor", "windsurf",
    "antigravity", "zed", "sublime_text", "subl", "atom", "notepad++",
    "vim", "nvim", "gvim", "emacs", "hx", "helix", "trae", "kiro",
    "pycharm", "pycharm64", "idea", "idea64", "webstorm", "webstorm64",
    "clion", "clion64", "goland", "goland64", "rider", "rider64",
    "datagrip", "datagrip64", "phpstorm", "phpstorm64", "rubymine",
    "androidstudio", "studio64", "devenv", "xcode", "eclipse", "netbeans",
    "qtcreator", "vscodium", "codium",
    "windowsterminal", "wt", "cmd", "powershell", "pwsh", "conhost",
    "mintty", "wezterm", "wezterm-gui", "alacritty", "kitty", "iterm2",
    "terminal", "gnome-terminal", "gnome-terminal-server", "konsole",
    "xfce4-terminal", "foot", "ghostty", "hyper", "tabby", "mobaxterm",
    "xshell", "putty", "finalshell", "termius", "git-bash", "warp",
    "postman", "insomnia", "bruno", "dbeaver", "navicat", "tableplus",
    "docker desktop", "githubdesktop", "sourcetree", "fork", "gitkraken",
    "fiddler", "wireshark", "charles", "blender", "unity", "unrealeditor",
    "godot",
))
_VIDEO_PROCESSES = frozenset((
    "vlc", "mpv", "mpvnet", "potplayer", "potplayermini", "potplayermini64",
    "mpc-hc", "mpc-hc64", "mpc-be", "mpc-be64", "iina", "quicktime player",
    "video.ui", "wmplayer", "kodi", "plex", "jellyfin", "emby",
    "bilibili", "iqiyi", "qyclient", "youku", "qqlive", "tenvideo",
    "mangotv", "douyu", "huya", "twitch", "netflix", "primevideo",
    "disneyplus", "obs64", "obs32", "obs", "dandanplay", "zyplayer",
    "nplayer", "infuse", "celluloid", "totem", "smplayer", "kmplayer",
    "microsoft.media.player",
))
_MUSIC_PROCESSES = frozenset((
    "spotify", "cloudmusic", "neteasecloudmusic", "qqmusic", "kugou",
    "kuwo", "foobar2000", "aimp", "musicbee", "itunes", "music",
    "applemusic", "lx-music-desktop", "yesplaymusic", "cider", "tidal",
    "deezer", "rhythmbox", "audacious", "clementine", "strawberry",
    "elisa", "deadbeef", "mediamonkey", "winamp", "splayer", "saltplayer",
))
_GAME_PROCESSES = frozenset((
    "steam", "steamwebhelper", "epicgameslauncher", "battle.net",
    "riotclientux", "leagueclient", "leagueclientux", "league of legends",
    "valorant", "valorant-win64-shipping", "cs2", "csgo", "dota2",
    "genshinimpact", "yuanshen", "starrail", "zenlesszonezero", "bh3",
    "wuthering waves", "naraka", "eldenring", "cyberpunk2077", "bg3",
    "bg3_dx11", "minecraft", "robloxplayerbeta", "tgp_daemon", "wegame",
    "xboxapp", "playnite", "retroarch", "yuzu", "ryujinx", "dolphin-emu",
    "pcsx2", "rpcs3", "osu!", "osu", "terraria", "stardew valley",
    "factorio", "rimworld", "helldivers2", "palworld", "b1-win64-shipping",
    "r5apex", "overwatch", "tslgame", "wow", "ffxiv", "ffxiv_dx11",
    "vrchat", "mahjongsoul",
))
_READING_PROCESSES = frozenset((
    "acrobat", "acrord32", "foxitpdfreader", "foxitreader", "sumatrapdf",
    "okular", "evince", "zathura", "sioyek", "calibre", "ebook-viewer",
    "kindle", "koodo-reader", "thorium", "foliate", "cajviewer",
    "pdfxedit", "preview", "books", "ibooks", "obsidian", "logseq",
    "typora", "marktext", "zotero", "mendeley", "readwise", "weread",
    "neatreader", "knotes",
))
_OFFICE_PROCESSES = frozenset((
    "winword", "excel", "powerpnt", "onenote", "outlook", "msaccess",
    "mspub", "visio", "wps", "wpsoffice", "et", "wpp", "soffice",
    "soffice.bin", "libreoffice", "swriter", "scalc", "simpress",
    "pages", "numbers", "keynote", "notion", "craft", "evernote",
    "yinxiang", "youdaonote", "flomo", "xmind", "mindmaster", "figma",
    "sketch", "photoshop", "illustrator", "premiere", "afterfx",
    "resolve", "capcut", "jianyingpro", "audacity", "gimp", "inkscape",
    "krita", "paintdotnet", "mspaint", "notepad", "textedit", "gedit",
    "kate", "thunderbird", "foxmail",
))
_BROWSER_PROCESSES = frozenset((
    "chrome", "msedge", "firefox", "brave", "opera", "vivaldi", "safari",
    "arc", "chromium", "chromium-browser", "google-chrome", "edge",
    "waterfox", "librewolf", "zen", "floorp", "yandex", "360chrome",
    "360se", "qqbrowser", "sogouexplorer", "quark", "ucbrowser",
    "maxthon", "epiphany", "falkon",
))
_SYSTEM_PROCESSES = frozenset((
    "explorer", "searchhost", "searchapp", "shellexperiencehost",
    "startmenuexperiencehost", "systemsettings", "control", "taskmgr",
    "mmc", "regedit", "msiexec", "dwm", "lockapp", "logonui", "consent",
    "snippingtool", "screenclippinghost", "finder", "system preferences",
    "activity monitor", "loginwindow", "screensaverengine", "gnome-shell",
    "plasmashell", "kwin", "kwin_wayland", "xfdesktop", "nautilus",
    "dolphin", "thunar", "pcmanfm", "niri", "sway", "hyprland", "i3",
    "waybar",
))

_WEB_VIDEO_TITLE_HINTS = (
    "youtube", "bilibili", "哔哩哔哩", "netflix", "twitch", "爱奇艺",
    "iqiyi", "腾讯视频", "优酷", "芒果tv", "抖音", "douyin", "tiktok",
    "斗鱼", "虎牙", "vimeo", "prime video", "disney+", "动画疯",
    "acfun", "niconico", "bangumi",
)
_WEB_MUSIC_TITLE_HINTS = (
    "spotify", "网易云音乐", "qq音乐", "apple music", "youtube music",
    "soundcloud", "酷狗", "酷我", "bandcamp",
)
_WEB_CHAT_TITLE_HINTS = (
    "discord", "slack", "telegram web", "whatsapp web", "微信网页版",
    "飞书", "钉钉", "microsoft teams",
)
_WEB_READING_TITLE_HINTS = (
    ".pdf", "微信读书", "weread", "kindle", "起点中文", "晋江",
    "arxiv", "知乎", "wikipedia", "维基百科",
)
_MAIL_PROCESSES = frozenset((
    "outlook", "olk", "hxoutlook", "thunderbird", "foxmail",
    "mailspring", "mailbird", "spark", "emclient", "mail",
    "applemail", "geary", "evolution", "kmail", "claws-mail",
))
_WEB_MAIL_TITLE_HINTS = (
    "gmail", "outlook", "hotmail", "qq邮箱", "163邮箱", "126邮箱",
    "网易邮箱", "阿里邮箱", "protonmail", "proton mail", "fastmail",
    "icloud mail", "yahoo mail", "webmail", "foxmail",
)
_GENERIC_PRODUCT_NAMES = frozenset((
    "microsoft® windows® operating system",
    "microsoft windows operating system",
    "windows operating system",
    "microsoft® windows®",
    "operating system",
))
_CURATED_APP_NAMES = {
    "code": "Visual Studio Code",
    "code-insiders": "Visual Studio Code Insiders",
    "cursor": "Cursor",
    "windsurf": "Windsurf",
    "antigravity": "Antigravity",
    "zed": "Zed",
    "pycharm": "PyCharm",
    "pycharm64": "PyCharm",
    "idea": "IntelliJ IDEA",
    "idea64": "IntelliJ IDEA",
    "webstorm": "WebStorm",
    "webstorm64": "WebStorm",
    "clion": "CLion",
    "clion64": "CLion",
    "goland": "GoLand",
    "goland64": "GoLand",
    "rider": "Rider",
    "rider64": "Rider",
    "devenv": "Visual Studio",
    "windowsterminal": "Windows Terminal",
    "wt": "Windows Terminal",
    "powershell": "PowerShell",
    "pwsh": "PowerShell",
    "cmd": "命令提示符",
    "chrome": "Google Chrome",
    "google-chrome": "Google Chrome",
    "msedge": "Microsoft Edge",
    "edge": "Microsoft Edge",
    "firefox": "Mozilla Firefox",
    "brave": "Brave",
    "opera": "Opera",
    "vivaldi": "Vivaldi",
    "arc": "Arc",
    "safari": "Safari",
    "qq": "QQ",
    "qqnt": "QQ",
    "tim": "TIM",
    "wechat": "微信",
    "weixin": "微信",
    "telegram": "Telegram",
    "telegram-desktop": "Telegram",
    "discord": "Discord",
    "slack": "Slack",
    "feishu": "飞书",
    "lark": "飞书",
    "dingtalk": "钉钉",
    "teams": "Microsoft Teams",
    "ms-teams": "Microsoft Teams",
    "cloudmusic": "网易云音乐",
    "neteasecloudmusic": "网易云音乐",
    "qqmusic": "QQ音乐",
    "kugou": "酷狗音乐",
    "kuwo": "酷我音乐",
    "spotify": "Spotify",
    "yesplaymusic": "YesPlayMusic",
    "lx-music-desktop": "洛雪音乐",
    "foobar2000": "foobar2000",
    "musicbee": "MusicBee",
    "applemusic": "Apple Music",
    "bilibili": "哔哩哔哩",
    "potplayer": "PotPlayer",
    "potplayermini": "PotPlayer",
    "potplayermini64": "PotPlayer",
    "vlc": "VLC",
    "mpv": "mpv",
    "iina": "IINA",
    "obs64": "OBS Studio",
    "obs": "OBS Studio",
    "steam": "Steam",
    "genshinimpact": "原神",
    "yuanshen": "原神",
    "starrail": "崩坏：星穹铁道",
    "zenlesszonezero": "绝区零",
    "obsidian": "Obsidian",
    "sumatrapdf": "SumatraPDF",
    "winword": "Microsoft Word",
    "excel": "Microsoft Excel",
    "powerpnt": "Microsoft PowerPoint",
    "onenote": "OneNote",
    "outlook": "Outlook",
    "olk": "Outlook",
    "thunderbird": "Thunderbird",
    "foxmail": "Foxmail",
    "wps": "WPS Office",
    "wpsoffice": "WPS Office",
    "notion": "Notion",
    "notepad": "记事本",
    "notepad++": "Notepad++",
    "explorer": "文件资源管理器",
    "mstsc": "远程桌面连接",
    "gameviewer": "网易UU远程",
    "wallpaper32": "Wallpaper Engine",
    "wallpaper64": "Wallpaper Engine",
}

_APP_NAME_CACHE_LOCK = threading.Lock()
_APP_NAME_CACHE: dict[tuple[str, int], str | None] = {}

_WIN_POWER_MONITOR_LOCK = threading.Lock()
_WIN_POWER_MONITOR = None


def _reset_presence_state():
    """Clear in-memory telemetry caches (primarily for deterministic tests)."""
    with _APP_NAME_CACHE_LOCK:
        _APP_NAME_CACHE.clear()


def _strip_zero_width(text: str) -> str:
    return _ZERO_WIDTH_RE.sub("", text)


def _normalize_process_stem(process_name: str) -> str:
    raw = _strip_zero_width(process_name or "").strip()
    if not raw:
        return ""
    base = raw.replace("\\", "/").rsplit("/", 1)[-1].strip().lower()
    for suffix in (".exe", ".app", ".bin"):
        if base.endswith(suffix) and len(base) > len(suffix):
            base = base[:-len(suffix)]
            break
    return base


def normalize_presence_privacy_mode(value: object) -> str:
    """Validate ``presence_privacy_mode`` with safe default ``"strict"``."""
    if isinstance(value, str):
        cleaned = value.strip().lower()
        if cleaned in ALLOWED_PRESENCE_PRIVACY_MODES:
            return cleaned
    return DEFAULT_PRESENCE_PRIVACY_MODE


def normalize_presence_privacy_allowlist(value: object) -> tuple[str, ...]:
    """Normalize custom allowlist tokens (process stems or title keywords)."""
    if isinstance(value, str):
        raw_items = [part for part in re.split(r"[,;\n]+", value) if part.strip()]
    elif isinstance(value, (list, tuple, set, frozenset)):
        raw_items = list(value)
    else:
        return ()
    normalized: list[str] = []
    seen: set[str] = set()
    for item in raw_items:
        if not isinstance(item, str):
            continue
        cleaned = _strip_zero_width(item).strip().lower()
        for suffix in (".exe", ".app", ".bin"):
            if cleaned.endswith(suffix) and len(cleaned) > len(suffix):
                cleaned = cleaned[:-len(suffix)]
                break
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            normalized.append(cleaned)
    return tuple(normalized)


def _matches_privacy_allowlist(proc_stem: str, title_lower: str, allowlist: tuple[str, ...]) -> bool:
    if not allowlist:
        return False
    for entry in allowlist:
        if proc_stem and (proc_stem == entry or (len(entry) >= 2 and entry in proc_stem)):
            return True
        if title_lower and entry in title_lower:
            return True
    return False


def _has_privacy_marker(
    proc_stem: str,
    title_lower: str,
    *,
    privacy_mode: str = DEFAULT_PRESENCE_PRIVACY_MODE,
    allowlist: tuple[str, ...] = (),
) -> bool:
    mode = normalize_presence_privacy_mode(privacy_mode)
    if mode == "off":
        return False
    if _matches_privacy_allowlist(proc_stem, title_lower, allowlist):
        return False
    if mode == "credentials_only":
        proc_exact = _CREDENTIAL_PROCESS_EXACT
        proc_subs = _CREDENTIAL_PROCESS_SUBSTRINGS
        title_subs = _CREDENTIAL_TITLE_SUBSTRINGS
    else:
        proc_exact = _PRIVATE_PROCESS_EXACT
        proc_subs = _PRIVATE_PROCESS_SUBSTRINGS
        title_subs = _PRIVATE_TITLE_SUBSTRINGS
    if proc_stem:
        if proc_stem in proc_exact:
            return True
        if any(token in proc_stem for token in proc_subs):
            return True
    if title_lower:
        if any(token in title_lower for token in title_subs):
            return True
        if _OTP_WORD_RE.search(title_lower) or _DOTENV_RE.search(title_lower):
            return True
    return False


def _is_chat_or_mail(process_name: str, window_title: str, app_category: str = "") -> bool:
    if app_category == "chat":
        return True
    proc_stem = _normalize_process_stem(process_name if isinstance(process_name, str) else "")
    title_lower = _strip_zero_width(window_title).strip().lower() if isinstance(window_title, str) else ""
    if proc_stem and (proc_stem in _CHAT_PROCESSES or proc_stem in _MAIL_PROCESSES):
        return True
    if title_lower:
        if any(hint in title_lower for hint in _WEB_CHAT_TITLE_HINTS):
            return True
        if any(hint in title_lower for hint in _WEB_MAIL_TITLE_HINTS):
            return True
    return False


def _is_high_entropy_token(token: str) -> bool:
    if len(token) < 28:
        return False
    if all(ch in "0123456789abcdefABCDEF" for ch in token):
        return True
    has_digit = any(ch.isdigit() for ch in token)
    has_upper = any("A" <= ch <= "Z" for ch in token)
    has_lower = any("a" <= ch <= "z" for ch in token)
    has_sym = any(ch in "_+/=-" for ch in token)
    return (has_digit and (has_upper or has_lower)) or (has_upper and has_lower and has_sym)


def _clamp_text(text: str, limit: int = MAX_TELEMETRY_TEXT_CHARS) -> str:
    if len(text) <= limit:
        return text
    if limit <= 1:
        return "…"
    return text[: limit - 1].rstrip() + "…"


def scrub_telemetry_text(
    value: object,
    *,
    is_window_title: bool = False,
    limit: int = MAX_TELEMETRY_TEXT_CHARS,
    privacy_mode: str = DEFAULT_PRESENCE_PRIVACY_MODE,
    allowlist: tuple[str, ...] = (),
) -> str | None:
    """Scrub sensitive patterns according to ``privacy_mode`` and clamp text length."""
    if not isinstance(value, str):
        return None
    text = _strip_zero_width(value).strip()
    if not text:
        return None
    mode = normalize_presence_privacy_mode(privacy_mode)
    if mode != "off":
        if _has_privacy_marker("", text.lower(), privacy_mode=mode, allowlist=allowlist):
            return None
        text = _JWT_RE.sub(" ", text)
        text = _KEY_KV_RE.sub(" ", text)
        text = _KEY_PREFIX_RE.sub(" ", text)
        text = _LONG_TOKEN_RE.sub(lambda m: " " if _is_high_entropy_token(m.group(0)) else m.group(0), text)
        if mode == "strict":
            text = _URL_RE.sub(" ", text)
            text = _EMAIL_RE.sub(" ", text)
            text = _WIN_PATH_RE.sub(" ", text)
            text = _POSIX_PATH_RE.sub(" ", text)
            text = _IPV4_RE.sub(" ", text)
            text = _IPV6_RE.sub(" ", text)
            text = _QUERY_RE.sub(" ", text)
            text = _CARD_OR_PHONE_RE.sub(" ", text)
    text = " ".join(text.split())
    if is_window_title and text:
        for _ in range(3):
            updated = _REDUNDANT_TITLE_SUFFIX_RE.sub("", text).strip()
            updated = _EDGE_MORE_PAGES_RE.sub("", updated).strip()
            updated = updated.strip(" -–—|:/\\")
            if updated == text:
                break
            text = updated
    text = " ".join(text.split()).strip(" -–—|:")
    if not text:
        return None
    if mode != "off" and _has_privacy_marker("", text.lower(), privacy_mode=mode, allowlist=allowlist):
        return None
    return _clamp_text(text, limit)


def _resolve_friendly_app_name(
    process_name: str,
    *,
    file_description: str = "",
    product_name: str = "",
) -> str | None:
    """Resolve user-friendly app name: FileDescription -> ProductName -> curated map -> stem."""
    raw_proc = _strip_zero_width(process_name or "").strip()
    proc_stem = _normalize_process_stem(raw_proc)
    base_lower = raw_proc.replace("\\", "/").rsplit("/", 1)[-1].strip().lower()

    desc = " ".join(_strip_zero_width(file_description or "").split()).strip()
    if desc:
        desc_lower = desc.lower()
        if (
            desc_lower != base_lower
            and desc_lower != f"{proc_stem}.exe"
            and desc_lower not in _GENERIC_PRODUCT_NAMES
        ):
            return scrub_telemetry_text(desc, limit=MAX_TELEMETRY_TEXT_CHARS)

    prod = " ".join(_strip_zero_width(product_name or "").split()).strip()
    if prod:
        prod_lower = prod.lower()
        if (
            prod_lower not in _GENERIC_PRODUCT_NAMES
            and prod_lower != base_lower
            and prod_lower != f"{proc_stem}.exe"
        ):
            return scrub_telemetry_text(prod, limit=MAX_TELEMETRY_TEXT_CHARS)

    if proc_stem and proc_stem in _CURATED_APP_NAMES:
        return _CURATED_APP_NAMES[proc_stem]
    if proc_stem:
        return scrub_telemetry_text(proc_stem, limit=MAX_TELEMETRY_TEXT_CHARS)
    return None


def _friendly_source_app(source_id: str) -> str | None:
    """Normalize an SMTC SourceAppUserModelId or process name to a short friendly name."""
    raw = _strip_zero_width(source_id or "").strip()
    if not raw:
        return None
    # Strip trailing !AppId and _publisherHash on UWP AUMIDs
    head = raw.split("!", 1)[0]
    if "_" in head and "." in head:
        head = head.rsplit("_", 1)[0]
    stem = _normalize_process_stem(head)
    if stem in _CURATED_APP_NAMES:
        return _CURATED_APP_NAMES[stem]
    # Check suffix segment after last dot (e.g. SpotifyAB.SpotifyMusic -> spotifymusic)
    if "." in head:
        tail = head.rsplit(".", 1)[-1].strip()
        tail_lower = tail.lower()
        if tail_lower in _CURATED_APP_NAMES:
            return _CURATED_APP_NAMES[tail_lower]
        for key, label in (
            ("spotify", "Spotify"),
            ("edge", "Microsoft Edge"),
            ("chrome", "Google Chrome"),
            ("firefox", "Mozilla Firefox"),
            ("cloudmusic", "网易云音乐"),
            ("qqmusic", "QQ音乐"),
            ("bilibili", "哔哩哔哩"),
            ("applemusic", "Apple Music"),
            ("zunemusic", "Media Player"),
            ("zunevideo", "Movies & TV"),
            ("mediaplayer", "Media Player"),
            ("potplayer", "PotPlayer"),
            ("vlc", "VLC"),
        ):
            if key in head.lower():
                return label
        return scrub_telemetry_text(tail, limit=MAX_TELEMETRY_TEXT_CHARS)
    # Pure hex AUMID hash (e.g., Firefox 308046B0AF4A39CB) -> avoid leaking raw hex ID
    if len(head) >= 12 and all(ch in "0123456789abcdefABCDEF" for ch in head):
        return None
    # Preserve already-friendly display names (no path separators, !, or binary extension)
    lower_head = head.lower()
    if (
        "/" not in head
        and "\\" not in head
        and "!" not in raw
        and not lower_head.endswith((".exe", ".app", ".bin"))
    ):
        return scrub_telemetry_text(head, limit=MAX_TELEMETRY_TEXT_CHARS)
    return _resolve_friendly_app_name(head)


def _sanitize_media_info(
    raw_media: object,
    *,
    foreground_private: bool = False,
    privacy_mode: str = DEFAULT_PRESENCE_PRIVACY_MODE,
    allowlist: tuple[str, ...] = (),
) -> dict | None:
    if foreground_private or not isinstance(raw_media, dict):
        return None
    mode = normalize_presence_privacy_mode(privacy_mode)
    raw_source = raw_media.get("source_app") if isinstance(raw_media.get("source_app"), str) else ""
    raw_title = raw_media.get("title") if isinstance(raw_media.get("title"), str) else ""
    raw_artist = raw_media.get("artist") if isinstance(raw_media.get("artist"), str) else ""

    source_stem = _normalize_process_stem(raw_source)
    if mode != "off":
        for text_val in (raw_source, raw_title, raw_artist):
            if text_val and _has_privacy_marker(
                source_stem,
                _strip_zero_width(text_val).lower(),
                privacy_mode=mode,
                allowlist=allowlist,
            ):
                return None

    status = raw_media.get("status", "unknown")
    if type(status) is not str or status not in ALLOWED_MEDIA_STATUSES:
        status = "unknown"

    title = scrub_telemetry_text(
        raw_title, is_window_title=False, limit=MAX_TELEMETRY_TEXT_CHARS,
        privacy_mode=mode, allowlist=allowlist,
    )
    artist = scrub_telemetry_text(
        raw_artist, is_window_title=False, limit=MAX_TELEMETRY_TEXT_CHARS,
        privacy_mode=mode, allowlist=allowlist,
    )
    source_app = _friendly_source_app(raw_source) if raw_source else None

    if status == "unknown" and title is None and artist is None and source_app is None:
        return None
    return {
        "status": status,
        "title": title,
        "artist": artist,
        "source_app": source_app,
    }


def _sanitize_power_info(raw_power: object) -> dict | None:
    if not isinstance(raw_power, dict):
        return None
    has_battery = raw_power.get("has_battery")
    if type(has_battery) is not bool:
        return None
    on_ac = raw_power.get("on_ac")
    on_ac = on_ac if type(on_ac) is bool else None
    pct = raw_power.get("battery_percent")
    battery_percent = pct if (type(pct) is int and 0 <= pct <= 100) else None
    charging = raw_power.get("charging")
    charging = charging if type(charging) is bool else None
    saver = raw_power.get("battery_saver")
    battery_saver = saver if type(saver) is bool else None
    return {
        "has_battery": has_battery,
        "on_ac": on_ac,
        "battery_percent": battery_percent,
        "charging": charging,
        "battery_saver": battery_saver,
    }


def classify_foreground(
    process_name: str,
    window_title: str,
    *,
    privacy_mode: str = DEFAULT_PRESENCE_PRIVACY_MODE,
    allowlist: tuple[str, ...] = (),
) -> tuple[str, bool]:
    """Map process name and window title to a coarse category without retaining raw strings."""
    proc_stem = _normalize_process_stem(process_name if isinstance(process_name, str) else "")
    title_lower = (_strip_zero_width(window_title).strip().lower() if isinstance(window_title, str) else "")

    # Privacy check runs first according to configured privacy_mode & allowlist.
    if _has_privacy_marker(proc_stem, title_lower, privacy_mode=privacy_mode, allowlist=allowlist):
        return ("private", True)

    if not proc_stem and not title_lower:
        return ("unknown", False)

    if proc_stem:
        if proc_stem in _CHAT_PROCESSES:
            return ("chat", False)
        if proc_stem in _CODING_PROCESSES:
            return ("coding", False)
        if proc_stem in _VIDEO_PROCESSES:
            return ("video", False)
        if proc_stem in _MUSIC_PROCESSES:
            return ("music", False)
        if proc_stem in _GAME_PROCESSES or proc_stem.endswith("-win64-shipping"):
            return ("game", False)
        if proc_stem in _READING_PROCESSES:
            return ("reading", False)
        if proc_stem in _OFFICE_PROCESSES:
            return ("office", False)
        if proc_stem in _BROWSER_PROCESSES:
            if any(hint in title_lower for hint in _WEB_MUSIC_TITLE_HINTS):
                return ("music", False)
            if any(hint in title_lower for hint in _WEB_VIDEO_TITLE_HINTS):
                return ("video", False)
            if any(hint in title_lower for hint in _WEB_CHAT_TITLE_HINTS):
                return ("chat", False)
            if any(hint in title_lower for hint in _WEB_READING_TITLE_HINTS):
                return ("reading", False)
            return ("browser", False)
        if proc_stem == "applicationframehost":
            if any(hint in title_lower for hint in ("电影", "视频", "movies", "media player", "video")):
                return ("video", False)
            if any(hint in title_lower for hint in ("音乐", "groove", "music")):
                return ("music", False)
            return ("system", False)
        if proc_stem in _SYSTEM_PROCESSES:
            return ("system", False)

    # Fallback title hints when process name is unavailable or unrecognized.
    if title_lower:
        if any(hint in title_lower for hint in ("visual studio code", "pycharm", "intellij", "webstorm", "xcode")):
            return ("coding", False)
        if any(hint in title_lower for hint in _WEB_MUSIC_TITLE_HINTS):
            return ("music", False)
        if any(hint in title_lower for hint in _WEB_VIDEO_TITLE_HINTS + ("potplayer", "vlc media player")):
            return ("video", False)
        if any(hint in title_lower for hint in ("wechat", "微信", "telegram", "discord", "slack", "飞书", "钉钉")):
            return ("chat", False)
        if any(hint in title_lower for hint in _WEB_READING_TITLE_HINTS + ("obsidian", "sumatrapdf")):
            return ("reading", False)
        if any(hint in title_lower for hint in ("google chrome", "microsoft edge", "mozilla firefox", "safari")):
            return ("browser", False)
        if any(hint in title_lower for hint in ("microsoft word", "microsoft excel", "powerpoint", "wps", "notion")):
            return ("office", False)

    return ("other", False)


def classify_presence(
    *,
    locked: bool,
    display_power: str,
    idle_seconds: int | None,
    app_category: str,
    privacy_redacted: bool,
    media_active: bool,
) -> str:
    """Classify desktop presence from normalized OS signals using deterministic priority rules."""
    if locked:
        return "locked"
    if display_power == "off":
        return "screen_off"
    if idle_seconds is None or isinstance(idle_seconds, bool):
        return "unknown"
    seconds = max(0, int(idle_seconds))
    if seconds < 180:
        return "active"
    effective_category = "private" if privacy_redacted else app_category
    if seconds < 1800 and (
        media_active
        or effective_category in ("video", "music")
    ):
        return "watching_media"
    if seconds < 900:
        return "idle"
    return "afk"


def _resolve_backend(config):
    backend = config.get("backend", "auto")
    wayland = sys.platform == "linux" and bool(os.environ.get("WAYLAND_DISPLAY"))
    if backend == "auto":
        # niri supports grim's screencopy protocol. It captures directly without
        # opening a picker or replacing the desktop clipboard.
        niri = bool(os.environ.get("NIRI_SOCKET")) or "niri" in os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
        backend = "grim" if wayland and niri else "portal" if wayland else "pillow"
    return backend, wayland


async def portal_image():
    """Use the desktop's own consent dialog on GNOME/KDE Wayland."""
    from dbus_next.aio import MessageBus
    from dbus_next import Variant
    bus = await MessageBus().connect()
    handle = "companion_" + uuid4().hex
    sender = bus.unique_name.lstrip(":").replace(".", "_")
    expected = "/org/freedesktop/portal/desktop/request/" + sender + "/" + handle
    future = asyncio.get_running_loop().create_future()

    def response(message):
        if (message.path == expected and message.interface == "org.freedesktop.portal.Request"
                and message.member == "Response" and not future.done()):
            code, result = message.body
            if code != 0 or "uri" not in result:
                future.set_exception(ValueError("desktop screenshot consent was not granted"))
            else:
                future.set_result(result["uri"].value)

    bus.add_message_handler(response)
    try:
        # Subscribe before requesting: an immediate response must not be lost.
        from dbus_next import Message
        await bus.call(Message(destination="org.freedesktop.DBus", path="/org/freedesktop/DBus",
            interface="org.freedesktop.DBus", member="AddMatch", signature="s",
            body=["type='signal',interface='org.freedesktop.portal.Request',member='Response',path='" + expected + "'"]))
        tree = await bus.introspect("org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop")
        proxy = bus.get_proxy_object("org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop", tree)
        method = proxy.get_interface("org.freedesktop.portal.Screenshot")
        actual = await method.call_screenshot("", {"handle_token": Variant("s", handle),
                                                   "interactive": Variant("b", False)})
        if actual != expected:
            raise ValueError("desktop screenshot portal returned an unexpected handle")
        uri = urlsplit(await asyncio.wait_for(future, 12))
        if uri.scheme != "file" or uri.netloc not in ("", "localhost"):
            raise ValueError("desktop screenshot portal returned an invalid file")
        from PIL import Image
        with Image.open(unquote(uri.path)) as image:
            return image.copy()
    finally:
        bus.remove_message_handler(response)
        bus.disconnect()


def capture_desktop(config):
    from PIL import Image, ImageGrab
    backend, wayland = _resolve_backend(config)
    if backend == "portal":
        image = asyncio.run(portal_image())
    elif backend == "grim":
        # A fixed executable and fixed arguments; the HTTP caller cannot issue commands.
        result = subprocess.run(["grim", "-"], check=True, capture_output=True, timeout=12)
        with Image.open(io.BytesIO(result.stdout)) as opened:
            image = opened.copy()
    elif backend == "pillow":
        if wayland:
            raise ValueError("select the desktop portal or grim for Wayland")
        image = ImageGrab.grab(all_screens=config.get("all_screens", False))
    else:
        raise ValueError("unknown screenshot backend")
    image = image.convert("RGB")
    image.thumbnail((2048, 2048))
    body = io.BytesIO()
    image.save(body, format="JPEG", quality=80, optimize=True)
    content = body.getvalue()
    if not 0 < len(content) <= MAX_BYTES:
        raise ValueError("screenshot size is invalid")
    return content


class _WindowsDisplayPowerMonitor:
    """Message-only window listening for GUID_CONSOLE_DISPLAY_STATE on Windows."""

    def __init__(self):
        self._lock = threading.Lock()
        self._state = "unknown"
        self._ready = threading.Event()
        self._waited_once = False
        self._closed = False
        self._hwnd = None
        self._thread = None
        self._wndproc_ref = None
        self._user32 = None

    def start(self):
        with self._lock:
            if self._closed or self._thread is not None:
                return
            self._thread = threading.Thread(
                target=self._run, name="companion-win-display-power", daemon=True,
            )
            self._thread.start()

    def get_state(self) -> str:
        self.start()
        should_wait = False
        with self._lock:
            if not self._waited_once:
                self._waited_once = True
                should_wait = True
        if should_wait:
            self._ready.wait(timeout=0.5)
        with self._lock:
            return self._state

    def close(self):
        with self._lock:
            if self._closed:
                return
            self._closed = True
            hwnd = self._hwnd
            user32 = self._user32
            thread = self._thread
        if hwnd and user32 is not None:
            try:
                user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
            except Exception:
                pass
        if thread is not None and thread.is_alive():
            thread.join(timeout=1.0)

    def _run(self):
        from ctypes import wintypes

        WM_DESTROY = 0x0002
        WM_CLOSE = 0x0010
        WM_POWERBROADCAST = 0x0218
        PBT_POWERSETTINGCHANGE = 0x8013
        DEVICE_NOTIFY_WINDOW_HANDLE = 0x00000000
        HWND_MESSAGE = ctypes.c_void_p(-3)

        LRESULT = ctypes.c_ssize_t
        WPARAM = ctypes.c_size_t
        LPARAM = ctypes.c_ssize_t
        WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, WPARAM, LPARAM)

        class _GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", wintypes.DWORD),
                ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        class _WNDCLASSW(ctypes.Structure):
            _fields_ = [
                ("style", wintypes.UINT),
                ("lpfnWndProc", WNDPROC),
                ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int),
                ("hInstance", wintypes.HINSTANCE),
                ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HANDLE),
                ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR),
                ("lpszClassName", wintypes.LPCWSTR),
            ]

        class _POWERBROADCAST_SETTING(ctypes.Structure):
            _fields_ = [
                ("PowerSetting", _GUID),
                ("DataLength", wintypes.DWORD),
                ("Data", wintypes.DWORD),
            ]

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, WPARAM, LPARAM]
        user32.DefWindowProcW.restype = LRESULT
        user32.RegisterClassW.argtypes = [ctypes.POINTER(_WNDCLASSW)]
        user32.RegisterClassW.restype = wintypes.ATOM
        user32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
        user32.UnregisterClassW.restype = wintypes.BOOL
        user32.CreateWindowExW.argtypes = [
            wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
        ]
        user32.CreateWindowExW.restype = wintypes.HWND
        user32.DestroyWindow.argtypes = [wintypes.HWND]
        user32.DestroyWindow.restype = wintypes.BOOL
        user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, WPARAM, LPARAM]
        user32.PostMessageW.restype = wintypes.BOOL
        user32.PostQuitMessage.argtypes = [ctypes.c_int]
        user32.PostQuitMessage.restype = None
        user32.GetMessageW.argtypes = [
            ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT,
        ]
        user32.GetMessageW.restype = wintypes.BOOL
        user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
        user32.TranslateMessage.restype = wintypes.BOOL
        user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
        user32.DispatchMessageW.restype = LRESULT
        user32.RegisterPowerSettingNotification.argtypes = [
            wintypes.HANDLE, ctypes.POINTER(_GUID), wintypes.DWORD,
        ]
        user32.RegisterPowerSettingNotification.restype = wintypes.HANDLE
        user32.UnregisterPowerSettingNotification.argtypes = [wintypes.HANDLE]
        user32.UnregisterPowerSettingNotification.restype = wintypes.BOOL
        kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        kernel32.GetModuleHandleW.restype = wintypes.HMODULE

        # GUID_CONSOLE_DISPLAY_STATE {6FE69556-704A-47A0-8F24-C28D936FDA47}
        guid_console = _GUID(
            0x6FE69556, 0x704A, 0x47A0,
            (ctypes.c_ubyte * 8)(0x8F, 0x24, 0xC2, 0x8D, 0x93, 0x6F, 0xDA, 0x47),
        )
        guid_console_bytes = bytes(guid_console)
        state_map = {0: "off", 1: "on", 2: "dim"}

        atom = 0
        hnotif = None
        hinst = None
        cls_name = f"CompanionDisplayPower_{os.getpid()}_{id(self)}"
        try:
            hinst = kernel32.GetModuleHandleW(None)

            @WNDPROC
            def wndproc(hwnd, msg, wparam, lparam):
                if msg == WM_POWERBROADCAST and wparam == PBT_POWERSETTINGCHANGE and lparam:
                    try:
                        setting = ctypes.cast(lparam, ctypes.POINTER(_POWERBROADCAST_SETTING)).contents
                        if bytes(setting.PowerSetting) == guid_console_bytes and setting.DataLength >= 4:
                            mapped = state_map.get(int(setting.Data), "unknown")
                            with self._lock:
                                self._state = mapped
                            self._ready.set()
                    except Exception:
                        pass
                    return 1
                if msg == WM_CLOSE:
                    user32.DestroyWindow(hwnd)
                    return 0
                if msg == WM_DESTROY:
                    user32.PostQuitMessage(0)
                    return 0
                return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

            self._wndproc_ref = wndproc
            wc = _WNDCLASSW()
            wc.lpfnWndProc = wndproc
            wc.hInstance = hinst
            wc.lpszClassName = cls_name
            atom = user32.RegisterClassW(ctypes.byref(wc))
            if not atom:
                self._ready.set()
                return
            hwnd = user32.CreateWindowExW(
                0, cls_name, "", 0, 0, 0, 0, 0, HWND_MESSAGE, None, hinst, None,
            )
            if not hwnd:
                self._ready.set()
                return
            with self._lock:
                self._hwnd = hwnd
                self._user32 = user32
            hnotif = user32.RegisterPowerSettingNotification(
                hwnd, ctypes.byref(guid_console), DEVICE_NOTIFY_WINDOW_HANDLE,
            )
            if not hnotif:
                self._ready.set()
                user32.DestroyWindow(hwnd)
                return
            if self._closed:
                user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
            msg = wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        except Exception:
            self._ready.set()
        finally:
            self._ready.set()
            if hnotif:
                try:
                    user32.UnregisterPowerSettingNotification(hnotif)
                except Exception:
                    pass
            with self._lock:
                self._hwnd = None
            if atom and hinst:
                try:
                    user32.UnregisterClassW(cls_name, hinst)
                except Exception:
                    pass


def _shutdown_windows_display_monitor():
    global _WIN_POWER_MONITOR
    with _WIN_POWER_MONITOR_LOCK:
        monitor = _WIN_POWER_MONITOR
        _WIN_POWER_MONITOR = None
    if monitor is not None:
        monitor.close()


def _probe_windows_display_power() -> str:
    global _WIN_POWER_MONITOR
    try:
        with _WIN_POWER_MONITOR_LOCK:
            if _WIN_POWER_MONITOR is None:
                _WIN_POWER_MONITOR = _WindowsDisplayPowerMonitor()
                atexit.register(_shutdown_windows_display_monitor)
            monitor = _WIN_POWER_MONITOR
        return monitor.get_state()
    except Exception:
        return "unknown"


def _tick_delta_seconds(now_tick: int, last_input_tick: int) -> int:
    elapsed_ms = (int(now_tick) - int(last_input_tick)) & 0xFFFFFFFF
    return min(MAX_IDLE_SECONDS, elapsed_ms // 1000)


def _probe_windows_idle_seconds() -> int | None:
    from ctypes import wintypes

    class _LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.GetLastInputInfo.argtypes = [ctypes.POINTER(_LASTINPUTINFO)]
    user32.GetLastInputInfo.restype = wintypes.BOOL
    kernel32.GetTickCount.argtypes = []
    kernel32.GetTickCount.restype = wintypes.DWORD

    info = _LASTINPUTINFO()
    info.cbSize = ctypes.sizeof(_LASTINPUTINFO)
    if not user32.GetLastInputInfo(ctypes.byref(info)):
        return None
    return _tick_delta_seconds(int(kernel32.GetTickCount()), int(info.dwTime))


def _probe_windows_locked() -> bool | None:
    from ctypes import wintypes

    # Match WTSINFOEXW layout on x86/x64 Windows: WTSINFOEX_LEVEL1_W has 8-byte alignment
    # because it contains LARGE_INTEGER fields, placing SessionId/SessionState/SessionFlags
    # starting at byte offset 8 after DWORD Level.
    class _WTSINFOEX_LEVEL1_W(ctypes.Structure):
        _fields_ = [
            ("SessionId", wintypes.DWORD),
            ("SessionState", wintypes.DWORD),
            ("SessionFlags", wintypes.LONG),
            ("WinStationName", wintypes.WCHAR * 33),
            ("UserName", wintypes.WCHAR * 21),
            ("DomainName", wintypes.WCHAR * 18),
            ("LogonTime", ctypes.c_int64),
            ("ConnectTime", ctypes.c_int64),
            ("DisconnectTime", ctypes.c_int64),
            ("LastInputTime", ctypes.c_int64),
            ("CurrentTime", ctypes.c_int64),
            ("IncomingBytes", wintypes.DWORD),
            ("OutgoingBytes", wintypes.DWORD),
            ("IncomingFrames", wintypes.DWORD),
            ("OutgoingFrames", wintypes.DWORD),
            ("IncomingCompressedBytes", wintypes.DWORD),
            ("OutgoingCompressedBytes", wintypes.DWORD),
        ]

    class _WTSINFOEXW(ctypes.Structure):
        _fields_ = [
            ("Level", wintypes.DWORD),
            ("Data", _WTSINFOEX_LEVEL1_W),
        ]

    wts_locked = None
    try:
        wtsapi32 = ctypes.WinDLL("wtsapi32", use_last_error=True)
        wtsapi32.WTSQuerySessionInformationW.argtypes = [
            wintypes.HANDLE, wintypes.DWORD, ctypes.c_int,
            ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.DWORD),
        ]
        wtsapi32.WTSQuerySessionInformationW.restype = wintypes.BOOL
        wtsapi32.WTSFreeMemory.argtypes = [ctypes.c_void_p]
        wtsapi32.WTSFreeMemory.restype = None

        buf = ctypes.c_void_p()
        returned = wintypes.DWORD(0)
        if wtsapi32.WTSQuerySessionInformationW(
            None, 0xFFFFFFFF, 25, ctypes.byref(buf), ctypes.byref(returned),
        ) and buf.value:
            try:
                if returned.value >= ctypes.sizeof(_WTSINFOEXW):
                    info = ctypes.cast(buf, ctypes.POINTER(_WTSINFOEXW)).contents
                    if info.Level == 1:
                        flags = int(info.Data.SessionFlags)
                        # On Windows 8+ (major > 6 or (major == 6 and minor >= 2)):
                        # WTS_SESSIONSTATE_LOCK = 0, WTS_SESSIONSTATE_UNLOCK = 1.
                        if flags == 0:
                            wts_locked = True
                        elif flags == 1:
                            wts_locked = False
            finally:
                wtsapi32.WTSFreeMemory(buf)
    except Exception:
        wts_locked = None

    desktop_locked = None
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.OpenInputDesktop.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        user32.OpenInputDesktop.restype = wintypes.HANDLE
        user32.CloseDesktop.argtypes = [wintypes.HANDLE]
        user32.CloseDesktop.restype = wintypes.BOOL
        user32.GetUserObjectInformationW.argtypes = [
            wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
            wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
        ]
        user32.GetUserObjectInformationW.restype = wintypes.BOOL

        hdesk = user32.OpenInputDesktop(0, False, 0x0100)
        if hdesk:
            try:
                name_buf = ctypes.create_unicode_buffer(128)
                needed = wintypes.DWORD(0)
                if user32.GetUserObjectInformationW(
                    hdesk, 2, name_buf, ctypes.sizeof(name_buf), ctypes.byref(needed),
                ):
                    desktop_locked = name_buf.value.strip().lower() == "winlogon"
                else:
                    desktop_locked = False
            finally:
                user32.CloseDesktop(hdesk)
        else:
            if ctypes.get_last_error() == 5:  # ERROR_ACCESS_DENIED (secure desktop / lock screen)
                desktop_locked = True
    except Exception:
        desktop_locked = None

    if wts_locked is True or desktop_locked is True:
        return True
    if wts_locked is False or desktop_locked is False:
        return False
    return None


def _apply_foreground_privacy(
    process_name: str,
    window_title: str,
    friendly_app_name: str | None = None,
    *,
    locked: bool = False,
    display_power: str = "on",
    share_app_name: bool = False,
    share_window_title: bool = False,
    privacy_mode: str = DEFAULT_PRESENCE_PRIVACY_MODE,
    allowlist: tuple[str, ...] = (),
) -> tuple[str, bool, str | None, str | None]:
    """Ordered privacy pipeline: privacy markers -> lock/screen-off -> chat/mail -> scrubbed title."""
    mode = normalize_presence_privacy_mode(privacy_mode)
    app_category, privacy_redacted = classify_foreground(
        process_name, window_title, privacy_mode=mode, allowlist=allowlist,
    )
    if privacy_redacted or app_category == "private":
        return ("private", True, None, None)

    proc_stem = _normalize_process_stem(process_name if isinstance(process_name, str) else "")
    title_lower = _strip_zero_width(window_title).lower() if isinstance(window_title, str) else ""
    if friendly_app_name and _has_privacy_marker(
        proc_stem,
        _strip_zero_width(friendly_app_name).lower(),
        privacy_mode=mode,
        allowlist=allowlist,
    ):
        return ("private", True, None, None)

    if locked or display_power == "off":
        return (app_category, False, None, None)

    resolved_name = None
    if share_app_name:
        if isinstance(friendly_app_name, str) and friendly_app_name.strip():
            resolved_name = scrub_telemetry_text(
                friendly_app_name, limit=MAX_TELEMETRY_TEXT_CHARS,
                privacy_mode=mode, allowlist=allowlist,
            )
        else:
            resolved_name = _resolve_friendly_app_name(process_name)

    if (
        mode == "strict"
        and not _matches_privacy_allowlist(proc_stem, title_lower, allowlist)
        and _is_chat_or_mail(process_name, window_title, app_category)
    ):
        return (app_category, False, resolved_name, None)

    cleaned_title = None
    if share_window_title:
        cleaned_title = scrub_telemetry_text(
            window_title, is_window_title=True, limit=MAX_TELEMETRY_TEXT_CHARS,
            privacy_mode=mode, allowlist=allowlist,
        )
    return (app_category, False, resolved_name, cleaned_title)


def _probe_windows_fullscreen_hint() -> bool:
    """Return True only for fullscreen D3D (3) or presentation mode (4), never QUNS_BUSY (2)."""
    try:
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        shell32.SHQueryUserNotificationState.argtypes = [ctypes.POINTER(ctypes.c_int)]
        shell32.SHQueryUserNotificationState.restype = ctypes.c_long
        state = ctypes.c_int(0)
        hr = shell32.SHQueryUserNotificationState(ctypes.byref(state))
        return hr == 0 and state.value in (3, 4)
    except Exception:
        return False


def _probe_windows_power() -> dict | None:
    """Read AC/battery/charging/saver status via kernel32.GetSystemPowerStatus (unsigned bytes)."""
    from ctypes import wintypes

    class _SYSTEM_POWER_STATUS(ctypes.Structure):
        _fields_ = [
            ("ACLineStatus", ctypes.c_ubyte),
            ("BatteryFlag", ctypes.c_ubyte),
            ("BatteryLifePercent", ctypes.c_ubyte),
            ("SystemStatusFlag", ctypes.c_ubyte),
            ("BatteryLifeTime", wintypes.DWORD),
            ("BatteryFullLifeTime", wintypes.DWORD),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetSystemPowerStatus.argtypes = [ctypes.POINTER(_SYSTEM_POWER_STATUS)]
    kernel32.GetSystemPowerStatus.restype = wintypes.BOOL

    status = _SYSTEM_POWER_STATUS()
    if not kernel32.GetSystemPowerStatus(ctypes.byref(status)):
        return None

    ac_raw = int(status.ACLineStatus)
    flag_raw = int(status.BatteryFlag)
    pct_raw = int(status.BatteryLifePercent)
    saver_raw = int(status.SystemStatusFlag)

    on_ac = True if ac_raw == 1 else (False if ac_raw == 0 else None)
    battery_saver = True if saver_raw == 1 else (False if saver_raw == 0 else None)

    if flag_raw == 128:  # 0x80: no system battery (desktop)
        has_battery = False
        battery_percent = None
        charging = None
    elif flag_raw == 255:  # 0xFF: unknown status
        if 0 <= pct_raw <= 100:
            has_battery = True
            battery_percent = pct_raw
            charging = None
        elif on_ac is not None or battery_saver is not None:
            has_battery = False
            battery_percent = None
            charging = None
        else:
            return None
    else:
        has_battery = True
        battery_percent = pct_raw if 0 <= pct_raw <= 100 else None
        charging = bool(flag_raw & 0x08)

    return {
        "has_battery": has_battery,
        "on_ac": on_ac,
        "battery_percent": battery_percent,
        "charging": charging,
        "battery_saver": battery_saver,
    }


def _windows_version_strings(exe_path: str) -> tuple[str, str]:
    """Read FileDescription and ProductName from a PE executable via version.dll."""
    from ctypes import wintypes

    if not exe_path:
        return ("", "")
    version = ctypes.WinDLL("version", use_last_error=True)
    version.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
    version.GetFileVersionInfoSizeW.restype = wintypes.DWORD
    version.GetFileVersionInfoW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
    ]
    version.GetFileVersionInfoW.restype = wintypes.BOOL
    version.VerQueryValueW.argtypes = [
        ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.UINT),
    ]
    version.VerQueryValueW.restype = wintypes.BOOL

    dummy = wintypes.DWORD(0)
    size = version.GetFileVersionInfoSizeW(exe_path, ctypes.byref(dummy))
    if not size or size > 4 * 1024 * 1024:
        return ("", "")
    buf = ctypes.create_string_buffer(size)
    if not version.GetFileVersionInfoW(exe_path, 0, size, buf):
        return ("", "")

    locales: list[tuple[int, int]] = []
    trans_ptr = ctypes.c_void_p()
    trans_len = wintypes.UINT(0)
    if version.VerQueryValueW(buf, r"\VarFileInfo\Translation", ctypes.byref(trans_ptr), ctypes.byref(trans_len)):
        if trans_ptr.value and trans_len.value >= 4:
            pair_count = min(trans_len.value // 4, 8)
            pairs = ctypes.cast(trans_ptr, ctypes.POINTER(wintypes.WORD * (pair_count * 2))).contents
            for idx in range(0, pair_count * 2, 2):
                locales.append((int(pairs[idx]), int(pairs[idx + 1])))
    for fallback in ((0x0409, 0x04B0), (0x0804, 0x04B0), (0x0409, 0x04E4)):
        if fallback not in locales:
            locales.append(fallback)

    def _query(field: str) -> str:
        for lang, codepage in locales:
            sub = f"\\StringFileInfo\\{lang:04x}{codepage:04x}\\{field}"
            val_ptr = ctypes.c_void_p()
            val_len = wintypes.UINT(0)
            if version.VerQueryValueW(buf, sub, ctypes.byref(val_ptr), ctypes.byref(val_len)):
                if val_ptr.value and val_len.value > 0:
                    text = ctypes.wstring_at(val_ptr.value).strip()
                    if text:
                        return text
        return ""

    return (_query("FileDescription"), _query("ProductName"))


def _windows_friendly_app_name(exe_path: str, process_name: str = "") -> str | None:
    """Resolve and cache a Windows executable's friendly name by (exe_path, mtime_ns)."""
    if exe_path:
        try:
            mtime_ns = os.stat(exe_path).st_mtime_ns
        except OSError:
            mtime_ns = 0
        cache_key = (exe_path.lower(), mtime_ns)
        with _APP_NAME_CACHE_LOCK:
            if cache_key in _APP_NAME_CACHE:
                return _APP_NAME_CACHE[cache_key]
        try:
            file_desc, prod_name = _windows_version_strings(exe_path)
        except Exception:
            file_desc, prod_name = ("", "")
        resolved = _resolve_friendly_app_name(
            process_name or os.path.basename(exe_path),
            file_description=file_desc,
            product_name=prod_name,
        )
        with _APP_NAME_CACHE_LOCK:
            if len(_APP_NAME_CACHE) >= 256:
                _APP_NAME_CACHE.pop(next(iter(_APP_NAME_CACHE)))
            _APP_NAME_CACHE[cache_key] = resolved
        return resolved
    return _resolve_friendly_app_name(process_name)


def _windows_process_image_path(kernel32, pid: int) -> str:
    from ctypes import wintypes

    if not pid:
        return ""
    hproc = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not hproc:
        return ""
    try:
        size = wintypes.DWORD(1024)
        path_buf = ctypes.create_unicode_buffer(size.value)
        if kernel32.QueryFullProcessImageNameW(hproc, 0, path_buf, ctypes.byref(size)):
            return path_buf.value
    finally:
        kernel32.CloseHandle(hproc)
    return ""


def _windows_uwp_child_pid(user32, hwnd, host_pid: int) -> int | None:
    """Resolve the real UWP CoreWindow process ID hosted inside ApplicationFrameHost.exe."""
    from ctypes import wintypes

    ENUM_PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, ctypes.c_ssize_t)
    user32.EnumChildWindows.argtypes = [wintypes.HWND, ENUM_PROC, ctypes.c_ssize_t]
    user32.EnumChildWindows.restype = wintypes.BOOL
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.restype = ctypes.c_int

    core_pid = None
    other_pid = None

    @ENUM_PROC
    def _callback(child_hwnd, _lparam):
        nonlocal core_pid, other_pid
        cpid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(child_hwnd, ctypes.byref(cpid))
        if cpid.value and cpid.value != host_pid:
            cls_buf = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(child_hwnd, cls_buf, len(cls_buf))
            if cls_buf.value == "Windows.UI.Core.CoreWindow":
                core_pid = int(cpid.value)
                return False
            if other_pid is None:
                other_pid = int(cpid.value)
        return True

    try:
        user32.EnumChildWindows(hwnd, _callback, 0)
    except Exception:
        return None
    return core_pid or other_pid


def _probe_windows_foreground(
    *,
    locked: bool = False,
    display_power: str = "on",
    share_app_name: bool = False,
    share_window_title: bool = False,
    privacy_mode: str = DEFAULT_PRESENCE_PRIVACY_MODE,
    allowlist: tuple[str, ...] = (),
) -> tuple[str, bool, str | None, str | None]:
    """Probe the Windows foreground window and immediately apply the ordered privacy pipeline."""
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.GetForegroundWindow.argtypes = []
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD),
    ]
    kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return ("unknown", False, None, None)

    title = ""
    length = user32.GetWindowTextLengthW(hwnd)
    if length > 0:
        capped = min(length, 512)
        title_buf = ctypes.create_unicode_buffer(capped + 1)
        user32.GetWindowTextW(hwnd, title_buf, len(title_buf))
        title = title_buf.value

    exe_path = ""
    process_name = ""
    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if pid.value:
        exe_path = _windows_process_image_path(kernel32, int(pid.value))
        process_name = os.path.basename(exe_path) if exe_path else ""
        if _normalize_process_stem(process_name) == "applicationframehost":
            child_pid = _windows_uwp_child_pid(user32, hwnd, int(pid.value))
            if child_pid:
                child_path = _windows_process_image_path(kernel32, child_pid)
                if child_path:
                    exe_path = child_path
                    process_name = os.path.basename(child_path)

    friendly_name = None
    if share_app_name and not locked and display_power != "off":
        friendly_name = _windows_friendly_app_name(exe_path, process_name)

    return _apply_foreground_privacy(
        process_name,
        title,
        friendly_name,
        locked=locked,
        display_power=display_power,
        share_app_name=share_app_name,
        share_window_title=share_window_title,
        privacy_mode=privacy_mode,
        allowlist=allowlist,
    )


_SESSION_EXE_RE = re.compile(r"([^\\/|:%]+?\.exe)", re.IGNORECASE)


def _win_com_guid(guid_text: str):
    from ctypes import wintypes

    class _COMGUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    clean = guid_text.strip("{}").replace("-", "")
    return _COMGUID(
        int(clean[0:8], 16),
        int(clean[8:12], 16),
        int(clean[12:16], 16),
        (ctypes.c_ubyte * 8)(*[int(clean[i : i + 2], 16) for i in range(16, 32, 2)]),
    )


def _win_com_vt(ptr, index: int, restype, *argtypes):
    vtable = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(vtable[index])


def _win_com_release(ptr):
    if ptr and getattr(ptr, "value", None):
        try:
            _win_com_vt(ptr, 2, ctypes.c_ulong)(ptr)
        except Exception:
            pass


def _probe_windows_wasapi_in_apartment() -> tuple[bool, str | None]:
    """Check active unmuted WASAPI render audio sessions with peak > 0.001 and unmuted master."""
    from ctypes import wintypes

    ole32 = ctypes.WinDLL("ole32", use_last_error=True)
    ole32.CoCreateInstance.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p),
    ]
    ole32.CoCreateInstance.restype = ctypes.c_long
    ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    ole32.CoTaskMemFree.restype = None

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD),
    ]
    kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    clsid_enum = _win_com_guid("{BCDE0395-E52F-467C-8E3D-C4579291692E}")
    iid_enum = _win_com_guid("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
    iid_ep_vol = _win_com_guid("{5CDF2C82-841E-4546-9722-0CF74078229A}")
    iid_mgr2 = _win_com_guid("{77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F}")
    iid_ctrl2 = _win_com_guid("{BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D}")
    iid_meter = _win_com_guid("{C02216F6-8C67-4B5B-9D00-D008E73E0064}")
    iid_vol = _win_com_guid("{87CE5498-68D6-44E5-9215-6DA47EF883D8}")

    enumerator = ctypes.c_void_p()
    device = ctypes.c_void_p()
    ep_vol = ctypes.c_void_p()
    mgr2 = ctypes.c_void_p()
    sess_enum = ctypes.c_void_p()
    try:
        if ole32.CoCreateInstance(
            ctypes.byref(clsid_enum), None, 23, ctypes.byref(iid_enum), ctypes.byref(enumerator),
        ) != 0 or not enumerator.value:
            return (False, None)

        # eRender = 0, eMultimedia = 1
        if _win_com_vt(
            enumerator, 4, ctypes.c_long, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p),
        )(enumerator, 0, 1, ctypes.byref(device)) != 0 or not device.value:
            return (False, None)

        # Master mute gate: muted endpoint never counts as active audible media.
        if _win_com_vt(
            device, 3, ctypes.c_long, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p),
        )(device, ctypes.byref(iid_ep_vol), 23, None, ctypes.byref(ep_vol)) == 0 and ep_vol.value:
            master_muted = wintypes.BOOL(0)
            if _win_com_vt(ep_vol, 15, ctypes.c_long, ctypes.POINTER(wintypes.BOOL))(
                ep_vol, ctypes.byref(master_muted),
            ) == 0 and master_muted.value:
                return (False, None)

        if _win_com_vt(
            device, 3, ctypes.c_long, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p),
        )(device, ctypes.byref(iid_mgr2), 23, None, ctypes.byref(mgr2)) != 0 or not mgr2.value:
            return (False, None)

        if _win_com_vt(mgr2, 5, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p))(
            mgr2, ctypes.byref(sess_enum),
        ) != 0 or not sess_enum.value:
            return (False, None)

        count = ctypes.c_int(0)
        if _win_com_vt(sess_enum, 3, ctypes.c_long, ctypes.POINTER(ctypes.c_int))(
            sess_enum, ctypes.byref(count),
        ) != 0 or count.value <= 0:
            return (False, None)

        best_peak = 0.0
        best_source = None
        for idx in range(min(int(count.value), 64)):
            ctrl = ctypes.c_void_p()
            vol = ctypes.c_void_p()
            meter = ctypes.c_void_p()
            ctrl2 = ctypes.c_void_p()
            try:
                if _win_com_vt(sess_enum, 4, ctypes.c_long, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p))(
                    sess_enum, idx, ctypes.byref(ctrl),
                ) != 0 or not ctrl.value:
                    continue

                state = ctypes.c_int(0)
                if _win_com_vt(ctrl, 3, ctypes.c_long, ctypes.POINTER(ctypes.c_int))(
                    ctrl, ctypes.byref(state),
                ) != 0 or state.value != 1:  # AudioSessionStateActive == 1
                    continue

                if _win_com_vt(ctrl, 0, ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(
                    ctrl, ctypes.byref(iid_vol), ctypes.byref(vol),
                ) == 0 and vol.value:
                    sess_muted = wintypes.BOOL(0)
                    if _win_com_vt(vol, 6, ctypes.c_long, ctypes.POINTER(wintypes.BOOL))(
                        vol, ctypes.byref(sess_muted),
                    ) == 0 and sess_muted.value:
                        continue

                peak = ctypes.c_float(0.0)
                if _win_com_vt(ctrl, 0, ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(
                    ctrl, ctypes.byref(iid_meter), ctypes.byref(meter),
                ) != 0 or not meter.value:
                    continue
                if _win_com_vt(meter, 3, ctypes.c_long, ctypes.POINTER(ctypes.c_float))(
                    meter, ctypes.byref(peak),
                ) != 0 or float(peak.value) <= 0.001:
                    continue

                source_candidate = None
                if _win_com_vt(ctrl, 0, ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(
                    ctrl, ctypes.byref(iid_ctrl2), ctypes.byref(ctrl2),
                ) == 0 and ctrl2.value:
                    # Skip Windows system notification sounds (S_OK == 0).
                    if _win_com_vt(ctrl2, 15, ctypes.c_long)(ctrl2) == 0:
                        continue
                    spid = wintypes.DWORD(0)
                    if _win_com_vt(ctrl2, 14, ctypes.c_long, ctypes.POINTER(wintypes.DWORD))(
                        ctrl2, ctypes.byref(spid),
                    ) == 0 and spid.value:
                        exe_path = _windows_process_image_path(kernel32, int(spid.value))
                        if exe_path:
                            source_candidate = _windows_friendly_app_name(exe_path) or os.path.basename(exe_path)
                    if not source_candidate:
                        sid_ptr = ctypes.c_void_p()
                        if _win_com_vt(ctrl2, 12, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p))(
                            ctrl2, ctypes.byref(sid_ptr),
                        ) == 0 and sid_ptr.value:
                            try:
                                sid_text = ctypes.wstring_at(sid_ptr.value)
                                match = _SESSION_EXE_RE.search(sid_text)
                                if match:
                                    source_candidate = match.group(1)
                            finally:
                                ole32.CoTaskMemFree(sid_ptr.value)

                if float(peak.value) > best_peak:
                    best_peak = float(peak.value)
                    best_source = source_candidate
            finally:
                _win_com_release(ctrl2)
                _win_com_release(meter)
                _win_com_release(vol)
                _win_com_release(ctrl)

        return (best_peak > 0.001, best_source)
    except Exception:
        return (False, None)
    finally:
        _win_com_release(sess_enum)
        _win_com_release(mgr2)
        _win_com_release(ep_vol)
        _win_com_release(device)
        _win_com_release(enumerator)


def _probe_windows_smtc_in_apartment(timeout: float = 0.45) -> dict | None:
    """Query WinRT GlobalSystemMediaTransportControlsSessionManager via combase.dll."""
    from ctypes import wintypes

    combase = ctypes.WinDLL("combase", use_last_error=True)
    combase.WindowsCreateString.argtypes = [wintypes.LPCWSTR, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p)]
    combase.WindowsCreateString.restype = ctypes.c_long
    combase.WindowsDeleteString.argtypes = [ctypes.c_void_p]
    combase.WindowsDeleteString.restype = ctypes.c_long
    combase.WindowsGetStringRawBuffer.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.UINT)]
    combase.WindowsGetStringRawBuffer.restype = wintypes.LPCWSTR
    combase.RoGetActivationFactory.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p),
    ]
    combase.RoGetActivationFactory.restype = ctypes.c_long

    iid_async_info = _win_com_guid("{00000036-0000-0000-C000-000000000046}")
    iid_statics = _win_com_guid("{2050C4EE-11A0-57DE-AED7-C97C70338245}")
    status_map = {4: "playing", 5: "paused", 3: "stopped", 0: "stopped"}

    def _hstr_read_delete(hstr: ctypes.c_void_p) -> str:
        if not hstr or not hstr.value:
            return ""
        try:
            length = wintypes.UINT(0)
            buf = combase.WindowsGetStringRawBuffer(hstr, ctypes.byref(length))
            return buf or ""
        finally:
            combase.WindowsDeleteString(hstr)

    def _await_op(op_ptr: ctypes.c_void_p, wait_limit: float) -> ctypes.c_void_p | None:
        if not op_ptr or not op_ptr.value:
            return None
        info = ctypes.c_void_p()
        if _win_com_vt(op_ptr, 0, ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(
            op_ptr, ctypes.byref(iid_async_info), ctypes.byref(info),
        ) != 0 or not info.value:
            return None
        try:
            deadline = time.monotonic() + wait_limit
            async_status = ctypes.c_int32(0)
            while time.monotonic() < deadline:
                if _win_com_vt(info, 7, ctypes.c_long, ctypes.POINTER(ctypes.c_int32))(
                    info, ctypes.byref(async_status),
                ) != 0:
                    return None
                if async_status.value != 0:  # 0 == Started
                    break
                time.sleep(0.005)
            if async_status.value != 1:  # 1 == Completed
                return None
            result_ptr = ctypes.c_void_p()
            if _win_com_vt(op_ptr, 8, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p))(
                op_ptr, ctypes.byref(result_ptr),
            ) == 0 and result_ptr.value:
                return result_ptr
            return None
        finally:
            try:
                _win_com_vt(info, 10, ctypes.c_long)(info)  # IAsyncInfo::Close
            except Exception:
                pass
            _win_com_release(info)

    def _session_status_code(sess_ptr: ctypes.c_void_p) -> int:
        pinfo = ctypes.c_void_p()
        if _win_com_vt(sess_ptr, 9, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p))(
            sess_ptr, ctypes.byref(pinfo),
        ) != 0 or not pinfo.value:
            return -1
        try:
            code = ctypes.c_int32(-1)
            if _win_com_vt(pinfo, 7, ctypes.c_long, ctypes.POINTER(ctypes.c_int32))(
                pinfo, ctypes.byref(code),
            ) == 0:
                return int(code.value)
            return -1
        finally:
            _win_com_release(pinfo)

    cls_name = "Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager"
    hstr_cls = ctypes.c_void_p()
    factory = ctypes.c_void_p()
    req_op = ctypes.c_void_p()
    mgr = None
    chosen = ctypes.c_void_p()
    sessions_vec = ctypes.c_void_p()
    props_op = ctypes.c_void_p()
    props = None
    try:
        if combase.WindowsCreateString(cls_name, len(cls_name), ctypes.byref(hstr_cls)) != 0:
            return None
        try:
            if combase.RoGetActivationFactory(
                hstr_cls, ctypes.byref(iid_statics), ctypes.byref(factory),
            ) != 0 or not factory.value:
                return None
        finally:
            combase.WindowsDeleteString(hstr_cls)

        if _win_com_vt(factory, 6, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p))(
            factory, ctypes.byref(req_op),
        ) != 0 or not req_op.value:
            return None
        mgr = _await_op(req_op, timeout)
        if not mgr or not mgr.value:
            return None

        _win_com_vt(mgr, 6, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p))(mgr, ctypes.byref(chosen))
        chosen_code = _session_status_code(chosen) if chosen.value else -1

        # Prefer an actively playing session if current session is empty or not playing.
        if chosen_code != 4:
            if _win_com_vt(mgr, 7, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p))(
                mgr, ctypes.byref(sessions_vec),
            ) == 0 and sessions_vec.value:
                vec_size = ctypes.c_uint32(0)
                if _win_com_vt(sessions_vec, 7, ctypes.c_long, ctypes.POINTER(ctypes.c_uint32))(
                    sessions_vec, ctypes.byref(vec_size),
                ) == 0:
                    for idx in range(min(int(vec_size.value), 16)):
                        cand = ctypes.c_void_p()
                        if _win_com_vt(
                            sessions_vec, 6, ctypes.c_long, ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p),
                        )(sessions_vec, idx, ctypes.byref(cand)) == 0 and cand.value:
                            cand_code = _session_status_code(cand)
                            if cand_code == 4:
                                _win_com_release(chosen)
                                chosen = cand
                                chosen_code = cand_code
                                break
                            _win_com_release(cand)

        if not chosen.value:
            return None

        hs_app = ctypes.c_void_p()
        source_app = ""
        if _win_com_vt(chosen, 6, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p))(
            chosen, ctypes.byref(hs_app),
        ) == 0:
            source_app = _hstr_read_delete(hs_app)

        title = ""
        artist = ""
        if _win_com_vt(chosen, 7, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p))(
            chosen, ctypes.byref(props_op),
        ) == 0 and props_op.value:
            props = _await_op(props_op, min(timeout, 0.35))
            if props and props.value:
                hs_title = ctypes.c_void_p()
                if _win_com_vt(props, 6, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p))(
                    props, ctypes.byref(hs_title),
                ) == 0:
                    title = _hstr_read_delete(hs_title)
                hs_artist = ctypes.c_void_p()
                if _win_com_vt(props, 9, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p))(
                    props, ctypes.byref(hs_artist),
                ) == 0:
                    artist = _hstr_read_delete(hs_artist)
                if not artist:
                    hs_album_artist = ctypes.c_void_p()
                    if _win_com_vt(props, 8, ctypes.c_long, ctypes.POINTER(ctypes.c_void_p))(
                        props, ctypes.byref(hs_album_artist),
                    ) == 0:
                        artist = _hstr_read_delete(hs_album_artist)

        return {
            "status": status_map.get(chosen_code, "unknown"),
            "title": title or None,
            "artist": artist or None,
            "source_app": source_app or None,
        }
    except Exception:
        return None
    finally:
        _win_com_release(props)
        _win_com_release(props_op)
        _win_com_release(sessions_vec)
        _win_com_release(chosen)
        _win_com_release(mgr)
        _win_com_release(req_op)
        _win_com_release(factory)


def _probe_windows_media_once() -> tuple[bool, dict | None]:
    combase = ctypes.WinDLL("combase", use_last_error=True)
    combase.RoInitialize.argtypes = [ctypes.c_int]
    combase.RoInitialize.restype = ctypes.c_long
    combase.RoUninitialize.argtypes = []
    combase.RoUninitialize.restype = None

    hr_init = combase.RoInitialize(1)  # RO_INIT_MULTITHREADED
    if (hr_init & 0xFFFFFFFF) == 0x80010106:  # RPC_E_CHANGED_MODE (caller is STA)
        box: list[tuple[bool, dict | None]] = []

        def _worker():
            box.append(_probe_windows_media_once())

        thread = threading.Thread(target=_worker, name="companion-win-media", daemon=True)
        thread.start()
        thread.join(timeout=1.5)
        return box[0] if box else (False, None)

    should_uninit = hr_init in (0, 1)
    try:
        wasapi_active, wasapi_source = _probe_windows_wasapi_in_apartment()
        smtc_media = _probe_windows_smtc_in_apartment()
    finally:
        if should_uninit:
            combase.RoUninitialize()

    fullscreen_hint = _probe_windows_fullscreen_hint()
    smtc_status = smtc_media.get("status") if isinstance(smtc_media, dict) else None
    media_active = bool(wasapi_active or (smtc_status == "playing") or fullscreen_hint)

    media_info = smtc_media
    if wasapi_active and smtc_status != "playing":
        if wasapi_source:
            media_info = {
                "status": "playing",
                "title": None,
                "artist": None,
                "source_app": wasapi_source,
            }
        elif media_info is None:
            media_info = {
                "status": "playing",
                "title": None,
                "artist": None,
                "source_app": None,
            }
    return (media_active, media_info)


def _probe_windows_media() -> tuple[bool, dict | None]:
    try:
        return _probe_windows_media_once()
    except Exception:
        return (_probe_windows_fullscreen_hint(), None)


def _probe_windows(
    *,
    share_app_name: bool = False,
    share_window_title: bool = False,
    share_media: bool = False,
    share_power: bool = True,
    privacy_mode: str = DEFAULT_PRESENCE_PRIVACY_MODE,
    allowlist: tuple[str, ...] = (),
) -> dict:
    gaps = []
    try:
        idle_seconds = _probe_windows_idle_seconds()
    except Exception:
        idle_seconds = None
    if idle_seconds is None:
        gaps.append("windows idle time unavailable")

    locked_result = _probe_windows_locked()
    if locked_result is None:
        locked = False
        gaps.append("windows lock state unavailable")
    else:
        locked = locked_result

    display_power = _probe_windows_display_power()
    if display_power == "unknown":
        gaps.append("windows display power unavailable")

    media_active, raw_media = _probe_windows_media()

    try:
        fg_kwargs = {
            "locked": locked,
            "display_power": display_power,
            "share_app_name": share_app_name,
            "share_window_title": share_window_title,
        }
        if privacy_mode != DEFAULT_PRESENCE_PRIVACY_MODE or allowlist:
            fg_kwargs["privacy_mode"] = privacy_mode
            fg_kwargs["allowlist"] = allowlist
        app_category, privacy_redacted, app_name, window_title = _probe_windows_foreground(**fg_kwargs)
    except Exception:
        app_category, privacy_redacted, app_name, window_title = ("unknown", False, None, None)
        gaps.append("windows foreground category unavailable")

    power = None
    if share_power:
        try:
            power = _probe_windows_power()
        except Exception:
            power = None
        if power is None:
            gaps.append("windows power status unavailable")

    return {
        "locked": locked,
        "idle_seconds": idle_seconds,
        "display_power": display_power,
        "app_category": app_category,
        "app_name": app_name,
        "window_title": window_title,
        "privacy_redacted": privacy_redacted,
        "media_active": media_active,
        "media": raw_media if share_media else None,
        "power": power,
        "gaps": gaps,
    }


def _probe_macos_idle_seconds() -> int | None:
    lib_path = "/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics"
    if not os.path.exists(lib_path):
        lib_path = find_library("CoreGraphics")
    if not lib_path:
        return None
    cg = ctypes.CDLL(lib_path)
    cg.CGEventSourceSecondsSinceLastEventType.argtypes = [ctypes.c_int32, ctypes.c_uint32]
    cg.CGEventSourceSecondsSinceLastEventType.restype = ctypes.c_double
    # kCGEventSourceStateCombinedSessionState = 1, kCGAnyInputEventType = 0xFFFFFFFF
    seconds = float(cg.CGEventSourceSecondsSinceLastEventType(1, 0xFFFFFFFF))
    if not math.isfinite(seconds) or seconds < 0:
        return None
    return min(MAX_IDLE_SECONDS, int(seconds))


def _probe_macos_display_power() -> str:
    result = subprocess.run(
        ["ioreg", "-n", "IODisplayWrangler", "-r"],
        capture_output=True, text=True, timeout=2, check=False,
    )
    if result.returncode != 0 or not result.stdout:
        return "unknown"
    match = _IOREG_POWER_RE.search(result.stdout)
    if not match:
        return "unknown"
    state = int(match.group(1))
    if state in (0, 1):
        return "off"
    if state in (2, 3):
        return "dim"
    if state == 4:
        return "on"
    return "unknown"


_PMSET_PCT_RE = re.compile(r"(\d{1,3})%")


def _parse_macos_pmset_batt(stdout: str) -> dict | None:
    """Parse `pmset -g batt` stdout into the 5-key power dict."""
    if not isinstance(stdout, str) or not stdout.strip():
        return None
    lower = stdout.lower()
    if "'ac power'" in lower:
        on_ac = True
    elif "'battery power'" in lower:
        on_ac = False
    else:
        on_ac = None

    batt_line = ""
    for line in stdout.splitlines():
        if "internalbattery" in line.lower():
            batt_line = line.lower()
            break

    if batt_line:
        pct_match = _PMSET_PCT_RE.search(batt_line)
        pct = int(pct_match.group(1)) if pct_match else None
        if pct is not None and not 0 <= pct <= 100:
            pct = None
        if "discharging" in batt_line or "not charging" in batt_line or "charged" in batt_line:
            charging = False
        elif "charging" in batt_line:
            charging = True
        else:
            charging = None
        return {
            "has_battery": True,
            "on_ac": on_ac,
            "battery_percent": pct,
            "charging": charging,
            "battery_saver": None,
        }

    if on_ac is not None:
        return {
            "has_battery": False,
            "on_ac": on_ac,
            "battery_percent": None,
            "charging": None,
            "battery_saver": None,
        }
    return None


def _probe_macos_power() -> dict | None:
    result = subprocess.run(
        ["pmset", "-g", "batt"],
        capture_output=True, text=True, timeout=2, check=False,
    )
    if result.returncode != 0 or not result.stdout:
        return None
    return _parse_macos_pmset_batt(result.stdout)


def _probe_macos(
    *,
    share_app_name: bool = False,
    share_window_title: bool = False,
    share_media: bool = False,
    share_power: bool = True,
) -> dict:
    gaps = []
    try:
        idle_seconds = _probe_macos_idle_seconds()
    except Exception:
        idle_seconds = None
    if idle_seconds is None:
        gaps.append("macos idle time unavailable")

    try:
        display_power = _probe_macos_display_power()
    except Exception:
        display_power = "unknown"
    if display_power == "unknown":
        gaps.append("macos display power unavailable")

    power = None
    if share_power:
        try:
            power = _probe_macos_power()
        except Exception:
            power = None

    return {
        "locked": False,
        "idle_seconds": idle_seconds,
        "display_power": display_power,
        "app_category": "unknown",
        "app_name": None,
        "window_title": None,
        "privacy_redacted": False,
        "media_active": False,
        "media": None,
        "power": power,
        "gaps": gaps,
    }


async def _probe_linux_dbus_async() -> tuple[bool | None, int | None]:
    from dbus_next import BusType
    from dbus_next.aio import MessageBus

    locked = None
    idle_seconds = None

    # 1. Check systemd-logind LockedHint on the system bus.
    try:
        sys_bus = await asyncio.wait_for(MessageBus(bus_type=BusType.SYSTEM).connect(), timeout=1.5)
        try:
            session_id = os.environ.get("XDG_SESSION_ID", "").strip()
            session_path = (
                "/org/freedesktop/login1/session/" + re.sub(r"[^A-Za-z0-9_]", "_", session_id)
                if session_id else "/org/freedesktop/login1/session/auto"
            )
            tree = await asyncio.wait_for(
                sys_bus.introspect("org.freedesktop.login1", session_path), timeout=1.5,
            )
            proxy = sys_bus.get_proxy_object("org.freedesktop.login1", session_path, tree)
            props = proxy.get_interface("org.freedesktop.DBus.Properties")
            variant = await asyncio.wait_for(
                props.call_get("org.freedesktop.login1.Session", "LockedHint"), timeout=1.5,
            )
            if isinstance(getattr(variant, "value", None), bool):
                locked = variant.value
        finally:
            sys_bus.disconnect()
    except Exception:
        pass

    # 2. Check ScreenSaver / Mutter IdleMonitor on the session bus.
    try:
        sess_bus = await asyncio.wait_for(MessageBus(bus_type=BusType.SESSION).connect(), timeout=1.5)
        try:
            if locked is not True:
                try:
                    tree = await asyncio.wait_for(
                        sess_bus.introspect("org.freedesktop.ScreenSaver", "/org/freedesktop/ScreenSaver"),
                        timeout=1.5,
                    )
                    proxy = sess_bus.get_proxy_object(
                        "org.freedesktop.ScreenSaver", "/org/freedesktop/ScreenSaver", tree,
                    )
                    iface = proxy.get_interface("org.freedesktop.ScreenSaver")
                    active = await asyncio.wait_for(iface.call_get_active(), timeout=1.5)
                    if isinstance(active, bool):
                        locked = active
                except Exception:
                    pass

            try:
                tree = await asyncio.wait_for(
                    sess_bus.introspect("org.gnome.Mutter.IdleMonitor", "/org/gnome/Mutter/IdleMonitor/Core"),
                    timeout=1.5,
                )
                proxy = sess_bus.get_proxy_object(
                    "org.gnome.Mutter.IdleMonitor", "/org/gnome/Mutter/IdleMonitor/Core", tree,
                )
                iface = proxy.get_interface("org.gnome.Mutter.IdleMonitor")
                idle_ms = await asyncio.wait_for(iface.call_get_idletime(), timeout=1.5)
                if isinstance(idle_ms, int) and not isinstance(idle_ms, bool) and idle_ms >= 0:
                    idle_seconds = min(MAX_IDLE_SECONDS, idle_ms // 1000)
            except Exception:
                pass

            if idle_seconds is None:
                try:
                    tree = await asyncio.wait_for(
                        sess_bus.introspect("org.freedesktop.ScreenSaver", "/org/freedesktop/ScreenSaver"),
                        timeout=1.5,
                    )
                    proxy = sess_bus.get_proxy_object(
                        "org.freedesktop.ScreenSaver", "/org/freedesktop/ScreenSaver", tree,
                    )
                    iface = proxy.get_interface("org.freedesktop.ScreenSaver")
                    idle_val = await asyncio.wait_for(iface.call_get_session_idle_time(), timeout=1.5)
                    if isinstance(idle_val, int) and not isinstance(idle_val, bool) and idle_val >= 0:
                        idle_seconds = min(MAX_IDLE_SECONDS, idle_val)
                except Exception:
                    pass
        finally:
            sess_bus.disconnect()
    except Exception:
        pass

    return locked, idle_seconds


def _probe_linux_dbus() -> tuple[bool | None, int | None]:
    try:
        return asyncio.run(_probe_linux_dbus_async())
    except Exception:
        return None, None


def _probe_linux_x11_idle_seconds() -> int | None:
    if not os.environ.get("DISPLAY"):
        return None

    class _XScreenSaverInfo(ctypes.Structure):
        _fields_ = [
            ("window", ctypes.c_ulong),
            ("state", ctypes.c_int),
            ("kind", ctypes.c_int),
            ("til_or_since", ctypes.c_ulong),
            ("idle", ctypes.c_ulong),
            ("event_mask", ctypes.c_ulong),
        ]

    try:
        libx11 = ctypes.CDLL("libX11.so.6")
        libxss = ctypes.CDLL("libXss.so.1")
    except OSError:
        return None

    libx11.XOpenDisplay.argtypes = [ctypes.c_char_p]
    libx11.XOpenDisplay.restype = ctypes.c_void_p
    libx11.XCloseDisplay.argtypes = [ctypes.c_void_p]
    libx11.XCloseDisplay.restype = ctypes.c_int
    libx11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
    libx11.XDefaultRootWindow.restype = ctypes.c_ulong
    libx11.XFree.argtypes = [ctypes.c_void_p]
    libx11.XFree.restype = ctypes.c_int
    libxss.XScreenSaverAllocInfo.argtypes = []
    libxss.XScreenSaverAllocInfo.restype = ctypes.POINTER(_XScreenSaverInfo)
    libxss.XScreenSaverQueryInfo.argtypes = [
        ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(_XScreenSaverInfo),
    ]
    libxss.XScreenSaverQueryInfo.restype = ctypes.c_int

    display = libx11.XOpenDisplay(None)
    if not display:
        return None
    info = None
    try:
        info = libxss.XScreenSaverAllocInfo()
        if not info:
            return None
        root = libx11.XDefaultRootWindow(display)
        if not libxss.XScreenSaverQueryInfo(display, root, info):
            return None
        return min(MAX_IDLE_SECONDS, int(info.contents.idle) // 1000)
    finally:
        if info:
            libx11.XFree(info)
        libx11.XCloseDisplay(display)


def _probe_linux_power(power_supply_dir: Path | str = "/sys/class/power_supply") -> dict | None:
    """Read Linux battery/AC status from /sys/class/power_supply with zero external deps."""
    root = Path(power_supply_dir)
    try:
        if not root.is_dir():
            return None
        entries = sorted(root.iterdir(), key=lambda p: p.name)
    except OSError:
        return None

    def _read_text(path: Path) -> str:
        try:
            return path.read_text(encoding="utf-8", errors="ignore").strip()
        except OSError:
            return ""

    has_battery = False
    battery_percent = None
    charging = None
    on_ac = None
    saw_supply = False

    for entry in entries:
        if not entry.is_dir():
            continue
        supply_type = _read_text(entry / "type").lower()
        name_upper = entry.name.upper()
        if supply_type == "battery" or name_upper.startswith("BAT"):
            saw_supply = True
            has_battery = True
            cap_text = _read_text(entry / "capacity")
            if battery_percent is None and cap_text.isdigit():
                val = int(cap_text)
                if 0 <= val <= 100:
                    battery_percent = val
            status_text = _read_text(entry / "status").lower()
            if status_text == "charging":
                charging = True
                if on_ac is None:
                    on_ac = True
            elif status_text in ("discharging", "not charging", "full"):
                if charging is None:
                    charging = False
                if on_ac is None and status_text == "discharging":
                    on_ac = False
                elif on_ac is None and status_text == "full":
                    on_ac = True
        elif supply_type in ("mains", "usb", "usb_pd") or name_upper.startswith(("AC", "ADP", "ACAD")):
            saw_supply = True
            online_text = _read_text(entry / "online")
            if online_text == "1":
                on_ac = True
            elif online_text == "0" and on_ac is None:
                on_ac = False

    if not saw_supply:
        return None
    return {
        "has_battery": has_battery,
        "on_ac": on_ac,
        "battery_percent": battery_percent if has_battery else None,
        "charging": charging if has_battery else None,
        "battery_saver": None,
    }


async def _probe_linux_mpris_async() -> tuple[bool, dict | None]:
    """Query MPRIS2 players over session D-Bus when optional dbus_next is installed."""
    from dbus_next import BusType
    from dbus_next.aio import MessageBus

    sess_bus = await asyncio.wait_for(MessageBus(bus_type=BusType.SESSION).connect(), timeout=1.0)
    try:
        tree = await asyncio.wait_for(
            sess_bus.introspect("org.freedesktop.DBus", "/org/freedesktop/DBus"), timeout=1.0,
        )
        proxy = sess_bus.get_proxy_object("org.freedesktop.DBus", "/org/freedesktop/DBus", tree)
        dbus_iface = proxy.get_interface("org.freedesktop.DBus")
        names = await asyncio.wait_for(dbus_iface.call_list_names(), timeout=1.0)
        players = [n for n in names if isinstance(n, str) and n.startswith("org.mpris.MediaPlayer2.")][:8]
        best = None
        for bus_name in players:
            try:
                p_tree = await asyncio.wait_for(
                    sess_bus.introspect(bus_name, "/org/mpris/MediaPlayer2"), timeout=0.8,
                )
                p_proxy = sess_bus.get_proxy_object(bus_name, "/org/mpris/MediaPlayer2", p_tree)
                props = p_proxy.get_interface("org.freedesktop.DBus.Properties")
                status_var = await asyncio.wait_for(
                    props.call_get("org.mpris.MediaPlayer2.Player", "PlaybackStatus"), timeout=0.8,
                )
                raw_status = str(getattr(status_var, "value", "") or "").strip().lower()
                status = raw_status if raw_status in ("playing", "paused", "stopped") else "unknown"
                meta_var = await asyncio.wait_for(
                    props.call_get("org.mpris.MediaPlayer2.Player", "Metadata"), timeout=0.8,
                )
                meta = getattr(meta_var, "value", None) or {}
                title_v = meta.get("xesam:title")
                title = str(getattr(title_v, "value", title_v) or "").strip() or None
                artist_v = meta.get("xesam:artist")
                artist_raw = getattr(artist_v, "value", artist_v)
                if isinstance(artist_raw, (list, tuple)):
                    artist = ", ".join(str(a).strip() for a in artist_raw if str(a).strip()) or None
                else:
                    artist = str(artist_raw or "").strip() or None
                source = bus_name.split("org.mpris.MediaPlayer2.", 1)[-1].split(".", 1)[0] or None
                candidate = {
                    "status": status,
                    "title": title,
                    "artist": artist,
                    "source_app": source,
                }
                if status == "playing":
                    return (True, candidate)
                if best is None:
                    best = candidate
            except Exception:
                continue
        return (False, best)
    finally:
        sess_bus.disconnect()


def _probe_linux_mpris() -> tuple[bool, dict | None]:
    try:
        return asyncio.run(_probe_linux_mpris_async())
    except Exception:
        return (False, None)


def _probe_linux(
    *,
    share_app_name: bool = False,
    share_window_title: bool = False,
    share_media: bool = False,
    share_power: bool = True,
) -> dict:
    gaps = []
    locked, idle_seconds = _probe_linux_dbus()
    if idle_seconds is None:
        idle_seconds = _probe_linux_x11_idle_seconds()
    if idle_seconds is None and locked is None:
        gaps.append("linux presence probe unavailable")
    elif idle_seconds is None:
        gaps.append("linux idle time unavailable")

    media_active, raw_media = _probe_linux_mpris()
    power = _probe_linux_power() if share_power else None

    return {
        "locked": bool(locked is True),
        "idle_seconds": idle_seconds,
        "display_power": "unknown",
        "app_category": "unknown",
        "app_name": None,
        "window_title": None,
        "privacy_redacted": False,
        "media_active": bool(media_active),
        "media": raw_media if share_media else None,
        "power": power,
        "gaps": gaps,
    }


def _resolve_now(now) -> datetime:
    if now is None:
        current = datetime.now(timezone.utc)
    elif callable(now):
        current = now()
    else:
        current = now
    if current.tzinfo is None:
        return current.replace(tzinfo=timezone.utc)
    return current.astimezone(timezone.utc)


def _sanitize_gaps(items) -> list[str]:
    result = []
    seen = set()
    for item in items:
        if type(item) is not str:
            continue
        cleaned = item.strip()[:MAX_PRESENCE_GAP_CHARS]
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            result.append(cleaned)
            if len(result) >= MAX_PRESENCE_GAPS:
                break
    return result


def probe_presence(config=None, *, now=None) -> dict:
    """Probe zero-screenshot desktop presence with strict opt-in sharing and ordered privacy gates."""
    cfg = config if isinstance(config, dict) else {}
    raw_device = cfg.get("device_id")
    device_id = raw_device.strip()[:256] if isinstance(raw_device, str) and raw_device.strip() else "local"
    captured_at = _resolve_now(now).isoformat()

    share_app_name = bool(cfg.get("presence_share_app_name", False))
    share_window_title = bool(cfg.get("presence_share_window_title", False))
    share_media = bool(cfg.get("presence_share_media", False))
    share_power = bool(cfg.get("presence_share_power", True))
    privacy_mode = normalize_presence_privacy_mode(cfg.get("presence_privacy_mode"))
    raw_allowlist = (
        cfg.get("presence_privacy_allowlist")
        if "presence_privacy_allowlist" in cfg
        else cfg.get("privacy_allowlist")
    )
    allowlist = normalize_presence_privacy_allowlist(raw_allowlist)

    platform = sys.platform
    if platform == "win32":
        win_kwargs = {
            "share_app_name": share_app_name,
            "share_window_title": share_window_title,
            "share_media": share_media,
            "share_power": share_power,
        }
        if privacy_mode != DEFAULT_PRESENCE_PRIVACY_MODE or allowlist:
            win_kwargs["privacy_mode"] = privacy_mode
            win_kwargs["allowlist"] = allowlist
        raw = _probe_windows(**win_kwargs)
    elif platform == "darwin":
        raw = _probe_macos(
            share_app_name=share_app_name,
            share_window_title=share_window_title,
            share_media=share_media,
            share_power=share_power,
        )
    elif platform == "linux":
        raw = _probe_linux(
            share_app_name=share_app_name,
            share_window_title=share_window_title,
            share_media=share_media,
            share_power=share_power,
        )
    else:
        raw = {
            "locked": False,
            "idle_seconds": None,
            "display_power": "unknown",
            "app_category": "unknown",
            "app_name": None,
            "window_title": None,
            "privacy_redacted": False,
            "media_active": False,
            "media": None,
            "power": None,
            "gaps": ["presence probe unsupported on this platform"],
        }

    locked = bool(raw.get("locked", False))
    raw_idle = raw.get("idle_seconds")
    if type(raw_idle) is int:
        idle_seconds = max(0, min(MAX_IDLE_SECONDS, raw_idle))
    else:
        idle_seconds = None

    display_power = raw.get("display_power", "unknown")
    if display_power not in ALLOWED_DISPLAY_POWER:
        display_power = "unknown"

    privacy_redacted = bool(raw.get("privacy_redacted", False))
    app_category = raw.get("app_category", "unknown")
    if app_category not in ALLOWED_APP_CATEGORIES:
        app_category = "unknown"

    raw_app_name = raw.get("app_name") if isinstance(raw.get("app_name"), str) else ""
    raw_window_title = raw.get("window_title") if isinstance(raw.get("window_title"), str) else ""
    raw_proc_stem = _normalize_process_stem(raw_app_name)
    raw_title_lower = _strip_zero_width(raw_window_title).lower()

    # Ordered privacy gate honoring presence_privacy_mode and custom allowlist.
    if privacy_mode == "off":
        privacy_redacted = False
        if app_category == "private":
            app_category, _ = classify_foreground(
                raw_app_name, raw_window_title, privacy_mode="off", allowlist=allowlist,
            )
    elif _matches_privacy_allowlist(raw_proc_stem, raw_title_lower, allowlist):
        privacy_redacted = False
        if app_category == "private":
            app_category, _ = classify_foreground(
                raw_app_name, raw_window_title, privacy_mode=privacy_mode, allowlist=allowlist,
            )
    elif (
        privacy_redacted
        or app_category == "private"
        or (raw_app_name and _has_privacy_marker(
            raw_proc_stem, _strip_zero_width(raw_app_name).lower(),
            privacy_mode=privacy_mode, allowlist=allowlist,
        ))
        or (raw_window_title and _has_privacy_marker(
            "", raw_title_lower,
            privacy_mode=privacy_mode, allowlist=allowlist,
        ))
    ):
        privacy_redacted = True
        app_category = "private"

    media_active = bool(raw.get("media_active", False))
    gaps = list(raw.get("gaps") or ())

    state = classify_presence(
        locked=locked,
        display_power=display_power,
        idle_seconds=idle_seconds,
        app_category=app_category,
        privacy_redacted=privacy_redacted,
        media_active=media_active,
    )
    if state not in ALLOWED_PRESENCE_STATES:
        state = "unknown"

    if privacy_redacted or app_category == "private":
        app_category = "private"
        app_name = None
        window_title = None
        # Keep media independent from foreground window-title scrubbing: now-playing
        # music from an unrelated player stays intact unless the media payload itself
        # carries sensitive markers.
        media = (
            _sanitize_media_info(
                raw.get("media"),
                foreground_private=False,
                privacy_mode=privacy_mode,
                allowlist=allowlist,
            )
            if share_media else None
        )
    elif locked or state in ("locked", "screen_off") or display_power == "off":
        app_name = None
        window_title = None
        media = (
            _sanitize_media_info(
                raw.get("media"),
                foreground_private=False,
                privacy_mode=privacy_mode,
                allowlist=allowlist,
            )
            if share_media else None
        )
        if media is not None and media["status"] != "playing":
            media = None
    else:
        app_name = (
            scrub_telemetry_text(
                raw_app_name, is_window_title=False, limit=MAX_TELEMETRY_TEXT_CHARS,
                privacy_mode=privacy_mode, allowlist=allowlist,
            )
            if share_app_name and raw_app_name else None
        )
        if (
            privacy_mode == "strict"
            and not _matches_privacy_allowlist(raw_proc_stem, raw_title_lower, allowlist)
            and _is_chat_or_mail(raw_app_name, raw_window_title, app_category)
        ):
            window_title = None
        else:
            window_title = (
                scrub_telemetry_text(
                    raw_window_title, is_window_title=True, limit=MAX_TELEMETRY_TEXT_CHARS,
                    privacy_mode=privacy_mode, allowlist=allowlist,
                )
                if share_window_title and raw_window_title else None
            )
        media = (
            _sanitize_media_info(
                raw.get("media"),
                foreground_private=False,
                privacy_mode=privacy_mode,
                allowlist=allowlist,
            )
            if share_media else None
        )

    power = _sanitize_power_info(raw.get("power")) if share_power else None

    return {
        "schema": PRESENCE_PROTOCOL,
        "device_id": device_id,
        "captured_at": captured_at,
        "state": state,
        "idle_seconds": idle_seconds,
        "display_power": display_power,
        "app_category": app_category,
        "app_name": app_name,
        "window_title": window_title,
        "privacy_redacted": privacy_redacted,
        "media_active": media_active,
        "media": media,
        "power": power,
        "gaps": _sanitize_gaps(gaps),
    }


def _invoke_presence(fn, config, now):
    try:
        params = inspect.signature(fn).parameters
        accepts_now = "now" in params or any(
            p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()
        )
    except (TypeError, ValueError):
        accepts_now = True
    if accepts_now:
        return fn(config, now=now)
    return fn(config)


class Collector:
    def __init__(self, config, capture=capture_desktop, now=None, *, presence=probe_presence):
        if (type(config) is not dict or type(config.get("token")) is not str
                or not 32 <= len(config["token"]) <= 512
                or type(config.get("device_id")) is not str or not config["device_id"].strip()):
            raise ValueError("configure a collector credential and device identity")
        self.config, self.capture = dict(config), capture
        self.presence = presence
        self.now = now or (lambda: datetime.now(timezone.utc))
        self.lock = threading.Lock()
        self.presence_lock = threading.Lock()
        self.results = OrderedDict()

    def collect(self, command):
        if (type(command) is not dict or set(command) != {"schema", "request_id", "device_id"}
                or command["schema"] != PROTOCOL or command["device_id"] != self.config["device_id"]
                or type(command["request_id"]) is not str or not 1 <= len(command["request_id"]) <= 256):
            raise ValueError("capture request does not match this device")
        request_id = command["request_id"]
        with self.lock:
            if request_id in self.results:
                code, body = self.results[request_id]
                return code, body
            try:
                content = self.capture(self.config)
                body = {"schema": PROTOCOL, "request_id": request_id,
                        "device_id": self.config["device_id"], "surface": "desktop",
                        "captured_at": self.now().astimezone(timezone.utc).isoformat(), "window_title": None,
                        "gaps": ["other displays or obscured areas may be unseen"],
                        "image_base64": base64.b64encode(content).decode("ascii")}
                code = 200
                log.info("screen captured device=%s bytes=%d", self.config["device_id"], len(content))
            except Exception as error:
                code, body = 503, {"error": "screen_capture_unavailable"}
                log.warning("screen capture failed device=%s error_type=%s",
                            self.config["device_id"], type(error).__name__)
            # Both success and failure are replayed. A repeated request never
            # silently creates a second observation after an uncertain result.
            self.results[request_id] = (code, body)
            while len(self.results) > 8:
                self.results.popitem(last=False)
            return code, body

    def observe_presence(self):
        with self.presence_lock:
            try:
                body = _invoke_presence(self.presence, self.config, self.now)
                if type(body) is not dict or set(body) != PRESENCE_RESPONSE_KEYS:
                    raise ValueError("invalid presence response payload")
                return 200, body
            except Exception as error:
                log.warning("screen presence failed device=%s error_type=%s",
                            self.config["device_id"], type(error).__name__)
                return 503, {"error": "screen_presence_unavailable"}


def make_server(config, *, capture=capture_desktop, presence=probe_presence, now=None):
    collector = Collector(config, capture, now, presence=presence)

    class Handler(BaseHTTPRequestHandler):
        server_version = "CompanionScreen/1"

        def log_message(self, *_):
            pass

        def reply(self, code, body):
            content = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(content)

        def authorized(self):
            return (not self.headers.get("Origin") and hmac.compare_digest(
                self.headers.get("Authorization", ""), "Bearer " + config["token"]))

        def do_GET(self):
            if not self.authorized():
                return self.reply(403, {"error": "forbidden"})
            if self.path == "/health":
                return self.reply(200, {"status": "ready", "device_id": config["device_id"]})
            if self.path == "/presence":
                code, result = collector.observe_presence()
                return self.reply(code, result)
            return self.reply(404, {"error": "not_found"})

        def do_POST(self):
            self.connection.settimeout(5)
            if not self.authorized():
                return self.reply(403, {"error": "forbidden"})
            if self.path != "/capture":
                return self.reply(404, {"error": "not_found"})
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if (not 0 < length <= 4096 or self.headers.get("Transfer-Encoding")
                        or self.headers.get_content_type() != "application/json"):
                    raise ValueError("invalid capture body")
                body = self.rfile.read(length)
                if len(body) != length:
                    raise ValueError("incomplete capture body")
                command = json.loads(body)
                code, result = collector.collect(command)
            except (ValueError, TypeError, UnicodeError, OSError):
                return self.reply(400, {"error": "invalid_request"})
            self.reply(code, result)

    server = ThreadingHTTPServer((config.get("listen", "127.0.0.1"), config.get("port", 6191)), Handler)
    server.daemon_threads = True
    server.collector = collector
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--init", action="store_true", help="create a private config; never overwrite an existing file")
    parser.add_argument("--device-id", default="desktop")
    args = parser.parse_args()
    if args.init:
        args.config.parent.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(args.config, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump({"listen": "127.0.0.1", "port": 6191, "device_id": args.device_id,
                       "token": secrets.token_urlsafe(48), "backend": "auto", "all_screens": False,
                       "presence_share_app_name": False, "presence_share_window_title": False,
                       "presence_share_media": False, "presence_share_power": True,
                       "presence_privacy_mode": DEFAULT_PRESENCE_PRIVACY_MODE,
                       "presence_privacy_allowlist": []},
                      stream, ensure_ascii=False, indent=2)
        print("Collector configuration created; keep its credential private.")
        return
    config = json.loads(args.config.read_text(encoding="utf-8"))
    logging.basicConfig(filename=args.config.with_suffix(".log"), level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    server = make_server(config)
    log.info("collector listening address=%s port=%s", *server.server_address)
    try:
        server.serve_forever()
    finally:
        server.server_close()
        _shutdown_windows_display_monitor()


if __name__ == "__main__":
    main()
