"""Subtitle text size setting (#12): Small / Medium / Large.

overlay.py imports native macOS modules, so _build_html and _save_settings
are isolated from the file with AST, the way test_overlay_html.py and
test_settings_persistence.py already do. The live "resize while showing"
check needs the GUI; what is verified headlessly here is the wiring: the
size survives a save/load round trip, the rendered HTML carries the right
CSS variable and the right option selected, saveSettings sends it to Python,
and saving applies it to the panel immediately via applyTextSize.
"""

import ast
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), "src"))

import config
from config import (
    DEFAULTS, MODELS, OVERLAY_OPACITY, SOURCE_LANGUAGES, TARGET_LANGUAGES,
    SUBTITLE_TEXT_SIZES, normalize_model, normalize_text_size,
)
from providers.openai import REALTIME_VOICES, realtime_voice

_OVERLAY_PATH = os.path.join(
    os.path.dirname(os.path.dirname(__file__)), "src", "overlay.py"
)


# ---------- config ----------

def test_text_size_is_a_default():
    assert DEFAULTS["subtitle_text_size"] == "medium"
    assert SUBTITLE_TEXT_SIZES == {"small": 12, "medium": 15, "large": 19}


def test_normalize_text_size():
    assert normalize_text_size("small") == "small"
    assert normalize_text_size("large") == "large"
    assert normalize_text_size("huge") == "medium"
    assert normalize_text_size("") == "medium"
    assert normalize_text_size(None) == "medium"


def test_text_size_survives_a_save_load_round_trip(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CONFIG_PATH", str(tmp_path / "cfg.json"))
    cfg = config.load_config()
    cfg["subtitle_text_size"] = "large"
    config.save_config(cfg)
    assert config.load_config()["subtitle_text_size"] == "large"


def test_old_config_without_the_key_defaults_to_medium(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CONFIG_PATH", str(tmp_path / "cfg.json"))
    (tmp_path / "cfg.json").write_text(json.dumps({"model": "gpt-6-luna"}))
    assert config.load_config()["subtitle_text_size"] == "medium"


# ---------- rendered HTML ----------

def _load_build_html():
    tree = ast.parse(open(_OVERLAY_PATH, encoding="utf-8").read())
    wanted = ("_build_html", "_current_system_volume")
    fns = [n for n in tree.body
           if isinstance(n, ast.FunctionDef) and n.name in wanted]
    ns = {
        "json": json,
        "SOURCE_LANGUAGES": SOURCE_LANGUAGES,
        "TARGET_LANGUAGES": TARGET_LANGUAGES,
        "MODELS": MODELS,
        "normalize_model": normalize_model,
        "SUBTITLE_TEXT_SIZES": SUBTITLE_TEXT_SIZES,
        "normalize_text_size": normalize_text_size,
        "REALTIME_VOICES": REALTIME_VOICES,
        "realtime_voice": realtime_voice,
        "OVERLAY_OPACITY": OVERLAY_OPACITY,
    }
    exec(compile(ast.Module(body=fns, type_ignores=[]), "<overlay>", "exec"), ns)
    return ns["_build_html"]


def _config(**over):
    cfg = {
        "translation_provider": "openai",
        "openai_api_key": "", "gemini_api_key": "", "anthropic_api_key": "",
        "model": "gpt-6-luna", "tts_provider": "piper",
        "tts_speed": 1.0, "tts_voice": "marin", "realtime_mode": False,
    }
    cfg.update(over)
    return cfg


@pytest.fixture(scope="module")
def build_html():
    return _load_build_html()


@pytest.mark.parametrize("size,px", [("small", 12), ("medium", 15), ("large", 19)])
def test_rendered_css_variable_matches_the_setting(build_html, size, px):
    html = build_html(_config(subtitle_text_size=size))
    assert f"--msg-font-size: {px}px" in html
    assert f'value="{size}" selected' in html


def test_rendered_default_is_medium_15px(build_html):
    html = build_html(_config())
    assert "--msg-font-size: 15px" in html
    assert 'value="medium" selected' in html


def test_rendered_unknown_size_falls_back_to_medium(build_html):
    html = build_html(_config(subtitle_text_size="huge"))
    assert "--msg-font-size: 15px" in html
    assert 'value="medium" selected' in html


def test_messages_use_the_variable(build_html):
    assert ".msg {" in build_html(_config())
    assert "font-size: var(--msg-font-size, 15px)" in build_html(_config())


def test_save_settings_sends_the_size(build_html):
    html = build_html(_config())
    assert "textSize=" in html
    assert "applyTextSize" in html


# ---------- saving applies it immediately ----------

def _load_save_settings(load_config_fn, save_config_fn):
    tree = ast.parse(open(_OVERLAY_PATH, encoding="utf-8").read())
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "TranslationOverlay")
    fn = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == "_save_settings")
    ns = {
        "load_config": load_config_fn,
        "save_config": save_config_fn,
        "normalize_text_size": normalize_text_size,
        "SUBTITLE_TEXT_SIZES": SUBTITLE_TEXT_SIZES,
    }
    exec(compile(ast.Module(body=[fn], type_ignores=[]), _OVERLAY_PATH, "exec"), ns)
    return ns["_save_settings"]


class _FakeOverlay:
    """TranslationOverlay minus the window: records what _save_settings does."""

    def __init__(self, load_config_fn, save_config_fn):
        self._config = load_config_fn()
        self._js_calls = []
        self._on_settings_change = None
        self._save_settings = _load_save_settings(load_config_fn, save_config_fn)

    def _js(self, func, arg):
        self._js_calls.append((func, arg))

    def save(self, *args, **kwargs):
        return self._save_settings(self, *args, **kwargs)


def _base_args(**over):
    args = dict(provider="openai", openai_key="", gemini_key="", anthropic_key="",
                model="gpt-6-luna", tts_provider="piper", tts_speed="1.0",
                tts_voice="marin", realtime="0", system_voice="")
    args.update(over)
    return args


def test_save_persists_the_size_and_resizes_at_once():
    saved = []
    disk = {"subtitle_text_size": "medium"}

    def load_config_fn():
        return dict(disk)

    def save_config_fn(cfg):
        saved.append(dict(cfg))
        disk.update(cfg)

    overlay = _FakeOverlay(load_config_fn, save_config_fn)
    overlay.save(**_base_args(text_size="large"))
    assert saved[-1]["subtitle_text_size"] == "large"
    assert overlay._js_calls == [("applyTextSize", 19)]


def test_save_normalizes_an_unknown_size():
    saved = []
    overlay = _FakeOverlay(lambda: {}, lambda c: saved.append(dict(c)))
    overlay.save(**_base_args(text_size="huge"))
    assert saved[-1]["subtitle_text_size"] == "medium"
    assert overlay._js_calls == [("applyTextSize", 15)]


def test_save_without_a_size_keeps_medium():
    saved = []
    overlay = _FakeOverlay(lambda: {}, lambda c: saved.append(dict(c)))
    overlay.save(**_base_args())
    assert saved[-1]["subtitle_text_size"] == "medium"
    assert overlay._js_calls == [("applyTextSize", 15)]
