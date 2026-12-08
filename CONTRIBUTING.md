# 贡献指南

欢迎 issue 和 PR。请先确认：

1. **不要提交第三方素材**：词库、键位表、文章、字体、图片、音效、反编译代码都不要进仓库。需要测试互操作时，用 `tmp/` 或环境变量指向本机文件，并在 PR 里说明。
2. **保持数据口径稳定**：改动 `xinliu_tui/chords.py` 的字段或公式时，同步更新 `docs/METRICS.md`，并尽量避免破坏 `hyper_compatible.db` 的既有字段名。
3. **Windows 优先**：并击重叠依赖 keydown/keyup。非 Windows 回退只能提供有限的字符流统计，不要把两者混为一谈。
4. **测试**：

```bash
python -m unittest discover -s tests -v
python -m xinliu_tui --simulate chord --mode demo --snapshot snapshots/ci.txt
```

5. **风格**：Python 3.11+，类型标注优先，避免引入重量级依赖。TUI 相关代码尽量保持"无输入也能渲染"，方便快照测试。

提交 PR 前请确保：

- `python -m compileall -q xinliu_tui` 通过；
- 单元测试通过；
- 新增/修改的文案是原创的；
- 没有把个人路径、账号、密钥写进代码或配置。
