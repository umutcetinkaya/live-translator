"""Saving the session transcript (#13)."""

from datetime import datetime
from types import SimpleNamespace

from tests.test_pipeline_routing import _cleanup_native_mocks, pipeline_mod  # noqa: F401
from tests.test_translator_incremental import _make
from providers.base import ProviderError
from transcript import default_filename, format_transcript


# ---------- file contents ----------

def test_original_is_followed_by_its_translation():
    text = format_transcript([("We meet on Thursday.", "Perşembe buluşuyoruz."),
                              ("Bring a laptop.", "Dizüstü getir.")])
    assert text == ("We meet on Thursday.\nPerşembe buluşuyoruz.\n\n"
                    "Bring a laptop.\nDizüstü getir.\n")


def test_untranslated_part_is_written_as_original_only():
    assert format_transcript([("Hello.", "Merhaba."), ("and then", "")]) == (
        "Hello.\nMerhaba.\n\nand then\n")


def test_default_filename_has_no_characters_finder_rejects():
    assert default_filename(datetime(2026, 12, 28, 9, 40)) == "Transcript 2026-12-28 09.40.txt"


# ---------- pairs kept by the translator ----------

def test_empty_before_any_speech(monkeypatch):
    t, _ = _make(monkeypatch)
    assert t.transcript() == []


def test_each_piece_is_paired_with_its_source(monkeypatch):
    t, _ = _make(monkeypatch, ["Birinci.", "İkinci."])
    t.update_source("First one.")
    t._translate_pending()
    t.update_source("First one. Second one.")
    t._translate_pending()
    assert t.transcript() == [("First one.", "Birinci."), ("Second one.", "İkinci.")]


def test_words_not_translated_yet_are_included(monkeypatch):
    t, _ = _make(monkeypatch, ["Birinci."])
    t.update_source("First one.")
    t._translate_pending()
    t.update_source("First one. and now")
    assert t.transcript() == [("First one.", "Birinci."), ("and now", "")]


def test_failed_translation_keeps_the_original(monkeypatch):
    t, _ = _make(monkeypatch, [ProviderError("boom")])
    t.update_source("First one.")
    t._translate_pending()
    assert t.transcript() == [("First one.", "")]


def test_clear_empties_the_transcript(monkeypatch):
    t, _ = _make(monkeypatch, ["Birinci."])
    t.update_source("First one.")
    t._translate_pending()
    t.clear()
    assert t.transcript() == []


def test_rewritten_history_is_not_saved_twice(monkeypatch):
    t, _ = _make(monkeypatch, ["Birinci.", "İlk."])
    t.update_source("First one.")
    t._translate_pending()
    t.update_source("The first one.")
    t._translate_pending()
    assert t.transcript() == [("The first one.", "İlk.")]


def test_speech_skipped_during_model_download_is_kept(monkeypatch):
    t, _ = _make(monkeypatch, ["İkinci."])
    t.update_source("First one.")
    t.skip_backlog()
    t.update_source("First one. Second one.")
    t._translate_pending()
    assert t.transcript() == [("First one.", ""), ("Second one.", "İkinci.")]


# ---------- pipeline ----------

def test_realtime_mode_has_no_transcript():
    fake = SimpleNamespace(_realtime_mode=True,
                           _translator=SimpleNamespace(transcript=lambda: [("a", "b")]))
    assert pipeline_mod.TranslationPipeline.transcript(fake) == []


def test_pipeline_returns_the_translators_pairs():
    fake = SimpleNamespace(_realtime_mode=False,
                           _translator=SimpleNamespace(transcript=lambda: [("a", "b")]))
    assert pipeline_mod.TranslationPipeline.transcript(fake) == [("a", "b")]
