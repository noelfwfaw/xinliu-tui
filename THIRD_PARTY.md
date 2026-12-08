# Third-party notices / 第三方说明

本项目是独立实现，仓库中**不包含**任何第三方输入法、跟打器的源代码、词库、
键位表、文章、图片、字体或音效素材。

程序可以按用户指定的位置**只读**加载用户自己已有的速录宝格式文件（例如
`MasterDit.shp` 词库与 `zf/*键位*.txt` 键位表），用于互操作。这些文件不会
被复制、修改或随本项目分发。是否拥有这些文件的使用权由用户自行确认。

参考产品名称仅用于说明兼容目标和界面布局习惯，本项目与它们没有隶属关系。

## Runtime dependency

- [Rich](https://github.com/Textualize/rich) — MIT License. Used for terminal
  rendering, layout, tables and SVG export.

## Interaction inspiration

- [dazitui](https://github.com/JackTheMico/dazitui) (MIT) — inspiration for the
  clickable function bar, article browser, session history and key-layout
  visualization. No source code or data from that project is bundled here.

## Interoperability formats

- A pickle export named `hyper_compatible.db` mirrors field names used by
  Hyper-style local history records so existing analysis scripts can read the
  session, with additional `chords` / `chord_stats` fields.
- The optional chord input engine understands the common
  `code word1 word2` dictionary layout and `chord=code` key maps used by
  several Chinese stenography tools. The reader lives in
  `xinliu_tui/schemes/` and contains no bundled dictionary data.

If you believe a file in this repository infringes your rights, please open an
issue with the file path and the relevant details.
