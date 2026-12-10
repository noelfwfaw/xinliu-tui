# 心流跟打器 · XinLiu TUI

> 让并击进入心流。

一个运行在终端里的中文跟打器，重点不是"再做一个打字测试"，而是把**并击（和弦击键）**的原始数据完整记录下来：每一次按键的按下/抬起、每一击包含哪些键、按键跨度、按住时间、左右手分布、指法分布、键数直方图、峰值击键和节奏波动。

- 纯终端 UI，无 Qt、无浏览器、无 Electron
- **速录宝照常输入**：控制台接收上屏文本，底层键盘 hook 独立记录物理 keydown/keyup
- **打词 = 一次上屏超过一个字的词组**，按连续提交的字符自动分组，不需要加载词库
- 键位表只用于并击码标注，不替代输入法
- 会话同时保存为可读 JSON、JSONL 回放、以及一个 **Hyper 风格兼容的 pickle 历史文件**
- 所有文章、词库都可以完全放在本地；**默认不联网**，只有你使用「随机」或「网络文章」时才访问预设源或你输入的地址

> 本项目是独立实现。仓库不包含任何第三方跟打器/输入法的代码、词库、键位表或素材。交互上参考了 [dazitui](https://github.com/JackTheMico/dazitui)（MIT）的功能栏、文章浏览器和键位可视化思路，但代码为独立的 Python 实现。详见 [THIRD_PARTY.md](THIRD_PARTY.md)。

![运行界面](docs/screenshot.svg)

[打完后的主界面（底部历史条）](docs/screenshot-result.svg) · [成绩详情](docs/screenshot-detail.svg)

## 特性

| 模块 | 内容 |
| --- | --- |
| 跟打区 | 大字提示、当前字高亮、已打对/打错着色、自动滚动 |
| 输入区 | 独立显示当前行输入、光标、错误字符；码表模式显示编码缓冲与候选 |
| 指标条 | 底部紧凑条：速度、击键、码长、键准、连击、并击、并击率、峰击、键数、打词 |
| 布局记忆 | 拖分隔线或 `Ctrl+↑/↓` 调框高；窗口大小和框高自动记住 |
| 显示稳定 | 右下角不写满整格，失焦回来自动整屏重绘，`Ctrl+L` 可手动重绘，避免终端花屏/重影 |
| 失焦暂停 | 点到其他窗口/终端标签时自动暂停计时，跟打正文保持可见；回到窗口继续打字就恢复；`--no-blur-pause` 关闭 |
| 标点自动转换 | 中文文本里的英文 `, . ? ! : ;` 等自动转成中文标点；输入时打英文标点也会按中文标点判对，英文文章不受影响 |
| 简繁转换 | 抓取/导入的繁体中文自动转简体（OpenCC），不用手动转换 |
| 并击侧栏 | 最近一击的键位、跨度、按住时间、左右手、码/上屏；一键~五键分布；速度/击键 sparkline；键法比例；窗口过矮时保留最近击和键数分布 |
| 并击明细 | 汇总指标、键数分布、最近击、键位热力（当前击高亮） |
| 外接速录宝 | 速录宝负责上屏文本；hook 记录物理并击；连续上屏的多字词组自动计入打词 |
| 随机文段 | 点底部「随机」或 `F5`：从散文/故事/新闻/网文/中文博客 RSS 随机抽一段；`F9` 设字数 |
| 网络文章 | `F6` 或底部「网络」：粘贴任意链接抓取正文，只存本次内存，不写入本地文章库 |
| 编码词库 | `dicts/` 下的 `词<TAB>编码` 文件；`F7` 选择，按钮或 `H` 开关编码提示 |
| 文章开始 | 选中文章后可选「一次打全文」或「分段」；分段档位 50/100/200/300/500/1000/2000 字，长篇自动记住上次打到第几段 |
| 内置码表（可选） | `--mode chord` 才启用；普通跟打不需要，也不替代速录宝 |
| 成绩页 | 不再弹出整页成绩单；打完自动保存并出现在底部历史条 |
| 历史 | 底部常驻最近成绩（速度、击键、码长、字数、用时、回改、退格、键准、打词），点行看详情；`F3` 查看全部、点行重打、行尾看详情；JSON/JSONL/pickle 三种落盘形式 |
| 累计统计 | 打字天数、总字数、今日跟打字数；显示在底部状态栏、历史页和历史条 |
| 鼠标控制 | 底部按钮、文章库、历史行、候选词、并击侧栏、滚轮翻页 |
| 选字复制 | 在跟打区按住鼠标左键拖动选字词，按 `Ctrl+C` 或 `Ctrl+V` 复制到剪贴板；`Esc` 取消选择 |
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

如果还要一个**速录宝外接输入**快捷方式（推荐给并击用户）：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install-shortcut.ps1 -SulubaoRoot "D:\你的路径\速录宝平台3.2.8_并击集合"
```

会额外创建「心流跟打器 - 速录宝」，启动参数是 `--debug --sulubao "<路径>"`。

**速录宝保持运行**，由它负责中文上屏；TUI 用键盘 hook 记录物理并击，按一次上屏的多字词组统计打词，不再要求切到内置码表。

## 快速开始

```bash
# 随机一篇内置文章，直打模式
xinliu

# 内置并击演示（12 个两键/三键和弦，一码上屏）
xinliu --mode demo

# 指定文章文件
xinliu --article articles/我的文章.txt

# 调整跟打框 / 输入框的高度（单位：行；0=自动）
xinliu --prompt-rows 12 --input-rows 10

# 随机文段目标字数（默认 100）
xinliu --random-chars 100

# 窗口失去焦点时暂停计时（默认开启；关闭用 --no-blur-pause）
xinliu --no-blur-pause

# 编码提示词库（dicts/ 下的文件名或完整路径）
xinliu --hint-dict kongmingmas.txt
xinliu --no-hints

# 外接速录宝输入：速录宝保持运行，hook 记录物理并击，多字上屏自动算词
xinliu --sulubao "D:\path\to\速录宝平台3.2.8_并击集合"

# 想试内置码表输入时才用（普通跟打不需要）
xinliu --mode chord --sulubao "D:\path\to\速录宝平台3.2.8_并击集合"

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
| `Esc` | 关闭浮层；主界面退出 |
| `F1` | 帮助与统计口径 |
| `F2` | 下一段 / 换文 |
| `F3` | 历史成绩 |
| `F4` | 文章库（选全文/分段，长篇可续打） |
| `F5` | 随机联网抽一段 |
| `F6` | 网络文章（粘贴链接抓取，仅本次内存） |
| `F7` | 编码词库 / 编码提示开关 |
| `F9` | 随机字数设置 |
| `Tab` | 重打本段 |
| `Ctrl+R` | 重打本段 |
| `Ctrl+P` | 暂停 / 继续 |
| 失焦 | 点到其他窗口/标签时自动暂停计时；回到窗口直接打字继续，`--no-blur-pause` 关闭 |
| `Ctrl+↑` / `Ctrl+↓` | 调整跟打框 / 输入框高度（自动记住） |
| `Ctrl+S` | 保存本次成绩 |
| `Ctrl+C` / `Ctrl+V` | 有选中文字时复制到剪贴板；没有选中时 `Ctrl+C` 退出 |
| `Ctrl+Q` | 直接退出 |
| `Ctrl+L` | 强制整屏重绘（终端出现花屏/重影时） |
| `Space` | 内置码表模式：提交当前候选 |
| `1`–`9` | 内置码表模式：选择候选 |
| `Backspace` | 删字；内置码表模式先删编码 |
| `Ctrl+Backspace` | 清空卡住的编码和当前键组 |

## 鼠标控制

底部一行是可直接点击的按钮：**并击 / 帮助 / 文章 / 随机 / 网络 / 词库 / 提示 / 重打 / 暂停（完成后为下段） / 保存 / 历史 / 退出**。历史页、文章库、详情页也有对应按钮。

- **文章库**：点顶部标题或底部「文章」，点击任意一行后进入「开始文章」：
  - 可选 **一次打全文** 或 **分段**；
  - 分段档位为 `50 / 100 / 200 / 300 / 500 / 1000 / 2000` 字，最低 50 字；
  - 长篇（小说）会记住上次打到的段，默认「继续第 N 段」，也可以选「从第 1 段开始」；
  - `Enter` 开始，`←/→` 改分段字数，`↑/↓` 切换全文/分段，`R` 切换继续/从头，`Esc` 取消。
- **历史成绩**：主界面底部常驻最近成绩条（速度、击键、码长、字数、用时、回改、退格、键准、打词），点击任意一行看该次成绩详情。`F3` 打开全部历史：点击行会把该次文章重新载入练习，点击行尾「详情」看成绩；滚轮翻页。标题栏同时显示**打字天数、总字数、今日字数**。旧会话如果记录了击数，会按当前口径重算击键/码长。
- **候选词**：码表模式下，候选会出现在底部，直接点候选即可上屏。
- **跟打区**：滚轮上下查看长文；拖动可选中字、词、句并高亮；单击（不拖动）回到当前输入位置。
- **选字复制**：在跟打区按住左键拖过要查的字词，按 `Ctrl+C` 或 `Ctrl+V` 复制到剪贴板；`Esc` 取消选择。遇到不会读的字可以直接复制去查。
- **调整框高**：拖动跟打框和输入框之间的分隔线，或按 `Ctrl+↑/↓`；松手后自动记住，下次启动沿用。
- **并击侧栏**：点击侧栏打开并击明细；底部的「并击」按钮同样可用。
- **底部历史条**：最近成绩常驻在按钮上方，点任意一行看详情；不再弹出整页成绩单。
- **成绩详情**：从底部历史条或 `F3` 行尾进入，显示速度、击键、码长、键准、回改、退格、并击等完整指标。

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
- **峰击**：任意 1 秒窗口内的最大输入数；并击模式按击/秒，普通串击按键/秒。
- **连击**：连续输入正确的字数（不是"同时按键"；同时按键看并击）。
- **键准**：正确输入事件 / 全部输入事件。
- **击键**：**击数** / 时间；并击模式一次“击”可能同时按 2–6 个键，仍只算 1 击。
- **码长**：**击数** / 已输入字数；并击模式单位是击/字，不是物理键/字。
- **键数**：物理 keydown 总数，用来和均击、键位热力对照。
- **当量击键 / 当量码长 / 节奏 CV**：按相邻按键时间间隔计算的补充指标，便于跨输入法比较。

这些指标会同时写入：

```text
~/.xinliu-tui/
├─ article_progress.json        # 每篇文章上次打到第几段（长篇续打）
└─ history/
   ├─ index.jsonl                 # 每次成绩一行，供 F3 和 --history 读取
   ├─ sessions/<时间>-<标题>.json  # 完整成绩 + 并击汇总 + 错误/慢字
   ├─ replays/<时间>-<标题>.jsonl  # 逐条 keydown/keyup 原始事件
   └─ hyper_compatible.db         # pickle；字段兼容 Hyper 风格本地历史，另含 chords/chord_stats
```

`hyper_compatible.db` 的键是 `YYYY-MM-DD HH:MM:SS`，值包含 `speed / jijian / machang / jianzhun / jianshu / huigai / tuige / wrong / max_combo / key_press_count / finger_press_counts / pace_timeline / equivalent_*` 等常见字段，以及本项目扩展的 `sticky`（并击数）、`chords`、`strokes`、`chord_stats`。

> 注意：pickle 只适合读取你自己生成的文件；不要加载来源不明的 pickle。

## 外接速录宝（主要用法）

`--sulubao ROOT` 只从 `ROOT/zf/*键位*.txt` 读取并击键位，用于给物理击标注码元；**不再加载 MasterDit 词库**，打词直接按一次上屏的字符数判断。程序只读，不会修改或复制这些文件。

- **速录宝保持运行**，中文由速录宝上屏，跟打器通过控制台接收文本；
- 底层键盘 hook 独立记录物理 keydown/keyup，用来计算并击、跨度、键位等数据；
- **打词**按连续上屏的字符分组：一次提交/一组上屏超过一个字就记一个词，不加载词库；
- 键位表只用于**并击码标注**，不用来替代输入法上屏。

如果 hook 被安全软件/输入法拦截，底部会提示“键位 hook 未捕获物理键”，此时仍可跟打，但并击/键位/码长会显示为 `—`，不会伪造数据。

也可以手动指定：

```bash
xinliu --map "D:\...\zf\空明码键位.txt"
```

### 内置码表（可选，不是跟打器的主流程）

只有显式 `--mode chord` 才会启用内置码表输入；此时才需要**退出速录宝**，否则两边抢键盘：

```bash
xinliu --mode chord --sulubao "D:\...\速录宝平台..."
```

格式说明见 [docs/SCHEME_FORMAT.md](docs/SCHEME_FORMAT.md)。内置码表引擎保持小而可预测：

- 支持左右手和弦分别译码、整组和弦优先匹配、`{BACKSPACE}`/`{ENTER}` 等少量命令
- **完整码**（后面没有更长编码）立即上屏
- **短码同时是长码前缀**时先等待：`--auto-delay 500` 内继续接码，否则按 `auto_commit_lengths` 延迟上屏；空格总是立即提交
- 支持数字选候选、Backspace 删码
- **不实现**选重调频、`stopup` 引导键、简繁转换、联想、候选翻页等完整输入法功能

**为什么之前“简码能打、长码打不进去”？** 因为一简/三简一到长度就立刻上屏，长码的第一码被吃掉，后面的码自然接不上。0.3.1 起短码前缀不再立即上屏，而是给下一击留出 500ms 的接码窗口；停顿后才作为简码上屏。

**为什么“打词”是 0？** 打词现在按“一次上屏超过一个字”计：同一组连续提交的字符长度 ≥2 才算一个词。逐字上屏或单字提交不会计入。不需要加载词库。

**为什么 206 键只有 25 击？** 旧版本把外部输入法注入的 156 个汉字也算进“键数”，但只有 25 次退格形成了物理击，于是出现 206/25 = 8.24 的假数据。现在物理键由底层 hook 记录，注入汉字只算上屏文本，两者不再混算；hook 不可用时相关指标显示 `—`。

连续打两个互不相关的短码时，中间按一下空格或稍微停顿即可，避免它们被当成一个更长码的前缀。`--auto-delay` 可以按自己的手速调整这个窗口。

## 配置

```toml
[typing]
chord_gap_ms = 60
chord_max_span_ms = 120
stroke_timeout_ms = 2500
ime_word_gap_ms = 200
pause_on_blur = true     # 点到其他窗口时自动暂停计时
segment_chars = 200
article_mode = "segment"   # segment | full
random_chars = 100
hint_dict = ""            # 例如 kongmingmas.txt，空=自动选 dicts/ 里的文件
hint_enabled = true
dict_dir = ""             # 空=项目下的 dicts/
target_speed = 0

[ui]
theme = "classic"        # classic / amber / green / pink / paper
show_side_panel = true
refresh_hz = 20
prompt_rows = 0          # 跟打框固定高度；0 = 自动
input_rows = 0           # 输入框固定高度；0 = 自动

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

## 编码词库与提示

`dicts/` 用来放 `词<TAB>编码` 格式的词库：

```text
一下	y`
一个	Uy
我们一起	ywq
```

- `F7` 或底部「词库」：选择 `dicts/` 下的 `.txt`，`Enter` 载入；
- 浮层里的 `[ 提示：开/关 ]` 或 `H`：开关编码提示；
- 底部也有 `提示:开/关` 快捷按钮；
- 开启后，顶部 `[直打·外接]` 右侧会显示当前字/词的编码，例如 ``编码 一下 y` ``；
- 跟打文本里的词库词会用多种颜色标出，相邻的两个词颜色不同，方便一眼分组；只要载入了词库就显示，不受提示开关影响；
- 设置会记住，下次启动沿用。

词库只用于提示，不会接管输入。第三方词库（例如 `kongmingmas.txt`）默认只放在本机、被 `.gitignore` 忽略，不随仓库分发；仓库只带一个原创的 `sample.txt` 示例。

## 平台与限制

- **Windows**：控制台接收速录宝上屏文本，底层键盘 hook 记录物理 keydown/keyup；两者合并才是完整跟打数据。
- **Linux/macOS**：没有 Windows 键盘 hook；回退后端只能跟打计时，并击重叠数据会标为"有限"。
- 如果安全软件或输入法拦截了键盘 hook，文本仍可跟打，但并击/键位/码长/打词会显示为 `—`，不会伪造 0。
- 内置码表模式是可选功能；普通使用时速录宝保持运行，不需要退出。
- `--simulate` 不写真实历史，只用于截图和测试。
- 不对任何第三方词库/键位表的正确性、合法性或可用性做保证。

## 常见问题

**网络文章会保存在本地吗？**

不会。按 `F6` 或点「网络」，粘贴一个 `http(s)` 链接，`Enter` 抓取后：

- 正文只在**本次会话内存**里，不写入 `articles/`，也不进入文章库；
- 历史记录只保存成绩和标题，**不保存正文、错字片段、慢字或按键回放**，所以这类成绩不能重新载入原文；
- 关闭程序后，抓取内容就消失，下次需要重新抓。

抓取只针对你输入的单个链接，不会自动爬站。预设的「随机」来源包括**读文斋散文/故事/文章**、**小说阅读网/起点短篇/纵横小说**的公开章节（权重更高，用来补充网文水文）、从 [awesome-rss-feeds-list](https://github.com/xiangyugongzuoliu/awesome-rss-feeds-list) 精选的中文博客/文化/长文 RSS，以及中新网 RSS（即时/国内/国际/社会/文化/财经）和人民网文化 RSS；可以在 `~/.xinliu-tui/web_sources.txt` 里每行追加一个 RSS 或文章链接（`#` 开头为注释）。请确认你有权使用该页面内容，并遵守站点条款。若出现证书错误，通常是 Python 缺少 CA 包，可执行 `pip install certifi`。

**随机文段怎么用？**

- 点底部 **「随机」** 或按 **`F5`**：立即用记住的字数从网上抓一段；
- 按 **`F9`**：打开字数设置框；`←/→` 每次减/加 10 字，`↑/↓` 每次减/加 50 字，也可以点 `[ -50 ] [ -10 ] [ +10 ] [ +50 ]`；
- 在设置框里按 `Enter` 或点「抽一段」，同样联网抓取。

优先从预设网络来源（中新网 RSS 等）抓取；失败时自动改用本地文章。抽出的段落尽量在句号、问号、感叹号处截断；抓取成功的网络文章会加入本次随机池，按 `F2/下段` 可再抽一段。网络正文只保存在本次内存，关闭程序即消失，不写入 `articles/` 或历史正文。正文里的 `http(s)` 链接、页脚、审批码/备案号/版权信息会被剔除。

联网失败时用的本地回退池由内置文章 + `articles/` 目录 + `--articles` 指定的目录组成；所有 `.txt` 都会加载。想增加/替换网络来源，新建 `~/.xinliu-tui/web_sources.txt`：

```text
# 每行一个 RSS / 文章 URL
https://example.com/feed.xml

# 也可以直接导入 OPML（例如 awesome-rss-feeds-list 的分类文件）
opml:C:\Users\你\Downloads\cn-essays.opml
```

`opml:` 行会把文件里所有 `xmlUrl` 加进随机池；也可以直接写一个本地 `.opml` 路径。设置会记住，下次沿用。

**能改字体和字号吗？**

TUI 本身不能改终端字体——字体由终端决定。Windows Terminal：

1. `Ctrl+,` 打开设置；
2. 左侧选择正在使用的配置文件（例如 Windows PowerShell）；
3. “外观” → “字体” → 选择字体和字号（例如 18）；
4. 也可以直接改 `settings.json` 里的 profile：

```json
"font": { "face": "Cascadia Mono", "size": 18 }
```

中文建议配合等距中文字体（如更纱黑体 Sarasa Mono SC、Maple Mono NF CN）使用。
如果只想给跟打器单独设字号，可以在 Windows Terminal 里新建一个专用配置文件，命令行为 `xinliu.cmd`，再单独设置它的字体。

**跟打框 / 输入框太小或太大？**

可以直接在 TUI 里调：**拖动两框之间的分隔线**，或按 `Ctrl+↑` / `Ctrl+↓`。松手/松键后会自动记住，连同窗口大小一起写在 `~/.xinliu-tui/layout.json`：

```json
{
  "prompt_rows": 10,
  "input_rows": 12,
  "window_cols": 140,
  "window_rows": 40
}
```

下次启动会先恢复窗口大小，再按记住的框高排版。想恢复默认，删掉这个文件即可。桌面快捷方式已经改成调用 `scripts/wt_launch.py`，所以窗口大小也会一起恢复。

也可以固定启动值：

```bat
xinliu --prompt-rows 14 --input-rows 10
```

或写进 `~/.xinliu-tui/config.toml` 的 `[ui]`：`prompt_rows = 14`、`input_rows = 10`。设为 `0` 恢复自动。文章太长时也可以用 `--segment-chars`（最低 50）调整每段字数；在文章库选中文章后可直接点选分段大小。

窗口大小也会记住：桌面快捷方式通过 `scripts/wt_launch.py` 读取 `~/.xinliu-tui/layout.json`，用 `wt -w new --size <列>,<行>` 开一个新窗口，所以在 Windows Terminal 里下次启动会回到上次的大小；在 conhost 里程序自己用控制台 API 恢复。启动后拖窗口边框，新尺寸会写回 `layout.json`。直接运行 `xinliu.cmd` 不会改变当前窗口大小。注意 Windows Terminal 的窗口尺寸是整窗的，会影响同一窗口里的其他标签页。`--width/--height` 只用于 `--simulate` 截图。

**页面一直闪？**

0.2.2 不再使用 Rich `Live` 的整屏擦除/重绘，而是自己按行差分：

1. 创建 `Console` 前先启用 Windows VT，避免 Rich 缓存 `legacy_windows=True`；
2. 进入备用屏幕、隐藏光标、关闭自动换行；
3. 每次只把发生变化的行用绝对光标位置写回，未变化的行不动；
4. 空闲时不再按 10–20 fps 持续重绘，打完后主界面完全静止。

如果仍然闪，请优先使用 Windows Terminal 运行 `xinliu.cmd`，并告诉我终端类型（Windows Terminal / conhost / VS Code 终端）。`refresh_hz` 只是输入重绘上限，不是定时器频率。

**用速录宝输入时，打词是 0 / 只进一个字？**

先确认启动的是外接模式：

```bat
xinliu --sulubao "D:\path\to\速录宝平台3.2.8_并击集合"
```

顶部应显示 `[直打·外接]`，右下角 `最近一击` 应显示字母键（`s`、`v`、`j`、`.`），而不是中文「并」。如果显示“键位 hook 未捕获物理键”，说明速录宝或安全软件拦截了底层键盘，当前只能跟打、不能得到并击数据。

打词不需要词库：它统计**一次上屏超过一个字的词组**。如果输入法逐字提交，或者你打的都是单字，打词 0 是正常的；速录宝一次上屏“我们”“并击”这类多字词组时会计入。

仍然异常时加 `--debug`：

```bat
xinliu --debug --sulubao "D:\path\to\速录宝平台3.2.8_并击集合"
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
