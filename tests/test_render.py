from __future__ import annotations

import io
import unittest

from rich.cells import cell_len
from rich.console import Console

from xinliu_tui.articles import Article
from xinliu_tui.chords import ChordStats, ChordTracker
from xinliu_tui.config import Config
from xinliu_tui.events import KeyEvent
from xinliu_tui.render import _prompt_text, build_layout, wrap_positions
from xinliu_tui.state import AppState
from xinliu_tui.themes import get_palette, rich_theme
from xinliu_tui.typing import TypingSession


def make_state() -> AppState:
    cfg = Config().normalized()
    article = Article(title="渲染测试", text="abc def")
    session = TypingSession("abc def")
    tracker = ChordTracker(60, 120)
    for i, ch in enumerate("ab"):
        session.note_key(ch, 1.0 + i * 0.2)
        session.type_char(ch, 1.05 + i * 0.2)
    for i, ch in enumerate("ab"):
        tracker.feed(KeyEvent(i * 2 + 1, 1.0 + i * 0.2, True, 0, 0, ch, ch))
        tracker.feed(KeyEvent(i * 2 + 2, 1.3 + i * 0.2, False, 0, 0, ch, ch))
    st = ChordStats.compute(tracker.completed, session.key_times, 2, 60, 120)
    return AppState(
        article=article,
        segment="abc def",
        segment_index=0,
        segment_total=1,
        session=session,
        tracker=tracker,
        config=cfg,
        palette=get_palette(cfg.theme),
        stats=st,
        now=2.0,
    )


class RenderTests(unittest.TestCase):
    def render(self, state, width=110, height=34, overlay=None):
        state.overlay = overlay
        buf = io.StringIO()
        c = Console(
            file=buf,
            width=width,
            height=height,
            theme=rich_theme(state.palette),
            color_system=None,
            legacy_windows=False,
        )
        c.print(build_layout(state, width, height))
        return buf.getvalue()

    def test_main_screen(self):
        text = self.render(make_state())
        self.assertIn("速度", text)
        self.assertIn("并击", text)
        self.assertIn("打词", text)
        self.assertIn("跟打", text)
        self.assertIn("输入", text)

    def test_live_daci_metric(self):
        state = make_state()
        state.words_available = True
        state.session.daci_override = 3
        state.session.daci_chars_override = 7
        text = self.render(state)
        self.assertIn("打词率", text)
        self.assertIn("100.0", text)

    def test_results_screen(self):
        text = self.render(make_state(), height=38, overlay="results")
        self.assertIn("本段成绩", text)
        self.assertIn("并击数据", text)
        self.assertIn("一击 / 二击", text)

    def test_results_compact(self):
        text = self.render(make_state(), width=72, height=28, overlay="results")
        self.assertIn("本段成绩", text)
        self.assertIn("并击率", text)

    def test_panel_rows_are_configurable(self):
        from xinliu_tui.render import _panel_split

        cfg = Config().normalized()
        prompt, attempt = _panel_split(20, 6, cfg)
        self.assertEqual(prompt + attempt, 20)
        self.assertEqual(attempt, 6)
        cfg.input_rows = 8
        prompt, attempt = _panel_split(20, 6, cfg)
        self.assertEqual((prompt, attempt), (12, 8))
        cfg.input_rows = 0
        cfg.prompt_rows = 10
        prompt, attempt = _panel_split(20, 6, cfg)
        self.assertEqual((prompt, attempt), (10, 10))

    def test_history_columns(self):
        state = make_state()
        state.history = [
            {
                "started_at": "2026-01-01 00:00:00",
                "title": "历史",
                "speed": 100.0,
                "jijian": 2.0,
                "machang": 1.2,
                "chords": 3,
                "chord_rate": 50.0,
                "key_accuracy": 99.0,
                "length": 10,
                "daci": 4,
                "daci_available": True,
                "daci_rate": 40.0,
                "jianshu": 31,
            }
        ]
        text = self.render(state, width=120, height=38, overlay="history")
        for label in ("速度", "击键", "码长", "字数", "并击", "打词率", "键数"):
            self.assertIn(label, text)
        self.assertIn("40.0%", text)

    def test_random_overlay(self):
        state = make_state()
        state.library_articles = [state.article]
        text = self.render(state, width=120, height=34, overlay="random")
        self.assertIn("随机文段", text)
        self.assertIn("目标字数", text)
        self.assertIn("抽一段", text)
        actions = {h.action for h in state.hits}
        self.assertIn("random_adjust", actions)
        self.assertIn("random_web", actions)

    def test_web_overlay(self):
        state = make_state()
        state.web_url = "https://example.com/x"
        text = self.render(state, width=100, height=30, overlay="web")
        self.assertIn("网络文章", text)
        self.assertIn("example.com", text)
        self.assertIn("抓取", text)
        actions = {h.action for h in state.hits}
        self.assertIn("web_fetch", actions)
        self.assertIn("web_clear", actions)

    def test_totals_visible(self):
        state = make_state()
        state.history_totals = {"days": 3, "total": 1234, "today": 56}
        text = self.render(state, width=120, height=34)
        self.assertIn("今日", text)
        self.assertIn("1,234", text)
        self.assertIn("56 字", text)
        state.history = [
            {
                "started_at": "2026-01-01 00:00:00",
                "title": "历史",
                "speed": 100.0,
                "jijian": 2.0,
                "machang": 1.2,
                "chords": 3,
                "chord_rate": 50.0,
                "key_accuracy": 99.0,
                "length": 10,
            }
        ]
        text = self.render(state, width=120, height=38, overlay="history")
        self.assertIn("打字 3 天", text)
        self.assertIn("总 1,234 字", text)
        self.assertIn("今日 56 字", text)
        text = self.render(state, width=120, height=38, overlay="results")
        self.assertIn("总字数 1,234", text)

    def test_hint_title_and_dict_overlay(self):
        state = make_state()
        state.segment = "一下"
        state.session = TypingSession("一下")
        state.hint_words = {"一下": "y`", "我们": "Uw"}
        state.hint_max_len = 2
        state.hint_enabled = True
        text = self.render(state, width=120, height=34)
        self.assertIn("编码", text)
        self.assertIn("一下", text)
        header = next(
            (ln for ln in text.splitlines() if "[直打" in ln), ""
        )
        self.assertIn("编码", header)
        self.assertIn("一下 y`", header)
        state.hint_enabled = False
        text = self.render(state, width=120, height=34)
        self.assertNotIn("编码", text)

        state.dict_files = ["C:/dicts/kongmingmas.txt"]
        state.dict_dir = "C:/dicts"
        state.hint_name = "kongmingmas.txt"
        state.hint_enabled = True
        text = self.render(state, width=120, height=34, overlay="dicts")
        self.assertIn("编码词库", text)
        self.assertIn("kongmingmas.txt", text)
        actions = {h.action for h in state.hits}
        self.assertIn("dict_load", actions)
        self.assertIn("hint_toggle", actions)

    def test_word_colors_prefer_typed_styles(self):
        state = make_state()
        state.segment = "我们一起"
        state.session = TypingSession("我们一起")
        styles = {0: "word0", 1: "word0", 2: "word1", 3: "word1"}
        text = _prompt_text(
            state,
            2,
            4,
            10,
            prefix=False,
            is_current=False,
            word_styles=styles,
        )
        self.assertEqual(
            [span.style for span in text.spans], ["word1", "word1"]
        )

        for i, ch in enumerate("我们"):
            state.session.note_key(ch, 1.0 + i)
            state.session.type_char(ch, 1.0 + i)
        text = _prompt_text(
            state,
            0,
            2,
            10,
            prefix=False,
            is_current=False,
            word_styles=styles,
        )
        self.assertEqual(
            [span.style for span in text.spans], ["correct", "correct"]
        )

    def test_auto_pause_keeps_prompt_visible(self):
        state = make_state()
        state.paused = True
        state.auto_paused = True
        text = self.render(state, width=120, height=34)
        self.assertIn("自动暂停", text)
        self.assertIn("abc", text)
        self.assertIn("def", text)
        state.auto_paused = False
        text = self.render(state, width=120, height=34)
        self.assertIn("已暂停", text)

    def test_small_prompt_keeps_current_line_and_next(self):
        state = make_state()
        state.segment = (
            "某个瞬间，晓玲也觉得妈妈老了，白丝渐渐印满她的发丝，"
            "让人习以为常了。很多很多人都经历过，那由人类劣根性组合而成的怪异，"
            "阻碍着社会历史的发展，偏偏还有许多人将其奉为“艺术”以模透其规律而沾沾自喜，"
            "转而利用，毒害他人，"
        )
        state.article = Article(title="重拾·", text=state.segment)
        state.session = TypingSession(state.segment)
        state.session.type_text(state.segment[:93], 1.0)
        text = self.render(state, width=62, height=17)
        self.assertIn("沾沾自喜", text)
        self.assertIn("转而利用", text)

    def test_cjk_wrap_breaks_at_punctuation(self):
        text = (
            "某个瞬间，晓玲也觉得妈妈老了，白丝渐渐印满她的发丝，"
            "让人习以为常了。很多很多人都经历过，那由人类劣根性组合而成的怪异，"
            "阻碍着社会历史的发展，偏偏还有许多人将其奉为“艺术”以模透其规律而沾沾自喜，"
            "转而利用，毒害他人，"
        )
        for width in (50, 56, 62, 68):
            lines = [text[a:b] for a, b in wrap_positions(text, width)]
            for line in lines:
                self.assertLessEqual(cell_len(line), width)
            self.assertTrue(
                any(line.endswith(("，", "。", "、", "；")) for line in lines[:-1])
            )
            self.assertFalse(any(line.endswith("组合而") for line in lines))

    def test_article_setup_overlay(self):
        state = make_state()
        state.pending_article = Article(
            "长篇小说", "正文" * 100, category="book", article_id="novel"
        )
        state.pending_full = False
        state.pending_size = 100
        state.pending_total = 2
        text = self.render(state, width=120, height=38, overlay="article_setup")
        self.assertIn("开始文章", text)
        self.assertIn("一次打全文", text)
        self.assertIn("分段", text)
        self.assertIn("100字", text)
        self.assertIn("开始", text)
        actions = {h.action for h in state.hits}
        for action in ("article_mode", "article_size", "article_start"):
            self.assertIn(action, actions)

    def test_prompt_selection_highlight_and_geometry(self):
        state = make_state()
        text = self.render(state, width=120, height=38)
        self.assertIn("拖动选字", text)
        self.assertTrue(state.prompt_geom["rows"])
        state.selection_anchor = 0
        state.selection_focus = 2
        selected = _prompt_text(
            state,
            0,
            3,
            40,
            prefix=False,
            is_current=False,
            selection=state.selection_range(),
        )
        self.assertEqual(
            [span.style for span in selected.spans],
            ["selected", "selected", "selected"],
        )

    def test_history_strip_and_detail(self):
        state = make_state()
        state.history = [
            {
                "started_at": "2026-01-01 00:00:00",
                "title": "历史",
                "speed": 100.0,
                "jijian": 4.0,
                "machang": 1.1,
                "length": 80,
                "time": 60.0,
                "huigai": 1,
                "tuige": 2,
                "key_accuracy": 99.0,
                "daci_rate": 50.0,
                "daci_available": True,
            }
        ]
        text = self.render(state, width=120, height=38)
        self.assertIn("历史成绩", text)
        for label in ("速度", "击键", "码长", "字数", "用时", "回改", "退格", "键准", "打词", "详情"):
            self.assertIn(label, text)
        self.assertIn("history_detail", {h.action for h in state.hits})

        state.history_detail = state.history[0]
        text = self.render(state, width=120, height=38, overlay="detail")
        self.assertIn("成绩详情", text)
        self.assertIn("回改", text)
        self.assertIn("退格", text)
        self.assertIn("100.00 字/分", text)

    def test_help_screen(self):
        text = self.render(make_state(), overlay="help")
        self.assertIn("统计口径", text)

    def test_narrow(self):
        text = self.render(make_state(), width=72, height=28)
        self.assertIn("速度", text)
        self.assertIn("并击", text)

    def test_article_overlay(self):
        state = make_state()
        from xinliu_tui.articles import ArticleLibrary

        state.articles = ArticleLibrary([]).list()
        text = self.render(state, height=38, overlay="articles")
        self.assertIn("文章", text)
        self.assertIn("A Quiet Keyboard", text)
        self.assertTrue(any(h.action == "article_open" for h in state.hits))

    def test_chord_overlay(self):
        state = make_state()
        text = self.render(state, height=38, overlay="chords")
        self.assertIn("并击明细", text)
        self.assertIn("键数分布", text)

    def test_text_only_results_are_not_fake_zeros(self):
        state = make_state()
        state.text_only = True
        state.session.text_only = True
        state.session.type_char("a", 1.0)
        text = self.render(state, height=38, overlay="results")
        self.assertIn("文本模式", text)
        self.assertIn("打词", text)
        self.assertIn("—", text)
        self.assertIn("并击数据（不可用）", text)


if __name__ == "__main__":
    unittest.main()
