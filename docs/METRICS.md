# 并击数据口径 / Metrics

本文定义程序里每一个"并击数据"的计算方式，方便对比、复盘和写分析脚本。所有实现都在 `xinliu_tui/chords.py`、`xinliu_tui/typing.py`、`xinliu_tui/history.py`。

## 1. 原始事件

Windows 后端读取 `KEY_EVENT_RECORD`，每个事件记录：

| 字段 | 含义 |
| --- | --- |
| `seq` | 本会话内递增序号 |
| `t` | 单调时钟时间（秒），用于计算跨度/间隔 |
| `down` | `true` 按下，`false` 抬起 |
| `vk` / `scan` | Windows 虚拟键码 / 扫描码 |
| `char` | 控制台给出的 Unicode 字符（可能是空） |
| `key` | 归一化键名：字母小写、`space`、`backspace`、`enter`、`left` 等 |
| `repeat` | 是否为自动重复 |
| `shift` / `ctrl` / `alt` | 修饰键状态 |
| `injected` | 是否 `VK_PACKET`（SendInput / 输入法注入） |
| `stroke_id` | 该事件归属的击编号 |

回放文件 `replays/*.jsonl` 原样保存按下和抬起两类事件。

## 2. 击与并击

### 击（stroke）

一次"击"由若干键组成：

1. 没有进行中的击时，一个非修饰键按下开始新的一击；
2. 如果同一击里还有其他键没有抬起，新按下的键加入同一击（`overlap = true`）；
3. 最后一个键抬起时结束这一击；
4. 修饰键（Shift/Ctrl/Alt/Win/CapsLock 等）和自动重复事件不进入击；
5. 编辑键（Backspace/Enter/Tab/Esc）仍可能形成单键击，但不会参与码表译码。

> 因此"并击"不是根据字符到达顺序猜测的，而是根据真实的 keydown 重叠判断的。

### 并击（chord）

```text
is_chord = (n_keys >= 2)
           and (span_ms <= chord_max_span_ms)
           and (overlap or span_ms <= chord_gap_ms)
```

默认：

- `chord_gap_ms = 60`：串击合并阈值
- `chord_max_span_ms = 120`：允许的最大首末按下跨度

`span_ms` 是同击内"最晚按下的键 - 最早按下的键"；`overlap` 表示是否在某个键尚未抬起时按下了另一个键。

### 指标

| 名称 | 公式 / 含义 |
| --- | --- |
| 击数 `strokes` | 完成的击的数量 |
| 并击数 `chords` | `is_chord == true` 的击数 |
| 并击率 `chord_rate` | `chords / strokes * 100%` |
| 键数 `keys` | 非修饰、非重复的 keydown 总数（编辑键也计入） |
| 均击 `avg_keys_per_stroke` | `keys / strokes` |
| 均键 `avg_keys_per_chord` | 并击中的键数 / 并击数 |
| 最大并击 `max_chord_keys` | 单次并击最多包含多少键 |
| 一键/二键/... `histogram` | 每击包含 1、2、3、4、5、6+ 个键的击数 |
| 跨度 `span_*` | 并击的首末按下时间差：mean / P50 / P90 / P99 / max |
| 按住 `hold_mean_ms` | 首键按下到最后一键抬起的平均时长 |
| 双手并击 `both_hands` | 同时含左手键和右手键的并击数 |
| 双手率 `both_hands_rate` | 双手并击 / 并击数 |
| 键法 `left_keys/right_keys/space_keys` | 左/右/空格按键数及比例 |
| 指法 `finger_counts` | 按食指/中指/无名指/小指/拇指统计 |
| 峰击 `peak_kps` / `peak_sps` | 任意 1 秒窗口内最大输入数；并击显示击中数（击/秒），串击显示 keydown 数（键/秒） |
| 串击对数 `near_pairs` | 同一击内先松后按的键对，用于观察"没并住"的情况 |

### 左右手与手指

| 手 | 键 |
| --- | --- |
| 左手 | `` ` 1 2 3 4 5 q w e r t a s d f g z x c v b `` |
| 右手 | `6 7 8 9 0 y u i o p h j k l ; n m , . / - = [ ] ' \` |
| 空格 | `space`（拇指） |

这是 QWERTY 物理键位映射，和具体输入法方案无关。

## 3. 跟打指标

| 名称 | 公式 / 含义 |
| --- | --- |
| 速度 `speed` | 正确字数 / 有效用时 × 60，单位字/分 |
| WPM | `speed / 5` |
| 击键 `jijian` | **击数** / 有效用时。并击/外接 hook 模式一击可含 2–6 键，仍只算 1 击；普通串击一击就是 1 键 |
| 码长 `machang` | **击数** / 已输入字数。并击模式常用单位是击/字，而不是物理键/字 |
| 键数 `keys` | 物理 keydown 总数；用于均击和键位热力，不直接参与击键/码长 |
| 均击 `avg_keys_per_stroke` | 键数 / 击数，即平均每一击按了几个键 |
| 键准 `key_accuracy` | 正确输入事件 / 全部输入事件 |
| 正确率 `accuracy` | 最终文本中正确位置数 / 目标长度 |
| 连击 `max_combo` | 连续正确字符数的最大值；打错或退格会断开 |
| 回改 `huigai` | 删除的字符中原本正确的位置数 |
| 退格 `backspaces` | Backspace 总次数 |
| 回车 `huiche` | Enter 次数 |
| 错字 `wrong` | 最终文本与目标不一致的位置数 |
| 打词 `daci` | 外接输入法：同一组连续上屏字符 ≥2 时计一个词；内置码表：一次上屏的多字词 |
| 打词率 `daci_rate` | 打词字符数 / 目标字数 |
| 文本模式 | hook 不可用时，键位/并击/码长显示为“—”；多字上屏仍可计入打词 |

暂停时间会从有效用时中扣除。

> 例：一次测试 156 字、128 个并击、181 击、496 个物理键、用时 92.9 秒。
> 码长 = 181 / 156 = **1.16 击/字**；击键 = 181 / 92.9 = **1.95 击/秒**；
> 键数仍是 496，均击 = 496 / 181 = **2.74 键/击**。

### 文本模式（外部输入法）

如果检测到输入法直接注入 Unicode 字符（`VK_PACKET`/无扫描码），程序会标记 `text_only=true`：

- 速度、正确率、连击、字数、回改、退格仍然有效；
- **并击、键位、码长、均击、峰击、键数显示为“—”**，不写入伪造的 0；
- **打词**仍按“同一组连续上屏字符 ≥2”统计，不需要词库；
- 历史记录里 `chord_stats.available=false`，`reason="external_ime_text"`；
- 要记录物理键数据，需要底层键盘 hook 正常工作；`--no-hook` 或 hook 被拦截时只能跟打文本。

## 4. 当量指标（便于跨输入法比较）

取相邻 keydown 的时间差（0–2000ms）：

```text
equiv_interval_ms = mean(gaps)
equiv_jijian      = 1000 / equiv_interval_ms
span_s            = last_key_t - first_key_t
equiv_keys        = span_s * 1000 / equiv_interval_ms
equiv_machang     = equiv_keys / 已输入字数
rhythm_cv         = std(gaps) / mean(gaps)
```

它们回答的是"如果每个键间隔都一样，等效于多少键/秒、多少码长"，避免不同输入法的按键密度影响直接比较。

## 5. 落盘字段

`hyper_compatible.db` 中的一次会话是 Python `dict`，主要字段：

```python
{
    "speed": 123.45,
    "jijian": 4.21,
    "machang": 2.89,
    "jianzhun": 98.2,          # 键准
    "length": 300,
    "jianshu": 867,             # 键数
    "huigai": 3,
    "tuige": 11,
    "huiche": 0,
    "wrong": 0,
    "daci": 42,
    "daci_rate": 55.3,
    "max_combo": 88,
    "key_press_count": {"a": 40, "s": 22, "space": 30},
    "finger_press_counts": {"index": 300, "middle": 120, ...},
    "pace_timeline": [(0.12, 1), (0.25, 2)],
    "equivalent_interval_ms": 180.2,
    "equivalent_jijian": 5.55,
    "equivalent_keys": 720.0,
    "equivalent_machang": 2.4,
    "equivalent_rhythm_cv": 0.31,
    "sticky": 37,              # 本项目的并击数
    "chords": [ ... ],         # 仅并击
    "strokes": [ ... ],        # 全部击
    "chord_stats": { ... },    # 汇总
    "chord_gap_ms": 60,        # 本次分析阈值，便于复现
    "chord_max_span_ms": 120,
    "article": "...",
    "title": "...",
    "time": 123.4,
    "mode": "chord",
    "scheme": "空明码宏版",
    "replay_data": [ ... ],    # 原始按键事件
}
```

单个击的 JSON 结构：

```json
{
  "id": 12,
  "start_t": 4.102,
  "end_t": 4.171,
  "keys": ["j", "k"],
  "keys_display": "jk",
  "n_keys": 2,
  "span_ms": 6.0,
  "hold_ms": 69.0,
  "overlap": true,
  "is_chord": true,
  "hand": "right",
  "both_hands": false,
  "left_keys": 0,
  "right_keys": 2,
  "space_keys": 0,
  "codes": ["J", "K"],
  "committed": "进步"
}
```

## 6. 边界与诚实性

- 控制台 API 不提供每条记录的硬件时间戳；Windows 后端在读取队列时打时间戳，键盘重叠仍是精确的，但极短的按下间隔可能被轮询粒度量化。
- 并击阈值是**分析参数**，不是作弊判定。不同设备/轴体/指法可能适合不同阈值。
- 本程序不做反作弊或成绩认证；`jianzhun` 等字段是本地练习统计。
- 非 Windows 后端没有 keyup，并击重叠会标为"有限"，不应把其并击数据与其他平台直接比较。
