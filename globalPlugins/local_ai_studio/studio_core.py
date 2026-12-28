from __future__ import annotations
"""NVDA-accessible wxPython Code Editor + Local/Cloud AI Studio."""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request
import wx

OLLAMA_URL = "http://127.0.0.1:11434"
DEFAULT_MODEL = "qwen2.5-coder:1.5b"
DEFAULT_AIFT_URL = "https://api.aiforthai.in.th/pathumma-llm"
CONFIG_PATH = os.path.join(os.path.expanduser("~"), ".local_ai_studio_config.json")

PROVIDERS = [
    "Ollama (Offline - Free Unlimited)",
    "Google Gemini (API Key)",
    "AI for Thai - Pathumma (API Key)",
]

GEMINI_MODELS = [
    "gemini-3.1-flash-lite",
    "gemini-flash-latest",
    "gemini-3-flash-preview",
    "gemini-pro-latest",
    "gemini-3.1-pro-preview",
]

AIFT_MODELS = [
    "pathumma-llm",
]

RUN_LANGUAGES = [
    "Auto (File Ext / Detect)",
    "Python (.py)",
    "JavaScript / Node.js (.js)",
    "TypeScript (.ts)",
    "PowerShell (.ps1)",
    "Batch / CMD (.bat)",
    "VBScript (.vbs)",
    "HTML / Browser (.html)",
    "C - GCC (.c)",
    "C++ - G++ (.cpp)",
    "Java (.java)",
    "Go (.go)",
    "Rust (.rs)",
    "PHP (.php)",
    "Ruby (.rb)",
]

EXT_TO_LANG = {
    ".py": "Python (.py)",
    ".js": "JavaScript / Node.js (.js)",
    ".mjs": "JavaScript / Node.js (.js)",
    ".ts": "TypeScript (.ts)",
    ".ps1": "PowerShell (.ps1)",
    ".bat": "Batch / CMD (.bat)",
    ".cmd": "Batch / CMD (.bat)",
    ".vbs": "VBScript (.vbs)",
    ".html": "HTML / Browser (.html)",
    ".htm": "HTML / Browser (.html)",
    ".c": "C - GCC (.c)",
    ".cpp": "C++ - G++ (.cpp)",
    ".cc": "C++ - G++ (.cpp)",
    ".cxx": "C++ - G++ (.cpp)",
    ".java": "Java (.java)",
    ".go": "Go (.go)",
    ".rs": "Rust (.rs)",
    ".php": "PHP (.php)",
    ".rb": "Ruby (.rb)",
}

LANG_TO_EXT = {
    "Python (.py)": ".py",
    "JavaScript / Node.js (.js)": ".js",
    "TypeScript (.ts)": ".ts",
    "PowerShell (.ps1)": ".ps1",
    "Batch / CMD (.bat)": ".bat",
    "VBScript (.vbs)": ".vbs",
    "HTML / Browser (.html)": ".html",
    "C - GCC (.c)": ".c",
    "C++ - G++ (.cpp)": ".cpp",
    "Java (.java)": ".java",
    "Go (.go)": ".go",
    "Rust (.rs)": ".rs",
    "PHP (.php)": ".php",
    "Ruby (.rb)": ".rb",
}

PRESETS = {
    "Code Only (No Explanation)": (
        "Output ONLY valid, runnable code inside a single fenced code block. "
        "Do NOT include any explanation, greeting, or extra text before or after the code. "
        "If writing Python interactive apps, prefer wxPython GUI or sample values instead of input()."
    ),
    "Coding Assistant (Coder)": (
        "You are a concise, helpful coding assistant. "
        "Provide clean, working code in fenced code blocks and brief explanations in the user's language."
    ),
    "Debug & Fix Code (Debug)": (
        "You are an expert code debugger. Find bugs, explain the root cause briefly in the user's language, "
        "and provide the fixed code in a fenced code block."
    ),
    "General Q&A / Translate (General)": (
        "You are a helpful AI assistant. Answer clearly and concisely in the user's language."
    ),
}


def load_config() -> dict:
    """Load saved API keys and settings from user config file."""
    defaults: dict = {
        "gemini_api_key": "",
        "aiforthai_api_key": "",
        "aiforthai_url": DEFAULT_AIFT_URL,
        "custom_rules": (
            "When writing Python GUI apps, use wxPython with wx.StaticText labels before wx.TextCtrl for NVDA accessibility. "
            "Never pass label= to wx.TextCtrl. Use wx.adv.DatePickerCtrl for dates."
        ),
        "recent_files": [],
    }
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            for k in defaults:
                if k in data:
                    defaults[k] = data[k]
        except Exception:
            pass
    return defaults


def save_config(cfg: dict) -> None:
    """Persist API keys and settings to user config file."""
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def ensure_ollama_running() -> None:
    """Start `ollama serve` silently if port 11434 is not responding."""
    try:
        urllib.request.urlopen(f"{OLLAMA_URL}/api/tags", timeout=1.5).close()
        return
    except Exception:
        pass

    exe = os.path.join(
        os.environ.get("LOCALAPPDATA", ""), "Programs", "Ollama", "ollama.exe"
    )
    cmd = [exe if os.path.exists(exe) else "ollama", "serve"]
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
        )
    except Exception:
        pass


def fetch_ollama_models() -> list[str]:
    """Fetch installed Ollama model names."""
    try:
        with urllib.request.urlopen(f"{OLLAMA_URL}/api/tags", timeout=3) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        names = [m["name"] for m in data.get("models", []) if m.get("name")]
        return names or [DEFAULT_MODEL]
    except Exception:
        return [DEFAULT_MODEL]


def extract_code_blocks(text: str) -> str:
    """Extract fenced code blocks from markdown text, or return full text if none."""
    blocks = re.findall(r"```(?:[a-zA-Z0-9_+-]*)\n(.*?)```", text, flags=re.DOTALL)
    if blocks:
        return "\n\n".join(b.strip() for b in blocks if b.strip())
    return text.strip()


def set_clipboard(text: str) -> None:
    """Copy text to the Windows clipboard via wx.Clipboard."""
    if wx.TheClipboard.Open():
        try:
            wx.TheClipboard.SetData(wx.TextDataObject(text))
            wx.TheClipboard.Flush()
        finally:
            wx.TheClipboard.Close()


class ApiKeyDialog(wx.Dialog):
    """Accessible dialog for configuring Gemini & AI for Thai API Keys."""

    def __init__(self, parent: wx.Window, cfg: dict[str, str]) -> None:
        super().__init__(parent, title="API Key Settings (Google Gemini & AI for Thai)", size=(560, 320))
        panel = wx.Panel(self)
        sizer = wx.BoxSizer(wx.VERTICAL)

        sizer.Add(
            wx.StaticText(panel, label="Google Gemini API Key (Get free key at aistudio.google.com):"),
            0, wx.LEFT | wx.RIGHT | wx.TOP, 10,
        )
        self.gemini_ctrl = wx.TextCtrl(panel, value=cfg.get("gemini_api_key", ""))
        sizer.Add(self.gemini_ctrl, 0, wx.EXPAND | wx.ALL, 10)

        sizer.Add(
            wx.StaticText(panel, label="AI for Thai API Key (Get free key at aiforthai.in.th):"),
            0, wx.LEFT | wx.RIGHT, 10,
        )
        self.aift_ctrl = wx.TextCtrl(panel, value=cfg.get("aiforthai_api_key", ""))
        sizer.Add(self.aift_ctrl, 0, wx.EXPAND | wx.ALL, 10)

        sizer.Add(
            wx.StaticText(panel, label="AI for Thai Endpoint URL:"),
            0, wx.LEFT | wx.RIGHT, 10,
        )
        self.aift_url_ctrl = wx.TextCtrl(panel, value=cfg.get("aiforthai_url", DEFAULT_AIFT_URL))
        sizer.Add(self.aift_url_ctrl, 0, wx.EXPAND | wx.ALL, 10)

        btns = self.CreateButtonSizer(wx.OK | wx.CANCEL)
        sizer.Add(btns, 0, wx.ALIGN_RIGHT | wx.ALL, 10)
        panel.SetSizer(sizer)
        self.Centre()

    def get_values(self) -> dict[str, str]:
        return {
            "gemini_api_key": self.gemini_ctrl.GetValue().strip(),
            "aiforthai_api_key": self.aift_ctrl.GetValue().strip(),
            "aiforthai_url": self.aift_url_ctrl.GetValue().strip() or DEFAULT_AIFT_URL,
        }


class CustomRulesDialog(wx.Dialog):
    """Accessible dialog for teaching custom coding rules to the AI."""

    def __init__(self, parent: wx.Window, rules: str) -> None:
        super().__init__(parent, title="Custom AI Rules (Ctrl+R)", size=(580, 340))
        panel = wx.Panel(self)
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(
            wx.StaticText(panel, label="Rules sent to AI on every prompt (leave blank to disable):"),
            0, wx.ALL, 10,
        )
        self.rules_ctrl = wx.TextCtrl(panel, value=rules, style=wx.TE_MULTILINE)
        sizer.Add(self.rules_ctrl, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)
        btns = self.CreateButtonSizer(wx.OK | wx.CANCEL)
        sizer.Add(btns, 0, wx.ALIGN_RIGHT | wx.ALL, 10)
        panel.SetSizer(sizer)
        self.Centre()
        self.rules_ctrl.SetFocus()

    def get_rules(self) -> str:
        return self.rules_ctrl.GetValue().strip()


class LocalAIStudioFrame(wx.Frame):
    """Accessible wxPython Code Editor + Local & Cloud AI Assistant."""

    def __init__(self) -> None:
        super().__init__(
            None,
            title="Local AI Studio (Code Editor + Ollama / Gemini / AI for Thai) - by Wuttichai Sinlapachai",
            size=(1060, 760),
        )
        self.cfg = load_config()
        self.current_file: str | None = None
        self.attached_files: list[str] = []
        self.history: list[dict[str, str]] = []
        self.last_reply: str = ""
        self.cancel_flag = threading.Event()
        self.worker: threading.Thread | None = None

        self._build_menu()
        self._build_ui()
        self.Centre()
        ensure_ollama_running()
        self.on_provider_changed(None)

    def _build_menu(self) -> None:
        menubar = wx.MenuBar()

        file_menu = wx.Menu()
        m_new = file_menu.Append(wx.ID_NEW, "&New\tCtrl+N")
        m_open = file_menu.Append(wx.ID_OPEN, "&Open...\tCtrl+O")
        self.recent_menu = wx.Menu()
        file_menu.AppendSubMenu(self.recent_menu, "&Recent Files")
        m_save = file_menu.Append(wx.ID_SAVE, "&Save\tCtrl+S")
        m_saveas = file_menu.Append(wx.ID_SAVEAS, "Save &As...\tCtrl+Shift+S")
        file_menu.AppendSeparator()
        m_exit = file_menu.Append(wx.ID_EXIT, "E&xit\tAlt+F4")
        menubar.Append(file_menu, "&File")

        run_menu = wx.Menu()
        m_run = run_menu.Append(wx.ID_ANY, "&Run Code\tF5")
        m_run_term = run_menu.Append(wx.ID_ANY, "Run in &Terminal (Interactive input)\tShift+F5")
        menubar.Append(run_menu, "&Run")

        ai_menu = wx.Menu()
        m_send = ai_menu.Append(wx.ID_ANY, "&Send Prompt to AI\tCtrl+Enter")
        m_send_ed = ai_menu.Append(wx.ID_ANY, "Send &Editor Code to AI\tCtrl+E")
        m_attach = ai_menu.Append(wx.ID_ANY, "&Attach Code Files...\tCtrl+U")
        m_clear_att = ai_menu.Append(wx.ID_ANY, "Clear Attached &Files")
        m_apply = ai_menu.Append(wx.ID_ANY, "&Apply AI Code to Editor\tCtrl+Shift+A")
        m_copy_code = ai_menu.Append(wx.ID_ANY, "&Copy AI Code Only\tCtrl+Shift+C")
        m_clear = ai_menu.Append(wx.ID_ANY, "C&lear AI Chat\tCtrl+L")
        ai_menu.AppendSeparator()
        m_prov0 = ai_menu.Append(wx.ID_ANY, "Use &Ollama (Offline)\tCtrl+1")
        m_prov1 = ai_menu.Append(wx.ID_ANY, "Use &Google Gemini (API Key)\tCtrl+2")
        m_prov2 = ai_menu.Append(wx.ID_ANY, "Use AI for &Thai\tCtrl+3")
        ai_menu.AppendSeparator()
        m_rules = ai_menu.Append(wx.ID_ANY, "Custom AI &Rules...\tCtrl+R")
        m_keys = ai_menu.Append(wx.ID_ANY, "API &Key Settings (Gemini / AI for Thai)...\tCtrl+K")
        menubar.Append(ai_menu, "&AI")

        self.SetMenuBar(menubar)
        self._refresh_recent_menu()

        self.Bind(wx.EVT_MENU, self.on_new_file, m_new)
        self.Bind(wx.EVT_MENU, self.on_open_file, m_open)
        self.Bind(wx.EVT_MENU, self.on_save_file, m_save)
        self.Bind(wx.EVT_MENU, self.on_save_as, m_saveas)
        self.Bind(wx.EVT_MENU, lambda _e: self.Close(), m_exit)
        self.Bind(wx.EVT_MENU, self.on_run_code, m_run)
        self.Bind(wx.EVT_MENU, self.on_run_terminal, m_run_term)
        self.Bind(wx.EVT_MENU, self.on_send, m_send)
        self.Bind(wx.EVT_MENU, self.on_send_editor_to_ai, m_send_ed)
        self.Bind(wx.EVT_MENU, self.on_attach_files, m_attach)
        self.Bind(wx.EVT_MENU, self.on_clear_attached, m_clear_att)
        self.Bind(wx.EVT_MENU, self.on_apply_ai_code, m_apply)
        self.Bind(wx.EVT_MENU, self.on_copy_code, m_copy_code)
        self.Bind(wx.EVT_MENU, self.on_clear, m_clear)
        self.Bind(wx.EVT_MENU, lambda _e: self._select_provider(0), m_prov0)
        self.Bind(wx.EVT_MENU, lambda _e: self._select_provider(1), m_prov1)
        self.Bind(wx.EVT_MENU, lambda _e: self._select_provider(2), m_prov2)
        self.Bind(wx.EVT_MENU, self.on_open_custom_rules, m_rules)
        self.Bind(wx.EVT_MENU, self.on_open_api_keys, m_keys)

    def _build_ui(self) -> None:
        panel = wx.Panel(self)
        root = wx.BoxSizer(wx.VERTICAL)

        # Toolbar row 1: Provider, Model, Preset, API Key
        top1 = wx.BoxSizer(wx.HORIZONTAL)
        top1.Add(wx.StaticText(panel, label="Pro&vider:"), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 4)
        self.provider_choice = wx.Choice(panel, choices=PROVIDERS)
        self.provider_choice.SetSelection(0)
        self.provider_choice.Bind(wx.EVT_CHOICE, self.on_provider_changed)
        top1.Add(self.provider_choice, 0, wx.RIGHT, 8)

        top1.Add(wx.StaticText(panel, label="&Model:"), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 4)
        self.model_choice = wx.Choice(panel, choices=[DEFAULT_MODEL])
        self.model_choice.SetSelection(0)
        top1.Add(self.model_choice, 1, wx.RIGHT, 6)

        self.refresh_btn = wx.Button(panel, label="Refresh")
        self.refresh_btn.Bind(wx.EVT_BUTTON, self.on_provider_changed)
        top1.Add(self.refresh_btn, 0, wx.RIGHT, 8)

        top1.Add(wx.StaticText(panel, label="&Preset:"), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 4)
        self.preset_choice = wx.Choice(panel, choices=list(PRESETS.keys()))
        self.preset_choice.SetSelection(0)
        top1.Add(self.preset_choice, 0, wx.RIGHT, 8)

        keys_btn = wx.Button(panel, label="API Key Settings (Ctrl+K)")
        keys_btn.Bind(wx.EVT_BUTTON, self.on_open_api_keys)
        top1.Add(keys_btn, 0)
        root.Add(top1, 0, wx.EXPAND | wx.ALL, 8)

        # Toolbar row 2: File, Language & Run actions
        top2 = wx.BoxSizer(wx.HORIZONTAL)
        open_btn = wx.Button(panel, label="Open File (Ctrl+O)")
        open_btn.Bind(wx.EVT_BUTTON, self.on_open_file)
        top2.Add(open_btn, 0, wx.RIGHT, 6)

        save_btn = wx.Button(panel, label="Save (Ctrl+S)")
        save_btn.Bind(wx.EVT_BUTTON, self.on_save_file)
        top2.Add(save_btn, 0, wx.RIGHT, 10)

        top2.Add(wx.StaticText(panel, label="&Language:"), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 4)
        self.lang_choice = wx.Choice(panel, choices=RUN_LANGUAGES)
        self.lang_choice.SetSelection(0)
        top2.Add(self.lang_choice, 0, wx.RIGHT, 6)

        run_btn = wx.Button(panel, label="Run Code (F5)")
        run_btn.Bind(wx.EVT_BUTTON, self.on_run_code)
        top2.Add(run_btn, 0, wx.RIGHT, 6)

        term_btn = wx.Button(panel, label="Run in Terminal (Shift+F5)")
        term_btn.Bind(wx.EVT_BUTTON, self.on_run_terminal)
        top2.Add(term_btn, 0, wx.RIGHT, 6)

        rules_btn = wx.Button(panel, label="Custom Rules (Ctrl+R)")
        rules_btn.Bind(wx.EVT_BUTTON, self.on_open_custom_rules)
        top2.Add(rules_btn, 0)
        root.Add(top2, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

        # Code Editor section
        self.editor_label = wx.StaticText(panel, label="Code Editor (Untitled):")
        root.Add(self.editor_label, 0, wx.LEFT | wx.RIGHT, 8)

        mono_font = wx.Font(11, wx.FONTFAMILY_TELETYPE, wx.FONTSTYLE_NORMAL, wx.FONTWEIGHT_NORMAL)
        self.editor_ctrl = wx.TextCtrl(
            panel, style=wx.TE_MULTILINE | wx.HSCROLL
        )
        self.editor_ctrl.SetFont(mono_font)
        root.Add(self.editor_ctrl, 1, wx.EXPAND | wx.ALL, 8)

        # Attached files row + AI Prompt section
        attach_row = wx.BoxSizer(wx.HORIZONTAL)
        self.attach_btn = wx.Button(panel, label="Attach Files (Ctrl+U)")
        self.attach_btn.Bind(wx.EVT_BUTTON, self.on_attach_files)
        self.clear_attach_btn = wx.Button(panel, label="Clear Attached")
        self.clear_attach_btn.Bind(wx.EVT_BUTTON, self.on_clear_attached)
        self.attach_label = wx.StaticText(panel, label="Attached Files: None")
        attach_row.Add(self.attach_btn, 0, wx.RIGHT, 6)
        attach_row.Add(self.clear_attach_btn, 0, wx.RIGHT, 8)
        attach_row.Add(self.attach_label, 1, wx.ALIGN_CENTER_VERTICAL)
        root.Add(attach_row, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

        root.Add(
            wx.StaticText(panel, label="AI Prompt (Press Ctrl+Enter to Send):"),
            0,
            wx.LEFT | wx.RIGHT,
            8,
        )
        self.prompt_ctrl = wx.TextCtrl(
            panel, style=wx.TE_MULTILINE | wx.TE_PROCESS_ENTER, size=(-1, 75)
        )
        self.prompt_ctrl.SetFont(mono_font)
        self.prompt_ctrl.Bind(wx.EVT_KEY_DOWN, self.on_prompt_key)
        root.Add(self.prompt_ctrl, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

        # AI Action buttons
        btns = wx.BoxSizer(wx.HORIZONTAL)
        self.send_btn = wx.Button(panel, label="Send Prompt (Ctrl+Enter)")
        self.send_btn.Bind(wx.EVT_BUTTON, self.on_send)
        btns.Add(self.send_btn, 0, wx.RIGHT, 6)

        send_ed_btn = wx.Button(panel, label="Send Editor Code to AI (Ctrl+E)")
        send_ed_btn.Bind(wx.EVT_BUTTON, self.on_send_editor_to_ai)
        btns.Add(send_ed_btn, 0, wx.RIGHT, 6)

        apply_btn = wx.Button(panel, label="Apply AI Code to Editor (Ctrl+Shift+A)")
        apply_btn.Bind(wx.EVT_BUTTON, self.on_apply_ai_code)
        btns.Add(apply_btn, 0, wx.RIGHT, 6)

        self.stop_btn = wx.Button(panel, label="Stop")
        self.stop_btn.Enable(False)
        self.stop_btn.Bind(wx.EVT_BUTTON, self.on_stop)
        btns.Add(self.stop_btn, 0, wx.RIGHT, 6)

        copy_code_btn = wx.Button(panel, label="Copy Code")
        copy_code_btn.Bind(wx.EVT_BUTTON, self.on_copy_code)
        btns.Add(copy_code_btn, 0, wx.RIGHT, 6)

        clear_btn = wx.Button(panel, label="Clear Chat")
        clear_btn.Bind(wx.EVT_BUTTON, self.on_clear)
        btns.Add(clear_btn, 0)
        root.Add(btns, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)

        # Output / Terminal / AI Response section
        root.Add(
            wx.StaticText(panel, label="AI Response / Terminal Output (Use Up/Down Arrows to Read):"),
            0,
            wx.LEFT | wx.RIGHT,
            8,
        )
        self.output_ctrl = wx.TextCtrl(
            panel, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2
        )
        self.output_ctrl.SetFont(mono_font)
        root.Add(self.output_ctrl, 1, wx.EXPAND | wx.ALL, 8)

        panel.SetSizer(root)
        self.status_bar = self.CreateStatusBar()
        self.status_bar.SetStatusText("Ready (Code Editor + Local/Cloud AI)")
        self.editor_ctrl.SetFocus()

    def _update_editor_label(self) -> None:
        name = os.path.basename(self.current_file) if self.current_file else "Untitled"
        self.editor_label.SetLabel(f"Code Editor ({name}):")
        self.SetTitle(f"{name} - Local AI Studio (Ollama / Gemini / AI for Thai)")

    def on_open_api_keys(self, _event: wx.CommandEvent | None) -> None:
        with ApiKeyDialog(self, self.cfg) as dlg:
            if dlg.ShowModal() == wx.ID_OK:
                self.cfg.update(dlg.get_values())
                save_config(self.cfg)
                self.status_bar.SetStatusText("API keys saved.")

    def on_open_custom_rules(self, _event: wx.CommandEvent | None) -> None:
        with CustomRulesDialog(self, self.cfg.get("custom_rules", "")) as dlg:
            if dlg.ShowModal() == wx.ID_OK:
                self.cfg["custom_rules"] = dlg.get_rules()
                save_config(self.cfg)
                self.status_bar.SetStatusText("Custom AI rules saved.")

    def _add_recent_file(self, path: str) -> None:
        recents = [p for p in self.cfg.get("recent_files", []) if p != path]
        recents.insert(0, path)
        self.cfg["recent_files"] = recents[:8]
        save_config(self.cfg)
        self._refresh_recent_menu()

    def _refresh_recent_menu(self) -> None:
        for item in self.recent_menu.GetMenuItems():
            self.recent_menu.Delete(item)
        recents = self.cfg.get("recent_files", [])
        if not recents:
            empty = self.recent_menu.Append(wx.ID_ANY, "(No recent files)")
            empty.Enable(False)
            return
        for idx, path in enumerate(recents, start=1):
            item = self.recent_menu.Append(wx.ID_ANY, f"&{idx}. {os.path.basename(path)} ({path})")
            self.Bind(wx.EVT_MENU, lambda _e, p=path: self._load_file_path(p), item)

    def _load_file_path(self, path: str) -> None:
        if not os.path.exists(path):
            wx.MessageBox(f"File not found:\n{path}", "Error", wx.OK | wx.ICON_ERROR)
            return
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            self.editor_ctrl.SetValue(f.read())
        self.current_file = path
        self._update_editor_label()
        self._add_recent_file(path)
        self.status_bar.SetStatusText(f"Opened: {os.path.basename(path)}")
        self.editor_ctrl.SetFocus()

    def _resolve_python_exe(self, target_path: str | None) -> str:
        """Use project .venv python.exe if present in current or parent directory."""
        if target_path:
            folder = os.path.dirname(os.path.abspath(target_path))
            for base in (folder, os.path.dirname(folder)):
                for venv_name in (".venv", "venv"):
                    cand = os.path.join(base, venv_name, "Scripts", "python.exe")
                    if os.path.isfile(cand):
                        return cand
        return (shutil.which("python") or "python") if (getattr(sys, "frozen", False) or "nvda" in os.path.basename(sys.executable).lower()) else sys.executable

    def on_run_terminal(self, _event: wx.CommandEvent | None) -> None:
        code = self.editor_ctrl.GetValue()
        if not code.strip():
            wx.MessageBox("The editor is empty. Please enter code first.", "Notice", wx.OK | wx.ICON_INFORMATION)
            return
        if not self.current_file:
            self.on_save_as(None)
            if not self.current_file:
                return
        else:
            with open(self.current_file, "w", encoding="utf-8") as f:
                f.write(code)
        py_exe = self._resolve_python_exe(self.current_file)
        work_dir = os.path.dirname(self.current_file)
        subprocess.Popen(["cmd", "/k", py_exe, self.current_file], cwd=work_dir)
        self.status_bar.SetStatusText(f"Launched in Terminal: {os.path.basename(self.current_file)}")

    def _select_provider(self, idx: int) -> None:
        self.provider_choice.SetSelection(idx)
        self.on_provider_changed(None)

    def on_provider_changed(self, _event: wx.CommandEvent | None) -> None:
        idx = self.provider_choice.GetSelection()
        if idx == 0:
            models = fetch_ollama_models()
            self.refresh_btn.Enable(True)
        elif idx == 1:
            models = GEMINI_MODELS
            self.refresh_btn.Enable(False)
        else:
            models = AIFT_MODELS
            self.refresh_btn.Enable(False)

        current = self.model_choice.GetStringSelection()
        self.model_choice.Set(models)
        sel = models.index(current) if current in models else 0
        self.model_choice.SetSelection(sel)
        self.status_bar.SetStatusText(f"Provider selected: {PROVIDERS[idx]}")

    def on_new_file(self, _event: wx.CommandEvent | None) -> None:
        self.current_file = None
        self.editor_ctrl.SetValue("")
        self._update_editor_label()
        self.status_bar.SetStatusText("Created new file.")
        self.editor_ctrl.SetFocus()

    def on_open_file(self, _event: wx.CommandEvent | None) -> None:
        with wx.FileDialog(
            self,
            "Open Code File",
            wildcard=(
                "All Supported Code (*.py;*.js;*.ts;*.ps1;*.bat;*.cmd;*.vbs;*.html;*.c;*.cpp;*.java;*.go;*.rs;*.php;*.rb;*.txt;*.json)"
                "|*.py;*.js;*.ts;*.ps1;*.bat;*.cmd;*.vbs;*.html;*.c;*.cpp;*.java;*.go;*.rs;*.php;*.rb;*.txt;*.json"
                "|All files (*.*)|*.*"
            ),
            style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST,
        ) as dlg:
            if dlg.ShowModal() == wx.ID_CANCEL:
                return
            path = dlg.GetPath()
        self._load_file_path(path)

    def on_save_file(self, _event: wx.CommandEvent | None) -> None:
        if not self.current_file:
            self.on_save_as(None)
            return
        with open(self.current_file, "w", encoding="utf-8") as f:
            f.write(self.editor_ctrl.GetValue())
        self._add_recent_file(self.current_file)
        self.status_bar.SetStatusText(f"Saved: {os.path.basename(self.current_file)}")

    def on_save_as(self, _event: wx.CommandEvent | None) -> None:
        with wx.FileDialog(
            self,
            "Save File As",
            wildcard=(
                "Python (*.py)|*.py|JavaScript (*.js)|*.js|TypeScript (*.ts)|*.ts|"
                "PowerShell (*.ps1)|*.ps1|Batch (*.bat)|*.bat|HTML (*.html)|*.html|"
                "C (*.c)|*.c|C++ (*.cpp)|*.cpp|Java (*.java)|*.java|Go (*.go)|*.go|"
                "Rust (*.rs)|*.rs|PHP (*.php)|*.php|Ruby (*.rb)|*.rb|Text (*.txt)|*.txt|All files (*.*)|*.*"
            ),
            style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT,
        ) as dlg:
            if dlg.ShowModal() == wx.ID_CANCEL:
                return
            self.current_file = dlg.GetPath()
        self.on_save_file(None)
        self._update_editor_label()

    def _detect_language(self, code: str) -> str:
        """Resolve which language to run based on selector, file extension, or code content."""
        selected = self.lang_choice.GetStringSelection()
        if selected and selected != RUN_LANGUAGES[0]:
            return selected

        if self.current_file:
            ext = os.path.splitext(self.current_file)[1].lower()
            if ext in EXT_TO_LANG:
                return EXT_TO_LANG[ext]

        low = code.lstrip().lower()
        if low.startswith("<!doctype") or low.startswith("<html"):
            return "HTML / Browser (.html)"
        if low.startswith("@echo off") or low.startswith("rem "):
            return "Batch / CMD (.bat)"
        if "write-host" in low or low.startswith("$") and "echo " not in low:
            return "PowerShell (.ps1)"
        if "console.log(" in low or low.startswith("const ") or low.startswith("let "):
            return "JavaScript / Node.js (.js)"
        if "<?php" in low:
            return "PHP (.php)"
        if "#include" in low and ("std::" in code or "iostream" in low):
            return "C++ - G++ (.cpp)"
        if "#include" in low:
            return "C - GCC (.c)"
        if "public static void main" in code:
            return "Java (.java)"
        if "package main" in low and "func main(" in low:
            return "Go (.go)"
        if "fn main()" in low:
            return "Rust (.rs)"
        return "Python (.py)"

    def on_run_code(self, _event: wx.CommandEvent | None) -> None:
        code = self.editor_ctrl.GetValue()
        if not code.strip():
            wx.MessageBox("The editor is empty. Please enter code first.", "Notice", wx.OK | wx.ICON_INFORMATION)
            return

        lang = self._detect_language(code)
        ext = LANG_TO_EXT.get(lang, ".py")
        tmp_dir: str | None = None
        target_path = self.current_file

        if target_path and os.path.splitext(target_path)[1].lower() == ext:
            with open(target_path, "w", encoding="utf-8") as f:
                f.write(code)
        else:
            tmp_dir = tempfile.mkdtemp(prefix="local_ai_run_")
            filename = "Main.java" if ext == ".java" else f"run_script{ext}"
            if ext == ".java":
                m = re.search(r"public\s+class\s+(\w+)", code)
                if m:
                    filename = f"{m.group(1)}.java"
            target_path = os.path.join(tmp_dir, filename)
            with open(target_path, "w", encoding="utf-8") as f:
                f.write(code)

        if ext == ".html":
            os.startfile(target_path)
            self.output_ctrl.AppendText(f"\n=== Opened HTML in Browser ({os.path.basename(target_path)}) ===\n")
            self.status_bar.SetStatusText("Opened HTML in default browser.")
            return

        self.status_bar.SetStatusText(f"Running {lang}...")
        self.output_ctrl.AppendText(f"\n=== Run {lang} ({os.path.basename(target_path)}) ===\n")

        def _exec(cmd: list[str], cwd: str | None = None) -> subprocess.CompletedProcess[str]:
            return subprocess.run(
                cmd,
                cwd=cwd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
            )

        def _run() -> None:
            try:
                py_exe = self._resolve_python_exe(target_path)
                work_dir = os.path.dirname(target_path)
                if ext == ".py":
                    proc = _exec([py_exe, target_path], work_dir)
                elif ext == ".js":
                    proc = _exec(["node", target_path], work_dir)
                elif ext == ".ts":
                    proc = _exec(["npx", "--yes", "ts-node", target_path], work_dir)
                elif ext == ".ps1":
                    proc = _exec(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", target_path], work_dir)
                elif ext == ".bat":
                    proc = _exec(["cmd", "/c", target_path], work_dir)
                elif ext == ".vbs":
                    proc = _exec(["cscript", "//Nologo", target_path], work_dir)
                elif ext == ".php":
                    proc = _exec(["php", target_path], work_dir)
                elif ext == ".rb":
                    proc = _exec(["ruby", target_path], work_dir)
                elif ext == ".go":
                    proc = _exec(["go", "run", target_path], work_dir)
                elif ext in (".c", ".cpp", ".rs"):
                    compiler = {".c": "gcc", ".cpp": "g++", ".rs": "rustc"}[ext]
                    bin_path = os.path.join(work_dir, "program.exe")
                    comp = _exec([compiler, target_path, "-o", bin_path], work_dir)
                    if comp.returncode != 0:
                        wx.CallAfter(self._finish_run, lang, comp.stdout + comp.stderr, comp.returncode, tmp_dir)
                        return
                    proc = _exec([bin_path], work_dir)
                    proc_out = (comp.stdout + comp.stderr + proc.stdout + proc.stderr)
                    wx.CallAfter(self._finish_run, lang, proc_out, proc.returncode, tmp_dir)
                    return
                elif ext == ".java":
                    comp = _exec(["javac", target_path], work_dir)
                    if comp.returncode != 0:
                        wx.CallAfter(self._finish_run, lang, comp.stdout + comp.stderr, comp.returncode, tmp_dir)
                        return
                    cls_name = os.path.splitext(os.path.basename(target_path))[0]
                    proc = _exec(["java", "-cp", work_dir, cls_name], work_dir)
                else:
                    proc = _exec([py_exe, target_path], work_dir)

                out = proc.stdout + proc.stderr
                wx.CallAfter(self._finish_run, lang, out, proc.returncode, tmp_dir)
            except FileNotFoundError as exc:
                msg = f"Runtime/compiler not found on this PC ({exc.filename or 'executable missing'}). Please install it and ensure it is in PATH."
                wx.CallAfter(self._finish_run, lang, msg, -1, tmp_dir)
            except Exception as exc:
                wx.CallAfter(self._finish_run, lang, str(exc), -1, tmp_dir)

        threading.Thread(target=_run, daemon=True).start()

    def _finish_run(self, lang: str, output: str, code: int, tmp_dir: str | None) -> None:
        if tmp_dir and os.path.exists(tmp_dir):
            shutil.rmtree(tmp_dir, ignore_errors=True)
        self.output_ctrl.AppendText((output or "(No output)") + f"\n[Exit code: {code}]\n")
        self.status_bar.SetStatusText(f"{lang} finished (Exit code: {code})")
        self.output_ctrl.SetFocus()

    def on_prompt_key(self, event: wx.KeyEvent) -> None:
        if event.ControlDown() and event.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER):
            self.on_send(None)
            return
        event.Skip()

    def on_send_editor_to_ai(self, _event: wx.CommandEvent | None) -> None:
        sel = self.editor_ctrl.GetStringSelection().strip()
        code = sel or self.editor_ctrl.GetValue().strip()
        if not code:
            wx.MessageBox("The editor is empty.", "Notice", wx.OK | wx.ICON_INFORMATION)
            return
        user_note = self.prompt_ctrl.GetValue().strip() or "Please review, explain, and improve this code:"
        self.prompt_ctrl.SetValue(f"{user_note}\n\n```\n{code}\n```")
        self.on_send(None)

    def on_apply_ai_code(self, _event: wx.CommandEvent | None) -> None:
        if not self.last_reply:
            return
        self.editor_ctrl.SetValue(extract_code_blocks(self.last_reply))
        self.status_bar.SetStatusText("Applied AI code to editor.")
        self.editor_ctrl.SetFocus()

    def _update_attach_label(self) -> None:
        if not self.attached_files:
            self.attach_label.SetLabel("Attached Files: None")
        else:
            names = ", ".join(os.path.basename(p) for p in self.attached_files)
            self.attach_label.SetLabel(f"Attached ({len(self.attached_files)}): {names}")

    def on_attach_files(self, _event: wx.CommandEvent | None = None) -> None:
        wildcard = (
            "Code & Text files (*.py;*.js;*.ts;*.html;*.css;*.json;*.txt;*.md;*.bat;*.ps1)"
            "|*.py;*.js;*.ts;*.html;*.css;*.json;*.txt;*.md;*.bat;*.ps1|All files (*.*)|*.*"
        )
        with wx.FileDialog(
            self,
            "Select Code Files to Attach",
            wildcard=wildcard,
            style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST | wx.FD_MULTIPLE,
        ) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            paths = dlg.GetPaths()
        added = 0
        for p in paths:
            if p not in self.attached_files:
                self.attached_files.append(p)
                added += 1
        self._update_attach_label()
        self.status_bar.SetStatusText(
            f"Attached {added} file(s). Total attached: {len(self.attached_files)}."
        )

    def on_clear_attached(self, _event: wx.CommandEvent | None = None) -> None:
        self.attached_files.clear()
        self._update_attach_label()
        self.status_bar.SetStatusText("Cleared all attached files.")

    def _build_attached_context(self) -> tuple[str, list[str]]:
        if not self.attached_files:
            return "", []
        blocks: list[str] = []
        names: list[str] = []
        for path in self.attached_files:
            name = os.path.basename(path)
            names.append(name)
            try:
                with open(path, "r", encoding="utf-8", errors="replace") as f:
                    content = f.read()
            except OSError as exc:
                content = f"[Error reading file: {exc}]"
            blocks.append(f"--- Attached File: {name} ---\n```\n{content}\n```")
        return "\n\n".join(blocks), names

    def on_send(self, _event: wx.CommandEvent | None) -> None:
        if self.worker and self.worker.is_alive():
            return
        prompt = self.prompt_ctrl.GetValue().strip()
        if not prompt:
            wx.MessageBox("Please enter a prompt first.", "Notice", wx.OK | wx.ICON_INFORMATION)
            self.prompt_ctrl.SetFocus()
            return

        provider_idx = self.provider_choice.GetSelection()
        if provider_idx == 1 and not self.cfg.get("gemini_api_key"):
            wx.MessageBox("Please enter your Google Gemini API Key in API Key Settings (Ctrl+K).", "Notice", wx.OK | wx.ICON_INFORMATION)
            self.on_open_api_keys(None)
            return
        if provider_idx == 2 and not self.cfg.get("aiforthai_api_key"):
            wx.MessageBox("Please enter your AI for Thai API Key in API Key Settings (Ctrl+K).", "Notice", wx.OK | wx.ICON_INFORMATION)
            self.on_open_api_keys(None)
            return

        model = self.model_choice.GetStringSelection() or DEFAULT_MODEL
        preset_key = self.preset_choice.GetStringSelection()
        system_prompt = PRESETS[preset_key]
        selected_lang = self.lang_choice.GetStringSelection()
        if selected_lang and selected_lang != RUN_LANGUAGES[0]:
            system_prompt = f"{system_prompt}\n\nTarget programming language: {selected_lang}. Write the code strictly in {selected_lang}."
        custom_rules = self.cfg.get("custom_rules", "").strip()
        if custom_rules:
            system_prompt = f"{system_prompt}\n\nAdditional Rules:\n{custom_rules}"

        self.prompt_ctrl.SetValue("")
        self.cancel_flag.clear()
        self.send_btn.Enable(False)
        self.stop_btn.Enable(True)
        self.status_bar.SetStatusText("AI is thinking... Please wait.")

        attached_block, attached_names = self._build_attached_context()
        if attached_block:
            full_prompt = f"{prompt}\n\n{attached_block}"
            display_prompt = f"{prompt}\n[Attached: {', '.join(attached_names)}]"
        else:
            full_prompt = prompt
            display_prompt = prompt

        self.output_ctrl.AppendText(f"\n=== You ===\n{display_prompt}\n\n=== AI ({model}) ===\n")

        self.worker = threading.Thread(
            target=self._dispatch_ai,
            args=(provider_idx, model, system_prompt, full_prompt),
            daemon=True,
        )
        self.worker.start()

    def _dispatch_ai(
        self, provider_idx: int, model: str, system_prompt: str, user_prompt: str
    ) -> None:
        try:
            if provider_idx == 0:
                full_reply = self._call_ollama(model, system_prompt, user_prompt)
            elif provider_idx == 1:
                full_reply = self._call_gemini(model, system_prompt, user_prompt)
            else:
                full_reply = self._call_aiforthai(system_prompt, user_prompt)
            wx.CallAfter(self._finish_turn, user_prompt, full_reply, None)
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            wx.CallAfter(self._finish_turn, user_prompt, "", f"HTTP {exc.code}: {err_body}")
        except Exception as exc:
            wx.CallAfter(self._finish_turn, user_prompt, "", str(exc))

    def _call_ollama(self, model: str, system_prompt: str, user_prompt: str) -> str:
        messages = [{"role": "system", "content": system_prompt}]
        messages.extend(self.history[-8:])
        messages.append({"role": "user", "content": user_prompt})
        payload = json.dumps({"model": model, "messages": messages, "stream": True}).encode("utf-8")
        req = urllib.request.Request(
            f"{OLLAMA_URL}/api/chat",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        parts: list[str] = []
        with urllib.request.urlopen(req, timeout=180) as resp:
            for raw_line in resp:
                if self.cancel_flag.is_set():
                    break
                line = raw_line.decode("utf-8").strip()
                if not line:
                    continue
                chunk = json.loads(line)
                token = chunk.get("message", {}).get("content", "")
                if token:
                    parts.append(token)
                    wx.CallAfter(self.output_ctrl.AppendText, token)
                if chunk.get("done"):
                    break
        return "".join(parts).strip()

    def _call_gemini(self, model: str, system_prompt: str, user_prompt: str) -> str:
        api_key = self.cfg["gemini_api_key"]
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        contents = []
        for item in self.history[-6:]:
            role = "model" if item["role"] == "assistant" else "user"
            contents.append({"role": role, "parts": [{"text": item["content"]}]})
        contents.append({"role": "user", "parts": [{"text": user_prompt}]})
        payload = json.dumps(
            {
                "system_instruction": {"parts": [{"text": system_prompt}]},
                "contents": contents,
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            url, data=payload, headers={"Content-Type": "application/json"}, method="POST"
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        cands = data.get("candidates", [])
        text = ""
        if cands:
            parts = cands[0].get("content", {}).get("parts", [])
            text = "".join(p.get("text", "") for p in parts).strip()
        if text:
            wx.CallAfter(self.output_ctrl.AppendText, text)
        return text

    def _call_aiforthai(self, system_prompt: str, user_prompt: str) -> str:
        api_key = self.cfg["aiforthai_api_key"]
        url = self.cfg.get("aiforthai_url", DEFAULT_AIFT_URL)
        combined = f"{system_prompt}\n\n{user_prompt}"
        payload = json.dumps({"prompt": combined}).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=payload,
            headers={"Apikey": api_key, "Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        text = (
            data.get("response")
            or data.get("result")
            or data.get("text")
            or json.dumps(data, ensure_ascii=False, indent=2)
        )
        text = str(text).strip()
        if text:
            wx.CallAfter(self.output_ctrl.AppendText, text)
        return text

    def _finish_turn(
        self, user_prompt: str, full_reply: str, error: str | None
    ) -> None:
        self.output_ctrl.AppendText("\n")
        self.send_btn.Enable(True)
        self.stop_btn.Enable(False)

        if error:
            self.output_ctrl.AppendText(f"\n[Error: {error}]\n")
            self.status_bar.SetStatusText("Error connecting to AI.")
            return

        if full_reply:
            self.last_reply = full_reply
            self.history.append({"role": "user", "content": user_prompt})
            self.history.append({"role": "assistant", "content": full_reply})

        if self.cancel_flag.is_set():
            self.status_bar.SetStatusText("Stopped.")
        else:
            self.status_bar.SetStatusText("AI finished - ready to read in output box.")
            self.output_ctrl.SetFocus()

    def on_stop(self, _event: wx.CommandEvent) -> None:
        self.cancel_flag.set()
        self.status_bar.SetStatusText("Stopping...")

    def on_copy_code(self, _event: wx.CommandEvent | None) -> None:
        if not self.last_reply:
            return
        set_clipboard(extract_code_blocks(self.last_reply))
        self.status_bar.SetStatusText("Code copied to clipboard.")

    def on_clear(self, _event: wx.CommandEvent | None) -> None:
        self.history.clear()
        self.last_reply = ""
        self.output_ctrl.SetValue("")
        self.status_bar.SetStatusText("Chat cleared.")
        self.prompt_ctrl.SetFocus()


def main() -> None:
    app = wx.App(False)
    frame = LocalAIStudioFrame()
    frame.Show()
    app.MainLoop()


if __name__ == "__main__":
    main()
