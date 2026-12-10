# 远端桌面捕捉配置

采集端在需要截图的电脑上运行，使用已登录的桌面会话。在 AstrBot 管理界面打开「陪伴小屋」的屏幕读取权限，展开「截图来源」，由核心管理员选择远端电脑，填写采集地址、设备名称和连接密钥。

## Windows

安装 Python 3.10+，在本仓库目录执行：

```powershell
python -m pip install Pillow
python tools/remote_screen_collector.py --config "$env:LOCALAPPDATA/CompanionScreen/collector.json" --init --device-id windows-desktop
python tools/remote_screen_collector.py --config "$env:LOCALAPPDATA/CompanionScreen/collector.json"
```

采集端配置中的 `token` 是自动生成的连接密钥。将设备名称 `windows-desktop` 和密钥填入截图来源；配置文件应仅允许当前用户和系统账户读取。自动启动时使用当前登录用户的交互会话，系统服务通常无法访问桌面。

## Linux

使用发行版的软件包管理器为系统 Python 3.10+ 安装 Pillow，再按桌面环境准备截图依赖：X11 使用 Pillow，需要当前用户的 `DISPLAY` 和桌面访问权限；Wayland 可使用桌面截图门户，需要 `dbus-next` 和可用的门户服务，可能弹出授权。支持 screencopy 的桌面也可安装 `grim`，在采集端配置中设置 `"backend": "grim"`。

在已登录的桌面终端执行以下命令，安装 systemd 用户服务：

```sh
sh tools/install_screen_collector_linux.sh linux-desktop
systemctl --user status companion-screen-collector.service
```

配置位于 `~/.config/companion-screen/collector.json`，设备名称为 `linux-desktop`，其中的 `token` 填入截图来源。X11 会话还需向用户服务导入 `DISPLAY`，必要时导入 `XAUTHORITY`，然后重启服务；更换桌面会话后可重跑安装脚本刷新环境。不要以 root 身份或在缺少桌面环境变量的 SSH 会话中启动采集端。

没有 systemd 用户服务时，可在桌面终端手动初始化并启动：

```sh
python3 tools/remote_screen_collector.py --config "$HOME/.config/companion-screen/collector.json" --init --device-id linux-desktop
python3 tools/remote_screen_collector.py --config "$HOME/.config/companion-screen/collector.json"
```

## 连接与启用

默认仅监听 `127.0.0.1:6191`，截图地址为 `http://127.0.0.1:6191/capture`。该地址必须能从 AstrBot 所在环境访问；Docker 桥接网络里的 localhost 指向容器自身，需要可达的宿主地址或隧道。连接另一台 Linux 电脑时，可以在 AstrBot 能访问的环境建立 SSH 转发：

```sh
ssh -N -L 127.0.0.1:6192:127.0.0.1:6191 your-user@linux-address
```

此时来源地址改为 `http://127.0.0.1:6192/capture`，使用远端采集端的设备名称和密钥。采集端本身不提供 TLS；跨公网应使用 SSH 隧道或 HTTPS 反向代理，不要直接暴露裸 HTTP 服务，也不要把密钥放入聊天或代码仓库。

保存来源后，仍需为对应角色启用屏幕功能、保留当前会话的屏幕授权，并按需要开启解读、日记素材和主动观察。原有主动情景、静默和冷却规则继续生效，不新增周期截图任务，也不保证每次观察都发送消息。来源由整个安装共用，设备之间不会自动切换。

## 后台在场探测（`GET /presence`）

除原有的 `GET /health` 与 `POST /capture`（`companion.screen-capture.v1`）外，采集端还提供零截图、低开销的 `GET /presence`（默认协议版本 `companion.screen-presence.v1`，携带请求头 `X-Companion-Presence-Schema: 2` 时协商返回 `companion.screen-presence.v2`），用于在私聊场景下感知电脑是否活跃、观影、空闲、挂机、锁屏或熄屏。`/presence` **绝不抓取像素、绝不调用截图接口或 Wayland 授权门户**。该接口与 `/health`、`/capture` 共享同一套鉴权：必须携带相同的 `Authorization: Bearer <token>`，拒绝带 `Origin` 头的浏览器跨域请求，且仅接受精确路径 `/presence`（带查询参数返回 `404`），响应头固定包含 `Cache-Control: no-store` 与 `Connection: close`。

默认（`companion.screen-presence.v1`）返回 JSON 固定包含 14 个字段：

- `schema`：默认为 `"companion.screen-presence.v1"`；协商 `v2` 时为 `"companion.screen-presence.v2"`。
- `device_id`：与配置一致的设备名称。
- `captured_at`：UTC 时区 ISO-8601 采样时间。
- `state`：在场状态，取值为 `active`、`watching_media`、`idle`、`afk`、`locked`、`screen_off` 或 `unknown`。
- `idle_seconds`：距上次有效输入（Windows 侧优先采用真实物理键鼠/手柄空闲秒数，未确认时回退 `GetLastInputInfo`）的秒数（整数，上限 30 天）或 `null`。
- `display_power`：显示器电源状态（`on`、`off`、`dim` 或 `unknown`）。
- `app_category`：粗粒度前台应用类别（`coding`、`browser`、`video`、`music`、`game`、`reading`、`office`、`chat`、`system`、`private`、`other` 或 `unknown`）。
- `app_name`：友好前台应用名（最多 80 字）或 `null`；需开启 `presence_share_app_name`。
- `window_title`：脱敏后的前台窗口标题（最多 80 字）或 `null`；需开启 `presence_share_window_title`，且聊天/邮件类应用恒为 `null`。
- `privacy_redacted`：是否命中隐私脱敏标记（布尔值）。
- `media_active`：是否检测到实际未静音的媒体音频播放（排除游戏、聊天软件、动态壁纸及远控客户端）或未静音的 SMTC 播放状态（布尔值）。
- `media`：媒体播放摘要或 `null`（需开启 `presence_share_media`）；非空时固定含 4 个字段：`status`（`playing` / `paused` / `stopped` / `unknown`）、`title`、`artist`、`source_app`（字符串均脱敏且不超过 80 字）。
- `power`：电源与电池状态或 `null`（默认开启 `presence_share_power`）；非空时固定含 5 个字段：`has_battery`、`on_ac`、`battery_percent`（`0..100` 或 `null`）、`charging`、`battery_saver`。
- `gaps`：探测缺口说明列表（最多 16 条）。

当请求头携带 `X-Companion-Presence-Schema: 2`（或本机调用 `probe_presence(..., schema_version=2)`）时，返回 20 字段的 `companion.screen-presence.v2` 负载，在以上 14 个字段基础上额外提供 6 个桌面物理在场字段：

- `input_source`：当前输入来源分类，取值为 `physical`（真实物理键鼠）、`gamepad`（XInput 手柄）、`remote_or_synthetic`（远控或虚拟注入输入）、`legacy_os`（启动初期尚未观测到物理 Raw Input 时的系统空闲回退）、`none`（空闲无输入）或 `unknown`。
- `physical_idle_seconds`：仅由真实物理硬件输入（排除 `hDevice == 0` 注入、虚拟 HID 与 < 12 px 防误触桌面微震）刷新的空闲秒数（整数，上限 30 天）或 `null`。
- `display_topology`：当前活动显示器拓扑，取值为 `physical_internal`（仅内屏）、`physical_external`（仅外接物理屏）、`physical_dual`（内外双屏）、`virtual_only`（仅虚拟显示器，如 UU 远程/MttVDD）、`none` 或 `unknown`。
- `lid_state`：笔记本合盖状态，取值为 `open`、`closed` 或 `unknown`（配合 `display_topology` 区分内屏合盖熄屏与外接合盖模式）。
- `mic_active`：是否存在非系统、非后台守护进程的未静音麦克风采集会话（布尔值或 `null`）。
- `gamepad_active`：XInput 手柄近期是否存在有效按键/扳机/摇杆输入（布尔值或 `null`；仅虚拟屏模式时自动抑制）。

### 隐私分级开关与脱敏规则

通过 `--init` 生成 `collector.json` 时，默认采用保守隐私配置（未填写时按同样默认值生效）：

- `"presence_share_app_name": false`（默认不暴露具体应用名，仅返回 `app_category`）
- `"presence_share_window_title": false`（默认不暴露窗口标题）
- `"presence_share_media": false`（默认不暴露正在播放的曲目/媒体标题）
- `"presence_share_power": true`（默认共享电量与充电状态，可改为 `false` 关闭）

采集端按固定顺序执行严格失效关闭（fail-closed）的本地脱敏流水线：

1. **隐私标记优先**：命中密码管理器（如 1Password、Bitwarden、KeePass、Enpass）、网银/支付（如支付宝、微信支付、收银台）、验证码/验证器（OTP/2FA）、浏览器无痕/隐私窗口，或 `.env`、`credentials`、`secrets`、`id_rsa` 等凭据标记时，强制返回 `app_category: "private"`、`privacy_redacted: true`，并清空 `app_name`、`window_title` 与 `media`。
2. **锁屏与熄屏门控**：当 `state` 为 `locked` / `screen_off` 或 `display_power` 为 `off` 时，强制清空 `app_name` 与 `window_title`；仅在用户开启 `presence_share_media` 且媒体处于 `playing` 时保留 `media`。
3. **聊天与邮件应用只留应用名**：聊天软件、网页聊天及邮件客户端/网页邮箱（如 QQ、微信、Telegram、Discord、Outlook、Gmail、QQ邮箱等）最多暴露 `app_name`，`window_title` 强制为 `null`，不泄露联系人、群名或邮件主题。
4. **标题与媒体元数据清洗**：对允许共享的 `window_title` 及 `media.title` / `artist` / `source_app`，剥离 URL、查询参数、邮箱、IP、本地/UNC 文件路径、JWT/Bearer/API Key/高熵令牌、11–19 位卡号/手机号、零宽字符及冗余浏览器/编辑器后缀，清洗后再次校验隐私标记并截断至 80 字以内。

### 跨平台支持与降级

无需安装任何新增 Python 依赖（纯标准库实现；仅 `/capture` 沿用既有 Pillow / 可选 `dbus-next`）：

- **Windows**：纯标准库 `ctypes` 零子进程探测——Win32 Raw Input 物理/虚拟输入源区分与防误触过滤（`RegisterRawInputDevices` / `GetRawInputDeviceInfoW`，结合 `GetLastInputInfo`）、XInput 手柄状态（`xinput1_4.dll`）、显示拓扑与虚拟屏识别（`QueryDisplayConfig` + `EnumDisplayDevicesW`）、锁屏/会话状态（`OpenInputDesktop` 与 `WTSQuerySessionInformationW`）、显示器电源与合盖状态广播（`GUID_CONSOLE_DISPLAY_STATE` / `GUID_LIDSWITCH_STATE_CHANGE`）、电池/电源状态（`GetSystemPowerStatus`）、`version.dll` 友好应用名与 UWP `ApplicationFrameHost` 子窗口解析、COM WASAPI 播放与麦克风采集会话检测（过滤游戏/聊天/动态壁纸/远控客户端及主音量静音门控），以及 WinRT SMTC（`combase.dll`）媒体状态。
- **macOS**：CoreGraphics 输入空闲时长、`ioreg` 显示器电源状态与 `pmset -g batt` 电池状态；权限不足或调用失败时平滑降级为 `unknown` / `null` 并记录到 `gaps`。
- **Linux**：通过 `/sys/class/power_supply` 读取电池与交流电状态、`/proc/acpi/button/lid/*/state` 读取合盖状态，并优先通过可选的 `dbus-next`（`login1` / `ScreenSaver` / `Mutter.IdleMonitor` / MPRIS2）或 X11 `libXss.so.1` 获取锁屏、空闲与媒体状态；绝不触发 Wayland 门户弹窗。桌面接口不可用时平滑降级，不影响 `/capture`。
- 若远端仍运行未包含 `/presence` 的旧版采集端，`/presence` 会返回 `404`，主机侧自动降级而不影响原有 `/capture` 截图功能。

## 故障排查

无法截图时检查桌面会话、系统授权、设备名称与密钥、网络连通和两端系统时间。锁屏或受保护画面可能无法采集；不同 Linux 桌面的权限与无人值守能力取决于系统支持。可在页面切回「AstrBot 所在电脑」停用远端来源；Linux 服务可用 `systemctl --user disable --now companion-screen-collector.service` 停止。
