"""WebKit-based translation panel with settings."""

import objc
import Quartz
import json
from AppKit import (
    NSWindow,
    NSColor,
    NSScreen,
    NSMakeRect,
    NSWindowCollectionBehaviorCanJoinAllSpaces,
    NSWindowCollectionBehaviorStationary,
    NSWindowStyleMaskTitled,
    NSWindowStyleMaskClosable,
    NSBackingStoreBuffered,
    NSWindow,
)
from Foundation import NSObject, NSURL
import WebKit
from WebKit import WKWebView, WKWebViewConfiguration
from PyObjCTools import AppHelper

from config import (
    OVERLAY_OPACITY, SOURCE_LANGUAGES, TARGET_LANGUAGES, MODELS, normalize_model,
    SUBTITLE_TEXT_SIZES, normalize_text_size,
    load_config, save_config,
)
from providers.openai import REALTIME_VOICES, realtime_voice

SCREEN_SAVER_LEVEL = 1000
WIDTH = 460
HEIGHT = 820


def _current_system_volume():
    """System output volume as 0-100, for the panel slider's initial position."""
    try:
        import subprocess
        out = subprocess.run(
            ["osascript", "-e", "output volume of (get volume settings)"],
            capture_output=True, text=True, timeout=2)
        return max(0, min(100, int(out.stdout.strip())))
    except Exception:
        return 70


def _build_html(config, env=None):
    quality_names = {3: "Premium", 2: "Enhanced", 1: "Default"}
    env = env or {"local_supported": False, "local_models": [], "system_voices": []}
    source_options = ""
    for name, locale in SOURCE_LANGUAGES.items():
        sel = "selected" if locale == config.get("source_locale", "en-US") else ""
        source_options += f'<option value="{locale}" {sel}>{name}</option>'

    target_options = ""
    for name, code in TARGET_LANGUAGES.items():
        sel = "selected" if code == config.get("target_lang", "tr") else ""
        target_options += f'<option value="{code}" {sel}>{name}</option>'

    openai_key = config.get("openai_api_key", "")
    gemini_key = config.get("gemini_api_key", "")
    anthropic_key = config.get("anthropic_api_key", "")
    provider = config.get("translation_provider", "openai")
    tts_provider = config.get("tts_provider", "piper")
    tts_speed = config.get("tts_speed", 1.0)
    text_size = normalize_text_size(config.get("subtitle_text_size", "medium"))
    text_size_px = SUBTITLE_TEXT_SIZES[text_size]
    # OpenAI voices come from the Realtime API; a saved Speech API voice
    # (e.g. "nova") shows as the voice it is mapped to.
    chosen_openai = realtime_voice(config.get("tts_voice", ""))
    openai_voice_options = "".join(
        '<option value="%s"%s>%s</option>' % (
            v, " selected" if v == chosen_openai else "",
            v.capitalize() + (" (recommended)" if v in ("marin", "cedar") else ""))
        for v in REALTIME_VOICES)

    local_prov_option = ""
    if env.get("local_supported"):
        sel = "selected" if provider == "local" else ""
        local_prov_option = f'<option value="local" {sel}>On-device (free)</option>'
    model_labels = {m["id"]: m["label"] for m in env.get("local_models", [])}
    local_info = {m["id"]: {"status": m["status"], "warn": m["warn"]}
                  for m in env.get("local_models", [])}

    voices = env.get("system_voices", [])
    chosen_voice = config.get("tts_voice_system", "")
    system_voice_options = ""
    for v in voices:
        sel = "selected" if v["id"] == chosen_voice else ""
        label = f'{v["name"]} ({quality_names.get(v["quality"], "Default")})'
        system_voice_options += f'<option value="{v["id"]}" {sel}>{label}</option>'
    if voices and max(v["quality"] for v in voices) >= 2:
        voice_hint = ""
    else:
        voice_hint = ("For a more natural voice: System Settings › Accessibility › "
                      "Spoken Content › System Voice › Manage Voices, then pick an "
                      "Enhanced or Premium voice.")

    return """<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
* { margin: 0; padding: 0; box-sizing: border-box; }
html, body { height: 100%%; }
:root { --msg-font-size: %(text_size_px)spx; }
body {
    background: transparent;
    font-family: -apple-system, BlinkMacSystemFont, 'SF Pro Text', sans-serif;
    color: #e6eadf;
    display: flex;
    flex-direction: column;
    border-radius: 12px;
    overflow: hidden;
}
body::-webkit-scrollbar { width: 4px; }
body::-webkit-scrollbar-track { background: transparent; }
body::-webkit-scrollbar-thumb { background: rgba(255,255,255,0.12); border-radius: 2px; }

/* Header */
#header {
    flex-shrink: 0;
    background: rgba(255,255,255,0.03);
    border-radius: 12px 12px 0 0;
}
#header-row1 {
    display: flex;
    align-items: center;
    padding: 8px 10px 4px;
}
#header-row1 .app-title {
    color: #5cc070;
    font-size: 12px;
    font-weight: 600;
    white-space: nowrap;
}
#header-row1 .spacer { flex: 1; }
#header-row1 .btn {
    background: rgba(255,255,255,0.07);
    border: none;
    color: rgba(255,255,255,0.5);
    font-size: 10px;
    padding: 3px 8px;
    border-radius: 4px;
    cursor: pointer;
    white-space: nowrap;
    margin-left: 4px;
}
#header-row1 .btn:hover { background: rgba(255,255,255,0.15); color: #fff; }
#header-row1 .btn-close {
    color: #ff5f57;
}
#header-row1 .btn-close:hover {
    background: #ff5f57;
    color: #000;
}

#header-row2 {
    display: flex;
    align-items: center;
    gap: 6px;
    padding: 2px 10px 7px;
    border-bottom: 1px solid rgba(255,255,255,0.06);
}
#header-row2 select {
    background: rgba(255,255,255,0.07);
    border: 1px solid rgba(255,255,255,0.1);
    color: #ccc;
    font-size: 11px;
    padding: 3px 6px;
    border-radius: 5px;
    outline: none;
}
#header-row2 select:focus { border-color: #5cc070; }
#header-row2 .arrow { color: rgba(255,255,255,0.3); font-size: 12px; }
#header-row2 .source-preview {
    color: rgba(255,255,255,0.18);
    font-size: 9px;
    flex: 1;
    text-align: right;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}

/* Audio bar — pinned above the transcript so controls stay reachable
   while text scrolls underneath */
#audiobar {
    flex-shrink: 0;
    display: flex;
    align-items: center;
    gap: 6px;
    padding: 6px 10px;
    background: rgba(255,255,255,0.04);
    border-bottom: 1px solid rgba(255,255,255,0.06);
}
#audiobar .ab-btn {
    background: rgba(255,255,255,0.07);
    border: none;
    color: rgba(255,255,255,0.55);
    font-size: 10px;
    padding: 4px 8px;
    border-radius: 5px;
    cursor: pointer;
    white-space: nowrap;
}
#audiobar .ab-btn.on { background: rgba(92,192,112,0.22); color: #7fd694; }
#audiobar select {
    background: rgba(255,255,255,0.07);
    border: 1px solid rgba(255,255,255,0.1);
    color: #ccc;
    font-size: 10px;
    padding: 3px 5px;
    border-radius: 5px;
    outline: none;
    width: auto;
}
#audiobar .ab-lbl {
    color: rgba(255,255,255,0.3);
    font-size: 9px;
    white-space: nowrap;
}
#audiobar input[type=range] {
    flex: 1;
    min-width: 40px;
    padding: 0;
    accent-color: #5cc070;
}

/* Chat area */
#chat {
    flex: 1;
    overflow-y: auto;
    padding: 10px 16px 16px;
}

.msg {
    font-size: var(--msg-font-size, 15px);
    line-height: 1.65;
    font-weight: 400;
    color: #e2e6da;
    margin-bottom: 10px;
    padding: 10px 14px;
    background: rgba(255,255,255,0.035);
    border-radius: 10px;
    border-left: 3px solid rgba(92, 192, 112, 0.25);
    animation: fadeIn 0.3s ease;
}
.msg.old {
    color: rgba(200, 205, 190, 0.6);
    border-left-color: rgba(92, 192, 112, 0.12);
    background: rgba(255,255,255,0.02);
}
.msg.new {
    color: #e8ecdf;
    border-left-color: #5cc070;
    background: rgba(92, 192, 112, 0.08);
    animation: fadeIn 0.4s ease;
}
@keyframes fadeIn {
    from { opacity: 0; transform: translateY(5px); }
    to { opacity: 1; transform: translateY(0); }
}

.empty {
    color: rgba(255,255,255,0.25);
    font-size: 14px;
    text-align: center;
    padding: 40px 20px;
}

/* Settings modal */
#settings-overlay {
    display: none;
    position: fixed;
    inset: 0;
    background: rgba(0,0,0,0.72);
    backdrop-filter: blur(6px);
    -webkit-backdrop-filter: blur(6px);
    z-index: 100;
    justify-content: center;
    align-items: center;
    animation: ovFade 0.18s ease;
}
@keyframes ovFade { from { opacity: 0; } to { opacity: 1; } }
#settings-overlay.show { display: flex; }
#settings-box {
    background: linear-gradient(180deg, #1e1e27 0%%, #16161d 100%%);
    border-radius: 16px;
    padding: 22px 22px 18px;
    width: 400px;
    max-height: 94vh;
    overflow-y: auto;
    border: 1px solid rgba(255,255,255,0.1);
    box-shadow: 0 24px 60px rgba(0,0,0,0.55);
    animation: boxRise 0.22s cubic-bezier(.2,.8,.2,1);
}
@keyframes boxRise { from { transform: translateY(12px) scale(.98); opacity: 0; } to { transform: none; opacity: 1; } }
#settings-box::-webkit-scrollbar { width: 6px; }
#settings-box::-webkit-scrollbar-thumb { background: rgba(255,255,255,0.14); border-radius: 3px; }
#settings-box h3 {
    color: #fff; font-size: 16px; font-weight: 600; margin-bottom: 4px;
    display: flex; align-items: center; gap: 7px;
}
#settings-box .subtitle { color: rgba(255,255,255,0.4); font-size: 11px; margin-bottom: 16px; }
/* Section cards */
.section {
    background: rgba(255,255,255,0.03);
    border: 1px solid rgba(255,255,255,0.06);
    border-radius: 12px;
    padding: 10px 14px 12px;
    margin-bottom: 10px;
}
.section-title {
    color: #5cc070; font-size: 10px; font-weight: 700;
    letter-spacing: 0.7px; text-transform: uppercase;
    margin-bottom: 8px;
}
#settings-box label { color: rgba(255,255,255,0.55); font-size: 11px; display: block; margin-top: 11px; margin-bottom: 5px; }
.section > label:first-of-type, .section .section-title + label { margin-top: 0; }
#settings-box input, #settings-box select {
    width: 100%%;
    background: rgba(255,255,255,0.06);
    border: 1px solid rgba(255,255,255,0.1);
    color: #eee;
    font-size: 13px;
    padding: 9px 11px;
    border-radius: 8px;
    outline: none;
    transition: border-color 0.15s, background 0.15s;
}
#settings-box input:hover, #settings-box select:hover { background: rgba(255,255,255,0.09); }
#settings-box input:focus, #settings-box select:focus {
    border-color: #5cc070; background: rgba(92,192,112,0.06);
}
#settings-box input[type=range] { padding: 0; }
.hidden { display: none !important; }
/* Toggle row */
.toggle-row {
    display: flex; align-items: center; justify-content: space-between;
    margin-top: 4px;
}
.toggle-row .tl { color: rgba(255,255,255,0.8); font-size: 12px; }
.toggle-row .tl small { display: block; color: rgba(255,255,255,0.35); font-size: 10px; margin-top: 1px; }
.switch { position: relative; width: 40px; height: 22px; flex-shrink: 0; }
.switch input { display: none; }
.slider {
    position: absolute; inset: 0; cursor: pointer;
    background: rgba(255,255,255,0.15); border-radius: 22px; transition: 0.2s;
}
.slider:before {
    content: ""; position: absolute; height: 16px; width: 16px;
    left: 3px; top: 3px; background: #fff; border-radius: 50%%; transition: 0.2s;
}
.switch input:checked + .slider { background: #5cc070; }
.switch input:checked + .slider:before { transform: translateX(18px); }
.switch input:disabled + .slider { opacity: 0.35; cursor: not-allowed; }
#settings-box .btns { display: flex; gap: 10px; margin-top: 18px; }
#settings-box .btns button {
    flex: 1; padding: 10px; border-radius: 9px; border: none;
    font-size: 13px; font-weight: 600; cursor: pointer; transition: 0.15s;
}
.btn-save { background: #5cc070; color: #0a0a0a; }
.btn-save:hover { background: #6cd47f; }
.btn-cancel { background: rgba(255,255,255,0.08); color: #bbb; }
.btn-cancel:hover { background: rgba(255,255,255,0.14); }
</style>
</head>
<body>

<div id="header">
    <div id="header-row1">
        <span class="app-title">Live Translator</span>
        <span class="spacer"></span>
        <button class="btn" id="ttsBtn" onclick="toggleTTS()">TTS Off</button>
        <button class="btn" onclick="openSettings()">⚙</button>
        <button class="btn" onclick="clearChat()">Clear</button>
        <button class="btn btn-close" onclick="closeApp()">✕</button>
    </div>
    <div id="header-row2">
        <select id="sourceLang" onchange="changeLang()">
            %(source_options)s
        </select>
        <span class="arrow">→</span>
        <select id="targetLang" onchange="changeLang()">
            %(target_options)s
        </select>
        <span class="source-preview" id="source"></span>
    </div>
</div>

<iframe id="dragFrame" style="display:none"></iframe>

<!-- Audio bar: live controls, no round trip through Settings -->
<div id="audiobar">
    <button id="abTts" class="ab-btn" onclick="toggleTTS()">🔊 Voice</button>
    <select id="abVoice" onchange="abVoiceChange()" title="Voice provider">
        <option value="system" %(ab_system)s>System</option>
        <option value="piper" %(ab_piper)s>Piper</option>
        <option value="openai" %(ab_openai)s>OpenAI</option>
        <option value="gemini" %(ab_gemini)s>Gemini</option>
    </select>
    <span class="ab-lbl">Voice</span>
    <input type="range" id="abLevel" min="10" max="100" value="%(ab_level)s"
           oninput="abLevelChange(this.value)" title="Translation loudness">
    <span class="ab-lbl">System</span>
    <input type="range" id="abSys" min="0" max="100" value="%(ab_sys)s"
           oninput="abSysChange(this.value)" title="System volume">
</div>

<div id="chat">
    <div class="empty">Listening...</div>
</div>

<!-- Settings Modal -->
<div id="settings-overlay">
    <div id="settings-box">
        <h3>⚙ Settings</h3>
        <div class="subtitle">Translation provider, models and voice</div>

        <div class="section">
            <div class="section-title">Translation</div>
            <label>Provider</label>
            <select id="providerSelect" onchange="onProviderChange()">
                %(local_prov_option)s
                <option value="openai" %(openai_prov_sel)s>OpenAI</option>
                <option value="gemini" %(gemini_prov_sel)s>Google Gemini</option>
                <option value="claude" %(claude_prov_sel)s>Anthropic Claude</option>
            </select>
            <div id="openaiKeyRow">
                <label>OpenAI API Key</label>
                <input type="password" id="openaiKeyInput" value="%(openai_key)s" placeholder="sk-proj-…">
            </div>
            <div id="geminiKeyRow">
                <label>Gemini API Key</label>
                <input type="password" id="geminiKeyInput" value="%(gemini_key)s" placeholder="AIza…">
            </div>
            <div id="anthropicKeyRow">
                <label>Anthropic API Key</label>
                <input type="password" id="anthropicKeyInput" value="%(anthropic_key)s" placeholder="sk-ant-…">
            </div>
            <label>Model</label>
            <select id="modelSelect" onchange="updateLocalInfo()"></select>
            <div id="localModelRow">
                <div id="localModelStatus" style="font-size:11px;margin-top:6px;color:rgba(255,255,255,0.6);"></div>
                <div id="localModelWarn" style="font-size:11px;margin-top:4px;color:#e0a000;"></div>
                <div style="font-size:11px;margin-top:4px;color:rgba(255,255,255,0.45);">Free, runs on this Mac. Nothing is sent to an AI service.</div>
                <button id="deleteModelBtn" class="btn-cancel" style="margin-top:8px;padding:6px 12px;font-size:11px;" onclick="deleteLocalModel()">Delete model</button>
            </div>
        </div>

        <div class="section">
            <div class="section-title">Display</div>
            <label>Subtitle text size</label>
            <select id="textSizeSelect">
                <option value="small" %(text_small_sel)s>Small</option>
                <option value="medium" %(text_medium_sel)s>Medium</option>
                <option value="large" %(text_large_sel)s>Large</option>
            </select>
        </div>

        <div class="section">
            <div class="section-title">Text-to-Speech</div>
            <label>Voice provider</label>
            <select id="ttsProvider" onchange="onTtsProviderChange()">
                <option value="system" %(system_tts_sel)s>System voice (free)</option>
                <option value="piper" %(piper_sel)s>Piper — offline, free</option>
                <option value="openai" %(openai_tts_sel)s>OpenAI — natural</option>
                <option value="gemini" %(gemini_tts_sel)s>Gemini — natural</option>
            </select>
            <div id="systemVoiceRow">
                <label>System voice</label>
                <select id="systemVoice">
                    <option value="">Best available</option>
                    %(system_voice_options)s
                </select>
                <div style="font-size:11px;margin-top:6px;color:rgba(255,255,255,0.45);">%(voice_hint)s</div>
            </div>
            <div id="openaiVoiceRow">
                <label>OpenAI voice</label>
                <select id="ttsVoice">
                    %(openai_voice_options)s
                </select>
            </div>
            <label>Speed — <span id="speedVal">%(tts_speed)sx</span></label>
            <input type="range" id="ttsSpeed" min="0.5" max="2.0" step="0.1" value="%(tts_speed)s"
                oninput="document.getElementById('speedVal').textContent=this.value+'x'">
        </div>

        <div class="section">
            <div class="section-title">Realtime</div>
            <div class="toggle-row">
                <span class="tl">Realtime audio mode
                    <small id="realtimeHint">Lower latency — streams audio to the cloud</small>
                </span>
                <label class="switch">
                    <input type="checkbox" id="realtimeToggle" %(realtime_checked)s onchange="onRealtimeChange()">
                    <span class="slider"></span>
                </label>
            </div>
            <div id="realtimeWarn" style="display:%(realtime_warn_display)s;color:#e0a000;font-size:11px;margin-top:8px;line-height:1.4;">
                ⚠️ Audio is sent to the cloud. On-device STT is disabled. Takes effect after restart.
            </div>
        </div>

        <div class="btns">
            <button class="btn-cancel" onclick="closeSettings()">Cancel</button>
            <button class="btn-save" onclick="saveSettings()">Save</button>
        </div>
        <div style="margin-top:14px;text-align:center;color:rgba(255,255,255,0.25);font-size:10px;">
            © 2025 Umut Çetinkaya — <a href="#" style="color:rgba(92,192,112,0.6);text-decoration:none;" onclick="location.href='app://openURL?url=https://umutcetinkaya.com';return false;">umutcetinkaya.com</a>
        </div>
    </div>
</div>

<script>
let firstMsg = true;

const MODELS = %(models_json)s;
const CURRENT_MODEL = %(current_model_json)s;
const MODEL_LABELS = %(model_labels_json)s;
const DEFAULT_LOCAL_MODEL = %(default_local_model_json)s;
const LOCAL_INFO = %(local_info_json)s;
function updateLocalInfo() {
    const info = LOCAL_INFO[document.getElementById('modelSelect').value] || {status: '', warn: ''};
    document.getElementById('localModelStatus').textContent = info.status;
    document.getElementById('localModelWarn').textContent = info.warn;
    document.getElementById('deleteModelBtn').classList.toggle('hidden', info.status.indexOf('Ready') !== 0);
}
function deleteLocalModel() {
    const m = document.getElementById('modelSelect').value;
    location.href = 'app://deleteLocalModel?model=' + encodeURIComponent(m);
    if (LOCAL_INFO[m]) { LOCAL_INFO[m].status = 'Not downloaded'; }
    updateLocalInfo();
}
function populateModels() {
    const provider = document.getElementById('providerSelect').value;
    const sel = document.getElementById('modelSelect');
    sel.innerHTML = '';
    const list = MODELS[provider] || [];
    // A saved model from another provider would leave the first entry
    // selected; for the free mode that is the least accurate model.
    const want = list.indexOf(CURRENT_MODEL) >= 0 ? CURRENT_MODEL
        : (provider === 'local' ? DEFAULT_LOCAL_MODEL : list[0]);
    list.forEach(function(m) {
        const o = document.createElement('option');
        o.value = m; o.textContent = MODEL_LABELS[m] || m;
        if (m === want) o.selected = true;
        sel.appendChild(o);
    });
}
function onProviderChange() {
    const provider = document.getElementById('providerSelect').value;
    // Show the relevant API key field, hide the others
    document.getElementById('openaiKeyRow').classList.toggle('hidden', provider !== 'openai');
    document.getElementById('geminiKeyRow').classList.toggle('hidden', provider !== 'gemini');
    document.getElementById('anthropicKeyRow').classList.toggle('hidden', provider !== 'claude');
    document.getElementById('localModelRow').classList.toggle('hidden', provider !== 'local');
    // Realtime is only available with OpenAI
    const rt = document.getElementById('realtimeToggle');
    const hint = document.getElementById('realtimeHint');
    if (provider === 'openai') {
        rt.disabled = false;
        hint.textContent = 'Lower latency — streams audio to the cloud';
    } else {
        rt.checked = false;
        rt.disabled = true;
        hint.textContent = provider === 'claude'
            ? 'Not available — Anthropic has no audio API'
            : 'Available with OpenAI provider';
        document.getElementById('realtimeWarn').style.display = 'none';
    }
    populateModels();
    updateLocalInfo();
}

function onRealtimeChange() {
    const on = document.getElementById('realtimeToggle').checked;
    document.getElementById('realtimeWarn').style.display = on ? 'block' : 'none';
}

function onTtsProviderChange() {
    // OpenAI voice selection only matters for OpenAI TTS
    const tts = document.getElementById('ttsProvider').value;
    document.getElementById('openaiVoiceRow').classList.toggle('hidden', tts !== 'openai');
    document.getElementById('systemVoiceRow').classList.toggle('hidden', tts !== 'system');
}

function addMessage(text) {
    const chat = document.getElementById('chat');
    if (firstMsg) {
        chat.innerHTML = '';
        firstMsg = false;
    }
    const div = document.createElement('div');
    div.className = 'msg';
    div.textContent = text;
    chat.appendChild(div);
    // Smooth scroll to bottom
    chat.scrollTo({ top: chat.scrollHeight, behavior: 'smooth' });
}

function updateSource(text) {
    document.getElementById('source').textContent = text;
}

let lastTranslation = '';

function replaceAll(text) {
    const chat = document.getElementById('chat');
    firstMsg = false;

    // Compare old and new text — find common prefix
    let commonLen = 0;
    const minLen = Math.min(lastTranslation.length, text.length);
    for (let i = 0; i < minLen; i++) {
        if (lastTranslation[i] === text[i]) commonLen = i + 1;
        else break;
    }

    const oldPart = text.substring(0, commonLen);
    const newPart = text.substring(commonLen);

    chat.innerHTML = '';

    // Old part — dimmed messages
    if (oldPart.trim()) {
        const oldParas = oldPart.split('\\n').filter(p => p.trim());
        oldParas.forEach(p => {
            const div = document.createElement('div');
            div.className = 'msg old';
            div.textContent = p.trim();
            chat.appendChild(div);
        });
    }

    // New part — highlighted
    if (newPart.trim()) {
        const newParas = newPart.split('\\n').filter(p => p.trim());
        newParas.forEach(p => {
            const div = document.createElement('div');
            div.className = 'msg new';
            div.textContent = p.trim();
            chat.appendChild(div);
        });
    }

    lastTranslation = text;
    chat.scrollTo({ top: chat.scrollHeight, behavior: 'smooth' });
}

function clearChat() {
    document.getElementById('chat').innerHTML = '<div class="empty">Listening...</div>';
    firstMsg = true;
    location.href = 'app://clear';
}

function closeApp() {
    location.href = 'app://close';
}

function toggleTTS() {
    location.href = 'app://toggleTTS';
}

function setTTSState(on) {
    const btn = document.getElementById('ttsBtn');
    btn.textContent = on ? 'TTS On' : 'TTS Off';
    btn.style.color = on ? '#5cc070' : '';
    const ab = document.getElementById('abTts');
    if (ab) {
        ab.textContent = on ? '🔊 Voice' : '🔇 Voice';
        ab.classList.toggle('on', on);
    }
}

// Drag — drag window from header area
let dragging = false;

document.getElementById('header').addEventListener('mousedown', function(e) {
    if (e.target.tagName === 'BUTTON' || e.target.tagName === 'SELECT' || e.target.tagName === 'OPTION') return;
    dragging = true;
    location.href = 'app://dragStart?x=' + e.screenX + '&y=' + e.screenY;
});

document.addEventListener('mousemove', function(e) {
    if (!dragging) return;
    // Throttle via iframe to prevent URL navigation conflicts
    const f = document.getElementById('dragFrame');
    f.src = 'app://dragMove?x=' + e.screenX + '&y=' + e.screenY;
});

document.addEventListener('mouseup', function(e) {
    if (dragging) {
        dragging = false;
        location.href = 'app://dragEnd';
    }
});

function changeLang() {
    const src = document.getElementById('sourceLang').value;
    const tgt = document.getElementById('targetLang').value;
    location.href = 'app://changeLang?source=' + encodeURIComponent(src) + '&target=' + encodeURIComponent(tgt);
}

function openSettings() {
    document.getElementById('settings-overlay').classList.add('show');
}

function applyTextSize(px) {
    document.documentElement.style.setProperty('--msg-font-size', px + 'px');
}

function closeSettings() {
    document.getElementById('settings-overlay').classList.remove('show');
}

function saveSettings() {
    const provider = document.getElementById('providerSelect').value;
    const openaiKey = document.getElementById('openaiKeyInput').value;
    const geminiKey = document.getElementById('geminiKeyInput').value;
    const anthropicKey = document.getElementById('anthropicKeyInput').value;
    const model = document.getElementById('modelSelect').value;
    const ttsProvider = document.getElementById('ttsProvider').value;
    const ttsSpeed = document.getElementById('ttsSpeed').value;
    const ttsVoice = document.getElementById('ttsVoice').value;
    location.href = 'app://saveSettings?provider=' + encodeURIComponent(provider)
        + '&openaiKey=' + encodeURIComponent(openaiKey)
        + '&geminiKey=' + encodeURIComponent(geminiKey)
        + '&anthropicKey=' + encodeURIComponent(anthropicKey)
        + '&model=' + encodeURIComponent(model)
        + '&ttsProvider=' + encodeURIComponent(ttsProvider)
        + '&ttsSpeed=' + encodeURIComponent(ttsSpeed)
        + '&ttsVoice=' + encodeURIComponent(ttsVoice)
        + '&systemVoice=' + encodeURIComponent(document.getElementById('systemVoice').value)
        + '&textSize=' + encodeURIComponent(document.getElementById('textSizeSelect').value)
        + '&realtime=' + (document.getElementById('realtimeToggle').checked ? '1' : '0');
    closeSettings();
}

function abVoiceChange() {
    const v = document.getElementById('abVoice').value;
    location.href = 'app://setTtsProvider?name=' + encodeURIComponent(v);
}

function abLevelChange(v) {
    location.href = 'app://setSpeechLevel?level=' + encodeURIComponent(v);
}

function abSysChange(v) {
    location.href = 'app://setSystemVolume?level=' + encodeURIComponent(v);
}

function initSettings() {
    onProviderChange();      // key rows + realtime state + models
    onTtsProviderChange();   // OpenAI voice visibility
}
document.addEventListener('DOMContentLoaded', initSettings);
initSettings();
</script>
</body>
</html>""" % {
        "source_options": source_options,
        "target_options": target_options,
        "openai_prov_sel": "selected" if provider == "openai" else "",
        "gemini_prov_sel": "selected" if provider == "gemini" else "",
        "claude_prov_sel": "selected" if provider == "claude" else "",
        "ab_system": "selected" if tts_provider == "system" else "",
        "ab_piper": "selected" if tts_provider == "piper" else "",
        "ab_openai": "selected" if tts_provider == "openai" else "",
        "ab_gemini": "selected" if tts_provider == "gemini" else "",
        "ab_level": int(float(config.get("speech_level", 0.92)) * 100),
        "ab_sys": _current_system_volume(),
        "openai_key": openai_key,
        "gemini_key": gemini_key,
        "anthropic_key": anthropic_key,
        "system_tts_sel": "selected" if tts_provider == "system" else "",
        "piper_sel": "selected" if tts_provider == "piper" else "",
        "openai_tts_sel": "selected" if tts_provider == "openai" else "",
        "gemini_tts_sel": "selected" if tts_provider == "gemini" else "",
        "tts_speed": tts_speed,
        "openai_voice_options": openai_voice_options,
        "models_json": json.dumps(MODELS),
        "model_labels_json": json.dumps(model_labels, ensure_ascii=False),
        "local_info_json": json.dumps(local_info, ensure_ascii=False),
        "default_local_model_json": json.dumps(env.get("default_local_model", "")),
        "local_prov_option": local_prov_option,
        "system_voice_options": system_voice_options,
        "voice_hint": voice_hint,
        "current_model_json": json.dumps(normalize_model(
            config.get("model", ""), config.get("translation_provider", "openai"))),
        "realtime_checked": "checked" if config.get("realtime_mode") else "",
        "realtime_warn_display": "block" if config.get("realtime_mode") else "none",
        "text_size_px": text_size_px,
        "text_small_sel": "selected" if text_size == "small" else "",
        "text_medium_sel": "selected" if text_size == "medium" else "",
        "text_large_sel": "selected" if text_size == "large" else "",
    }


class _NavDelegate(NSObject):
    """WKNavigationDelegate — intercepts app:// URLs."""

    _overlay = None

    def webView_decidePolicyForNavigationAction_decisionHandler_(self, webview, action, handler):
        url = action.request().URL().absoluteString()

        if url.startswith("app://"):
            handler(0)
            import urllib.parse
            parsed = urllib.parse.urlparse(url)
            action_name = parsed.netloc
            params = dict(urllib.parse.parse_qsl(parsed.query))
            safe = {k: ("***" if "key" in k.lower() else v) for k, v in params.items()}
            print(f"[Bridge] {action_name} {safe}")
            self.handleAction_params_(action_name, params)
        else:
            handler(1)

    def handleAction_params_(self, action, params):
        o = self._overlay
        if not o:
            return
        if action == "changeLang" and o._on_lang_change:
            o._on_lang_change(params.get("source", "en-US"), params.get("target", "tr"))
        elif action == "saveSettings":
            o._save_settings(
                params.get("provider", "openai"),
                params.get("openaiKey", ""),
                params.get("geminiKey", ""),
                params.get("anthropicKey", ""),
                params.get("model", "gpt-6-luna"),
                params.get("ttsProvider", "piper"),
                params.get("ttsSpeed", "1.0"),
                params.get("ttsVoice", "marin"),
                params.get("realtime", "0"),
                params.get("systemVoice", ""),
                params.get("textSize", "medium"),
            )
        elif action == "deleteLocalModel":
            o._delete_local_model(params.get("model", ""))
        elif action == "setTtsProvider" and o._on_audio_control:
            o._on_audio_control("provider", params.get("name", "piper"))
        elif action == "setSpeechLevel" and o._on_audio_control:
            o._on_audio_control("level", params.get("level", "92"))
        elif action == "setSystemVolume" and o._on_audio_control:
            o._on_audio_control("system", params.get("level", "70"))
        elif action == "clear" and o._on_clear:
            o._on_clear()
        elif action == "close" and o._on_close:
            o._on_close()
        elif action == "toggleTTS" and o._on_toggle_tts:
            o._on_toggle_tts()
        elif action == "dragStart":
            o._drag_start(float(params.get("x", 0)), float(params.get("y", 0)))
        elif action == "dragMove":
            o._drag_move(float(params.get("x", 0)), float(params.get("y", 0)))
        elif action == "dragEnd":
            o._drag_end()


class _Updater(NSObject):
    _overlay = None
    def appendMessage_(self, text):
        if self._overlay:
            self._overlay._js("addMessage", text)
    def updateSource_(self, text):
        if self._overlay:
            self._overlay._js("updateSource", text)
    def replaceAll_(self, text):
        if self._overlay:
            self._overlay._js("replaceAll", text)
    def setTTSState_(self, flag):
        if self._overlay:
            self._overlay.set_tts_state(bool(flag))


class TranslationOverlay:

    def __init__(self, on_lang_change=None, on_settings_change=None, on_clear=None,
                 on_close=None, on_toggle_tts=None, on_audio_control=None):
        self._window = None
        self._webview = None
        self._on_lang_change = on_lang_change
        self._on_settings_change = on_settings_change
        self._on_clear = on_clear
        self._on_close = on_close
        self._on_toggle_tts = on_toggle_tts
        self._on_audio_control = on_audio_control
        self._config = load_config()
        self._updater = _Updater.alloc().init()
        self._updater._overlay = self

    def setup(self):
        screen = NSScreen.mainScreen()
        sf = screen.visibleFrame()

        x = sf.origin.x + sf.size.width - WIDTH - 16
        y = sf.origin.y + sf.size.height - HEIGHT - 16

        frame = NSMakeRect(x, y, WIDTH, HEIGHT)

        style = NSWindowStyleMaskTitled | NSWindowStyleMaskClosable
        self._window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            frame, style, NSBackingStoreBuffered, False
        )
        self._window.setLevel_(SCREEN_SAVER_LEVEL)
        self._window.setCollectionBehavior_(
            NSWindowCollectionBehaviorCanJoinAllSpaces
            | NSWindowCollectionBehaviorStationary
        )
        self._window.setOpaque_(False)
        self._window.setBackgroundColor_(
            NSColor.colorWithRed_green_blue_alpha_(0.07, 0.07, 0.09, 0.96)
        )
        self._window.setHasShadow_(True)
        self._window.setAlphaValue_(OVERLAY_OPACITY)
        self._window.setTitlebarAppearsTransparent_(True)
        self._window.setTitleVisibility_(1)  # hidden
        self._window.setMovable_(True)
        self._window.standardWindowButton_(0).setHidden_(True)
        self._window.standardWindowButton_(1).setHidden_(True)
        self._window.standardWindowButton_(2).setHidden_(True)
        from AppKit import NSWindowStyleMaskFullSizeContentView
        self._window.setStyleMask_(
            self._window.styleMask() | NSWindowStyleMaskFullSizeContentView
        )

        config = WKWebViewConfiguration.alloc().init()
        self._webview = WKWebView.alloc().initWithFrame_configuration_(
            NSMakeRect(0, 0, WIDTH, HEIGHT), config
        )

        self._nav_delegate = _NavDelegate.alloc().init()
        self._nav_delegate._overlay = self
        self._webview.setNavigationDelegate_(self._nav_delegate)
        self._webview.setValue_forKey_(False, "drawsBackground")
        self._window.setContentView_(self._webview)
        self._window.setMovableByWindowBackground_(False)

        import settings_env
        html = _build_html(self._config, settings_env.build(self._config))
        self._webview.loadHTMLString_baseURL_(html, None)

    def _js(self, func, arg):
        escaped = json.dumps(arg)
        js = f"{func}({escaped})"
        self._webview.evaluateJavaScript_completionHandler_(js, None)

    def _save_settings(self, provider, openai_key, gemini_key, anthropic_key,
                       model, tts_provider="piper", tts_speed="1.0",
                       tts_voice="marin", realtime="0", system_voice="",
                       text_size="medium"):
        # Start from what is on disk: speech on/off, the speech level and the
        # languages are saved elsewhere while the app runs, and the copy loaded
        # at startup would write their old values back.
        self._config = load_config()
        self._config["translation_provider"] = provider
        self._config["openai_api_key"] = openai_key
        self._config["gemini_api_key"] = gemini_key
        self._config["anthropic_api_key"] = anthropic_key
        self._config["model"] = model
        self._config["tts_provider"] = tts_provider
        self._config["tts_speed"] = float(tts_speed)
        self._config["tts_voice"] = tts_voice
        self._config["tts_voice_system"] = system_voice
        # Realtime is OpenAI-only: Anthropic has no audio API at all, and
        # Gemini's live-translate path is preview-tier.
        self._config["realtime_mode"] = (realtime == "1") and (provider == "openai")
        self._config["subtitle_text_size"] = normalize_text_size(text_size)
        save_config(self._config)
        print(f"[Overlay] Settings saved (provider: {provider}, model: {model})")
        # Resize the subtitles already on screen — no restart needed.
        self._js("applyTextSize", SUBTITLE_TEXT_SIZES[self._config["subtitle_text_size"]])
        if self._on_settings_change:
            self._on_settings_change(self._config)

    def _delete_local_model(self, repo):
        import model_store
        from local_models import LOCAL_MODELS
        if repo in LOCAL_MODELS.values():
            model_store.delete(repo)
            print(f"[Overlay] Deleted local model {repo}")

    def show(self):
        if self._window:
            self._window.orderFrontRegardless()

    def hide(self):
        if self._window:
            self._window.orderOut_(None)

    def is_visible(self):
        return self._window.isVisible() if self._window else False

    def get_config(self):
        return self._config

    def update_original_on_main_thread(self, text):
        display = text if len(text) <= 100 else "..." + text[-97:]
        self._updater.performSelectorOnMainThread_withObject_waitUntilDone_(
            "updateSource:", display, False
        )

    def update_text_on_main_thread(self, text):
        self._updater.performSelectorOnMainThread_withObject_waitUntilDone_(
            "appendMessage:", text, False
        )

    _drag_start_x = 0
    _drag_start_y = 0
    _drag_origin_x = 0
    _drag_origin_y = 0

    def _drag_start(self, x, y):
        self._drag_start_x = x
        self._drag_start_y = y
        origin = self._window.frame().origin
        self._drag_origin_x = origin.x
        self._drag_origin_y = origin.y

    def _drag_move(self, x, y):
        from AppKit import NSPoint
        dx = x - self._drag_start_x
        dy = self._drag_start_y - y
        new_origin = NSPoint(self._drag_origin_x + dx, self._drag_origin_y + dy)
        self._window.setFrameOrigin_(new_origin)

    def _drag_end(self):
        pass

    def set_tts_state(self, on):
        js = f"setTTSState({'true' if on else 'false'})"
        self._webview.evaluateJavaScript_completionHandler_(js, None)

    def set_tts_state_on_main_thread(self, on):
        self._updater.performSelectorOnMainThread_withObject_waitUntilDone_(
            "setTTSState:", bool(on), False
        )

    def replace_all_text(self, text):
        """Replace all chat content with updated translation."""
        self._updater.performSelectorOnMainThread_withObject_waitUntilDone_(
            "replaceAll:", text, False
        )

    def update_status_on_main_thread(self, status):
        pass
