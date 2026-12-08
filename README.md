# 心流跟打器 · XinLiu TUI

> 让并击进入心流。

一个运行在终端里的中文跟打器，重点不是"再做一个打字测试"，而是把**并击（和弦击键）**的原始数据完整记录下来：每一次按键的按下/抬起、每一击包含哪些键、按键跨度、按住时间、左右手分布、指法分布、键数直方图、峰值击键和节奏波动。

- 纯终端 UI，无 Qt、无浏览器、无 Electron
- Windows 下直接读取控制台的 **keydown / keyup**，不是靠字符流猜并击
- 会话同时保存为可读 JSON、JSONL 回放、以及一个 **Hyper 风格兼容的 pickle 历史文件**
- 可选读取本机已有的速录宝格式词库/键位表，在 TUI 内实现码表跟打
- 所有文章、词库都可以完全放在本地；程序不联网

> 本项目是独立实现。仓库不包含任何第三方跟打器/输入法的代码、词库、键位表或素材。交互上参考了 [dazitui](https://github.com/JackTheMico/dazitui)（MIT）的功能栏、文章浏览器和键位可视化思路，但代码为独立的 Python 实现。详见 [THIRD_PARTY.md](THIRD_PARTY.md)。

![运行界面](docs/screenshot.svg)

[成绩页快照](docs/screenshot-result.svg)

## 特性

| 模块 | 内容 |
| --- | --- |
| 跟打区 | 大字提示、当前字高亮、已打对/打错着色、自动滚动、进度条 |
| 输入区 | 独立显示当前行输入、光标、错误字符；码表模式显示编码缓冲与候选 |
| 指标条 | 速度、击键、键准、码长、连击、并击、并击率、均击、峰击、键数 |
| 并击侧栏 | 最近一击的键位、跨度、按住时间、左右手、码/上屏；一键~五键分布；速度/击键 sparkline；键法比例 |
| 并击明细 | 汇总指标、键数分布、最近击、键位热力（当前击高亮） |
| 码表模式 | `码表 = 编码 候选...` + `键位 = 和弦=码元`；左右手和弦分别译码；短码前缀会等待下一击，完整码/停顿后上屏，空格立即提交 |
| 成绩页 | 本段成绩 + 并击遥测 + 分布 + 错字/慢字 + 可复制的成绩行 |
| 历史 | `F3` 查看最近成绩；JSON/JSONL/pickle 三种落盘形式 |
| 鼠标控制 | 底部按钮、文章库、历史行、候选词、并击侧栏、滚轮翻页 |
| 无交互模式 | `--simulate` 生成文本/SVG 快照，便于截图、回归测试和演示 |

## 安装

需要 Python 3.11+。

```bash
git clone <your-repo-url> xinliu-tui
cd xinliu-tui
python -m pip install -e .
```

或者不安装，直接从仓库运行：

```bash
python -m xinliu_tui
```

唯一的运行时依赖是 [Rich](https://github.com/Textualize/rich)。

## 便捷启动（Windows）

最简单的方式：双击项目根目录的 `xinliu.cmd`。它会自动切换到项目目录、优先使用 `.venv`，窗口结束后停住，方便看成绩。

把 `.txt` 文件拖到 `xinliu.cmd` 上，可以直接用这篇文章启动。也可以在终端里带参数：

```bat
xinliu.cmd --mode demo
```

想要桌面/开始菜单图标，运行一次：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install-shortcut.ps1
```

脚本会创建「心流跟打器」快捷方式（桌面 + 开始菜单），使用 Python 图标；检测到 Windows Terminal 时优先用它打开，否则回退到 `cmd.exe`。之后双击图标即可进入 TUI，不需要记命令行参数。

如果还要一个**空明码专用**快捷方式（直接进入码表模式，避免外部输入法问题）：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install-shortcut.ps1 -SulubaoRoot "D:\你的路径\速录宝平台3.2.8_并击集合"
```

会额外创建「心流跟打器 - 空明码」，启动参数是 `--mode chord --sulubao "<路径>"`。

## 快速开始

```bash
# 随机一篇内置文章，直打模式
xinliu

# 内置并击演示（12 个两键/三键和弦，一码上屏）
xinliu --mode demo

# 指定文章文件
xinliu --article articles/我的文章.txt

# 使用本机速录宝目录里的空明码词库 + 键位（只读，不复制）
xinliu --sulubao "D:\path\to\速录宝平台3.2.8_并击集合"

# 查看历史 / 文章 / 环境
xinliu --history
xinliu --list
xinliu --check

# 查看一次会话的逐击明细（键、跨度、按住、码、上屏）
xinliu --report "~/.xinliu-tui/history/sessions/20261208-120000-并击演示.json"

# 生成无交互快照（会输出 *.running.* 和 *.result.* 两份）
xinliu --simulate chord --mode demo --snapshot snapshots/demo.txt --svg snapshots/demo.svg
```

默认配置位于 `~/.xinliu-tui/config.toml`；首次使用可以先生成一份：

```bash
xinliu --init-config
```

## 键位

| 按键 | 作用 |
| --- | --- |
| `Esc` | 关闭浮层；主界面/结果页退出 |
| `F1` | 帮助与统计口径 |
| `F2` | 下一段 / 换文 |
| `F3` | 历史成绩 |
| `F4` | 文章库（可点击载入） |
| `Tab` | 重打本段 |
| `Ctrl+R` | 重打本段 |
| `Ctrl+P` | 暂停 / 继续 |
| `Ctrl+S` | 保存本次成绩 |
| `Ctrl+Q` / `Ctrl+C` | 退出 |
| `Space` | 码表模式：提交当前候选 |
| `1`–`9` | 码表模式：选择候选 |
| `Backspace` | 删字；码表模式先删编码 |
| `Ctrl+Backspace` | 清空卡住的编码和当前键组 |

## 鼠标控制

底部一行是可直接点击的按钮：**并击 / 帮助 / 文章 / 重打 / 暂停 / 保存 / 历史 / 退出**。结果页、历史页、文章库也有对应按钮。

- **文章库**：点顶部标题或底部「文章」，点击任意一行载入；滚轮上下翻。
- **历史成绩**：`F3` 打开，点击任意一行会把该次文章重新载入练习；滚轮翻页。
- **候选词**：码表模式下，候选会出现在底部，直接点候选即可上屏。
- **跟打区**：滚轮上下查看长文；点击跟打区回到当前输入位置。
- **并击侧栏**：点击侧栏打开并击明细；底部的「并击」按钮同样可用。
- **结果页**：底部按钮可重打、下一段、看历史、换文章、保存、退出。

Windows 下鼠标事件通过 `ReadConsoleInputW` 的 `MOUSE_EVENT` 获取，不依赖终端的 ANSI 鼠标协议；Linux/macOS 回退后端使用 SGR 鼠标协议。若终端拦截了鼠标，键盘操作仍然完整可用。

## 并击数据口径

完整定义和字段示例见 [docs/METRICS.md](docs/METRICS.md)。核心概念：

- **击（stroke）**：从第一颗键按下到最后一颗键抬起的键组。
- **并击（chord）**：同一击内 ≥ 2 个键，且首末按键跨度不超过阈值（默认 60ms，可调）。
- **并击率**：并击击数 / 总击数。
- **均击**：键数 / 击数。
- **跨度**：同一击内首键按下到末键按下的时间差。
- **按住**：首键按下到最后一颗键抬起。
- **双手并击率**：同时包含左手键和右手键的并击 / 并击数。
- **峰击**：任意 1 秒窗口内的最大按键数。
- **连击**：连续输入正确的字数（不是"同时按键"；同时按键看并击）。
- **键准**：正确输入事件 / 全部输入事件。
- **码长**：按键数 / 已输入字数。
- **当量击键 / 当量码长 / 节奏 CV**：按相邻按键时间间隔计算的补充指标，便于跨输入法比较。

这些指标会同时写入：

```text
~/.xinliu-tui/history/
├─ index.jsonl                 # 每次成绩一行，供 F3 和 --history 读取
├─ sessions/<时间>-<标题>.json  # 完整成绩 + 并击汇总 + 错误/慢字
├─ replays/<时间>-<标题>.jsonl  # 逐条 keydown/keyup 原始事件
└─ hyper_compatible.db         # pickle；字段兼容 Hyper 风格本地历史，另含 chords/chord_stats
```

`hyper_compatible.db` 的键是 `YYYY-MM-DD HH:MM:SS`，值包含 `speed / jijian / machang / jianzhun / jianshu / huigai / tuige / wrong / max_combo / key_press_count / finger_press_counts / pace_timeline / equivalent_*` 等常见字段，以及本项目扩展的 `sticky`（并击数）、`chords`、`strokes`、`chord_stats`。

> 注意：pickle 只适合读取你自己生成的文件；不要加载来源不明的 pickle。

## 速录宝 / 空明码兼容

`--sulubao ROOT` 会在 `ROOT/dict/**/MasterDit.shp` 中优先选择空明码词库，并从 `ROOT/zf/*键位*.txt` 读取键位。程序只读，不会修改或复制这些文件。

> **重要：内置码表模式必须退出/停用速录宝输入法。** 速录宝是系统级输入法，会先截获物理按键，只把最终中文字符注入控制台。此时 TUI 看到的是“并”这样的上屏字符，而不是 `sv`/`j.` 这样的和弦键，无法译码。程序会把注入字符作为**直打文本兜底接收**（所以简码看起来能用），但并击键位、码长和长码候选都会不完整。底部出现“输入法正在注入字符”的黄色警告时，请右键退出速录宝，或按它的 `hj` 切到英文状态，再重新用「心流跟打器 - 空明码」启动。

也可以手动指定：

```bash
xinliu --mode chord \
  --dict "D:\...\dict\空明码宏版\MasterDit.shp" \
  --map  "D:\...\zf\空明码键位.txt" \
  --auto-commit 1,2,3,4 --auto-delay 500
```

格式说明见 [docs/SCHEME_FORMAT.md](docs/SCHEME_FORMAT.md)。当前码表引擎刻意保持小而可预测：

- 支持左右手和弦分别译码、整组和弦优先匹配、`{BACKSPACE}`/`{ENTER}` 等少量命令
- **完整码**（后面没有更长编码）立即上屏
- **短码同时是长码前缀**时先等待：`--auto-delay 500` 内继续接码，否则按 `auto_commit_lengths` 延迟上屏；空格总是立即提交
- 支持数字选候选、Backspace 删码
- **不实现**选重调频、`stopup` 引导键、简繁转换、联想、候选翻页等完整输入法功能

**为什么之前“简码能打、长码打不进去”？** 因为一简/三简一到长度就立刻上屏，长码的第一码被吃掉，后面的码自然接不上。0.3.1 起短码前缀不再立即上屏，而是给下一击留出 500ms 的接码窗口；停顿后才作为简码上屏。

**为什么“打词”是 0？** 外部输入法只提交单个汉字，不会告诉跟打器词边界，所以直打模式无法可靠统计打词。码表模式下由程序自己上屏词，打词数才是真实的；外部输入法文本模式会显示 `—`，而不是误导性的 0。

**为什么 206 键只有 25 击？** 外部输入法把 156 个汉字作为字符注入，同时 25 次退格被算成 25 个单键击；两者不是同一层数据。现在检测到注入字符后会标记为“文本模式”，键数/均击/并击/码长不再强行计算，避免 8.24 键/击这种假数据。

连续打两个互不相关的短码时，中间按一下空格或稍微停顿即可，避免它们被当成一个更长码的前缀。`--auto-delay` 可以按自己的手速调整这个窗口。

## 配置

```toml
[typing]
chord_gap_ms = 60
chord_max_span_ms = 120
stroke_timeout_ms = 2500
segment_chars = 320
target_speed = 0

[ui]
theme = "classic"        # classic / amber / green / pink / paper
show_side_panel = true
refresh_hz = 20

[scheme]
mode = "direct"          # direct / demo / chord
dict = ""
map = ""
auto_commit_lengths = [1, 2, 3, 4]   # 停顿后允许自动上屏的短码长度
auto_commit_delay_ms = 500        # 给下一击留的接码时间
max_candidates = 8

[storage]
data_dir = "C:\\Users\\<you>\\.xinliu-tui"
save_history = true
record_raw = true
export_hyper = true
```

命令行参数会覆盖配置文件。

## 平台与限制

- **Windows**：使用 `ReadConsoleInputW`，同时获得 keydown 和 keyup，才能测量真实重叠并击。
- **Linux/macOS**：终端字符流没有 keyup；回退后端仍可跟打和计时，但并击重叠数据会标为"有限"。
- 汉字输入依赖终端/输入法的提交行为；某些终端在 raw 模式下不会把输入法组合过程暴露给程序。码表模式不依赖系统输入法，适合并击练习。
- 也可以把本程序当作外部并击软件的跟打窗口：外部输入法注入的按键会尽量按 keydown/keyup 记录，但终端是否透传组合过程因环境而异；需要稳定的并击数据时优先用内置码表模式。
- `--simulate` 不写真实历史，只用于截图和测试。
- 不对任何第三方词库/键位表的正确性、合法性或可用性做保证。

## 常见问题

**页面一直闪？**

0.2.2 不再使用 Rich `Live` 的整屏擦除/重绘，而是自己按行差分：

1. 创建 `Console` 前先启用 Windows VT，避免 Rich 缓存 `legacy_windows=True`；
2. 进入备用屏幕、隐藏光标、关闭自动换行；
3. 每次只把发生变化的行用绝对光标位置写回，未变化的行不动；
4. 空闲时不再按 10–20 fps 持续重绘，成绩页完成后完全静止。

如果仍然闪，请优先使用 Windows Terminal 运行 `xinliu.cmd`，并告诉我终端类型（Windows Terminal / conhost / VS Code 终端）。`refresh_hz` 只是输入重绘上限，不是定时器频率。

**空明码只上屏一个字后打不动？**

先确认顶部是 `[码表·...]` 而不是 `[直打]`。如果使用外部速录宝输入法，终端通常收不到它的组合/候选过程，请改用内置码表：

```bat
xinliu --mode chord --sulubao "D:\path\to\速录宝平台3.2.8_并击集合"
```

仍然异常时加 `--debug`：

```bat
xinliu --debug --mode chord --sulubao "D:\path\to\速录宝平台3.2.8_并击集合"
```

日志会写到 `~/.xinliu-tui/debug.log`，包含每个键、当前编码、候选、上屏和 `pos/目标长度`。卡住时按 `Ctrl+Backspace` 可清空当前编码，不需要重开。

如果界面右下角 `最近一击` 显示的是中文“并”“击”而不是 `s`/`v` 这样的字母键，并且“按住”有两秒以上，说明**速录宝输入法还在运行**：它吞掉了物理和弦，只把最终汉字注入控制台。请右键退出速录宝，或按 `hj` 切到英文状态，再重新打开「心流跟打器 - 空明码」。

## 开发

```bash
python -m unittest discover -s tests -v
python -m xinliu_tui --check
python -m xinliu_tui --simulate chord --mode demo --snapshot snapshots/demo.txt --svg snapshots/demo.svg
```

代码结构：

```text
xinliu_tui/
├─ input/          # Windows 原生控制台输入 + 非 Windows 回退
├─ schemes/        # 码表、键位、码表输入引擎（含原创 demo）
├─ chords.py       # 击/并击分段与统计
├─ typing.py       # 跟打比对、回改、连击、错字
├─ render.py       # Rich 布局
├─ screen.py       # 行差分全屏渲染（避免整屏闪）
├─ history.py      # JSON / JSONL / Hyper 兼容 pickle
├─ app.py          # 事件循环
└─ cli.py          # 命令行
```

欢迎提交 issue / PR，但请遵守：**不要提交第三方词库、键位表、文章、图片或反编译代码**。可复现的问题请用 `--simulate` 或最小合成事件描述。

## License

MIT。见 [LICENSE](LICENSE)。
