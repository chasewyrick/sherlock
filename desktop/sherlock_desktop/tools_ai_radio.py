"""AI Lawyer (laws lookup + AI assistant) and Live Radio Scanner pages."""
from __future__ import annotations

import base64
import html
import re
import time
from typing import Optional

from PySide6.QtCore import QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSlider,
    QSplitter,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from . import courts, deeds, lawupdates, legal, offenders, property_lookup, resources, scanner, theme
from .tools_ui import (
    FnWorker,
    RowBrowser,
    ToolPage,
    _short,
    button,
    card,
    divider,
    esc,
    label,
    open_url,
    page_header,
    row_html,
    run_async,
)

LAWYER_ICON = resources.asset("lawyer.png")


def _lawyer_pixmap(size: int) -> QPixmap:
    pm = QPixmap(str(LAWYER_ICON))
    if pm.isNull():
        return pm
    return pm.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)


# ===========================================================================
# AI Lawyer
# ===========================================================================
class AiWorker(QThread):
    """Streams one AI answer off the GUI thread."""

    delta = Signal(str)
    done = Signal(str, str)
    failed = Signal(str)

    def __init__(self, messages: list[dict], settings: dict, parent=None):
        super().__init__(parent)
        self.messages = messages
        self.settings = settings
        self.cancelled = False

    def cancel(self) -> None:
        self.cancelled = True

    def run(self) -> None:  # worker thread
        try:
            text, backend = legal.ask_ai(
                self.messages,
                timeout=150,
                on_delta=lambda piece: self.delta.emit(piece) if not self.cancelled else None,
                provider=self.settings.get("provider"),
                is_cancelled=lambda: self.cancelled,
                settings=self.settings,
            )
        except Exception as exc:  # noqa: BLE001
            if not self.cancelled:
                self.failed.emit(str(exc) or type(exc).__name__)
            return
        if not self.cancelled:
            self.done.emit(text, backend)


class AiSettingsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("AI Lawyer settings")
        self.setMinimumWidth(540)
        self.saved = False
        cfg = legal.load_ai_settings()
        form = QFormLayout(self)
        form.setContentsMargins(20, 18, 20, 14)
        form.setSpacing(10)
        title = QLabel("Choose how the AI Lawyer answers")
        title.setFont(theme.font(12, QFont.Weight.Bold))
        form.addRow(title)
        self.provider = QComboBox()
        self.provider.addItem("Auto — local Ollama if running, otherwise Pollinations cloud", "auto")
        self.provider.addItem("Local Ollama only (private, open source)", "local")
        self.provider.addItem("Pollinations.AI cloud only (keyless)", "cloud")
        self.provider.addItem("Custom OpenAI-compatible endpoint", "custom")
        idx = max(0, self.provider.findData(cfg.get("provider") or "auto"))
        self.provider.setCurrentIndex(idx)
        form.addRow("Provider", self.provider)
        models = legal.list_ollama_models(timeout=1.2)
        self.ollama_model = QComboBox()
        self.ollama_model.setEditable(True)
        self.ollama_model.addItems(models)
        self.ollama_model.setCurrentText(cfg.get("ollama_model") or (models[0] if models else ""))
        self.ollama_model.lineEdit().setPlaceholderText("blank = pick the best installed model (e.g. qwen2.5:1.5b)")
        form.addRow("Ollama model", self.ollama_model)
        self.custom_base = QLineEdit(cfg.get("custom_base") or "")
        self.custom_base.setPlaceholderText("e.g. http://127.0.0.1:8080/v1  (llama.cpp, LM Studio, vLLM…)")
        form.addRow("Custom base URL", self.custom_base)
        self.custom_model = QLineEdit(cfg.get("custom_model") or "")
        self.custom_model.setPlaceholderText("model name (optional)")
        form.addRow("Custom model", self.custom_model)
        self.custom_key = QLineEdit(cfg.get("custom_key") or "")
        self.custom_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.custom_key.setPlaceholderText("API key (optional; stored only on this computer)")
        form.addRow("Custom API key", self.custom_key)
        info = QLabel(
            "Ollama is an open-source local LLM runtime (github.com/ollama/ollama). "
            "Pollinations.AI is a free keyless cloud text API; questions sent there leave this computer. "
            "The local Ollama connection is detected automatically at 127.0.0.1:11434."
        )
        info.setWordWrap(True)
        info.setFont(theme.font(8.6))
        info.setStyleSheet(f"color: {theme.MUTED};")
        form.addRow(info)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def _save(self) -> None:
        legal.save_ai_settings({
            "provider": self.provider.currentData() or "auto",
            "ollama_model": self.ollama_model.currentText().strip(),
            "custom_base": self.custom_base.text().strip(),
            "custom_key": self.custom_key.text().strip(),
            "custom_model": self.custom_model.text().strip(),
        })
        self.saved = True
        self.accept()


class LegalPage(ToolPage):
    page_key = "legal"

    QUICK_PROMPTS = [
        ("Rights if arrested", "If I am arrested in North Carolina, what are my rights and what should I do?"),
        ("NC speeding ticket", "How does a speeding ticket work in North Carolina? What are the consequences of paying it versus fighting it?"),
        ("Security deposit", "What are my rights if my landlord in North Carolina will not return my security deposit?"),
        ("Small claims court", "How does small claims court work in North Carolina, and how do I file a case?"),
        ("Federal vs state charges", "What is the difference between federal and state criminal charges, and what happens after a federal arrest?"),
        ("Search & seizure", "What are my rights under the Fourth Amendment if police want to search my home or my car?"),
    ]

    def __init__(self, parent=None):
        super().__init__(parent)
        self._hits: list[legal.LegalHit] = []
        self._law_token = 0
        self._hit_query = ""
        self._chat: list[dict] = []
        self._ai_worker: Optional[AiWorker] = None
        self._last_backend = ""
        self._status_checked = False
        self._research: list[tuple[str, str]] = []
        self._research_busy = False
        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.timeout.connect(self._render_chat)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(page_header(
            "Laws & AI Lawyer",
            "Search live federal regulations and Federal Register rules, open official state law sources, and ask the AI Lawyer general legal questions. "
            "General legal information only — not legal advice; no attorney-client relationship.",
        ))
        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_law_tab(), "Law Lookup")
        self.tabs.addTab(self._build_ai_tab(), "AI Lawyer")
        self.tabs.currentChanged.connect(self._on_tab_changed)
        lay.addWidget(self.tabs, 1)
        self._populate_sources()
        self._render_chat()

    # ------------------------------------------------------------------ law tab
    def _build_law_tab(self) -> QWidget:
        tab = QWidget()
        tl = QVBoxLayout(tab)
        tl.setContentsMargins(12, 12, 12, 12)
        tl.setSpacing(9)
        search = card()
        sl = QHBoxLayout(search)
        sl.setContentsMargins(12, 10, 12, 10)
        sl.setSpacing(9)
        self.law_query_edit = QLineEdit()
        self.law_query_edit.setPlaceholderText("Search legal topics — e.g. “speeding”, “security deposit”, “search warrant”, “overtime”")
        self.law_query_edit.setFixedHeight(40)
        self.law_query_edit.setClearButtonEnabled(True)
        self.law_query_edit.returnPressed.connect(self._law_search)
        sl.addWidget(self.law_query_edit, 1)
        self.scope_combo = QComboBox()
        self.scope_combo.addItem("Federal + state sources", "all")
        self.scope_combo.addItem("Federal only", "federal")
        self.scope_combo.addItem("State sources only", "state")
        self.scope_combo.setFixedHeight(40)
        self.scope_combo.setMinimumWidth(160)
        self.scope_combo.setToolTip("Federal search covers eCFR regulations and the Federal Register; state sources are official NC/federal links")
        sl.addWidget(self.scope_combo)
        self.law_search_btn = button("Search laws", "primary", "Search eCFR and the Federal Register live")
        self.law_search_btn.setFixedHeight(40)
        self.law_search_btn.clicked.connect(self._law_search)
        sl.addWidget(self.law_search_btn)
        tl.addWidget(search)
        self.law_status = label("Enter a legal topic to search live federal regulations and rules — official state law sources are listed on the right.", 9, QFont.Weight.DemiBold, theme.TEXT_SOFT, wrap=True)
        tl.addWidget(self.law_status)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        left = card("panel")
        ll = QVBoxLayout(left)
        ll.setContentsMargins(12, 12, 12, 12)
        ll.setSpacing(6)
        ll.addWidget(label("SEARCH RESULTS", 8, QFont.Weight.Bold, theme.MUTED))
        self.hits_list = QListWidget()
        self.hits_list.setObjectName("hitList")
        self.hits_list.setWordWrap(True)
        self.hits_list.setCursor(Qt.CursorShape.PointingHandCursor)
        self.hits_list.currentRowChanged.connect(self._show_hit)
        self.hits_list.itemDoubleClicked.connect(lambda *_: self._open_hit())
        ll.addWidget(self.hits_list, 1)
        ll.addWidget(label("eCFR = Code of Federal Regulations · FR = Federal Register", 8.2, color=theme.FAINT))
        splitter.addWidget(left)

        right = card("panel")
        rl = QVBoxLayout(right)
        rl.setContentsMargins(12, 12, 12, 12)
        rl.setSpacing(6)
        rl.addWidget(label("SELECTED RESULT", 8, QFont.Weight.Bold, theme.MUTED))
        self.hit_detail = QTextBrowser()
        self.hit_detail.setOpenExternalLinks(True)
        self.hit_detail.setMinimumHeight(140)
        self.hit_detail.setMaximumHeight(200)
        self.hit_detail.setHtml("<div style='color:#8A96AC; padding:6px;'>Search results appear on the left. Pick a result to read a summary and open the official source. "
                                "The AI Lawyer can explain how the law applies in plain English.</div>")
        rl.addWidget(self.hit_detail)
        hb = QHBoxLayout()
        hb.setSpacing(8)
        self.open_hit_btn = button("Open official source", "ghostAccent", "Open the selected result's official page")
        self.open_hit_btn.setEnabled(False)
        self.open_hit_btn.clicked.connect(self._open_hit)
        self.ask_ai_btn = button("Ask AI Lawyer about this", "searchAsk", "Switch to the AI Lawyer tab and ask it to explain these search results")
        self.ask_ai_btn.setObjectName("ghostAccent")
        self.ask_ai_btn.clicked.connect(self._ask_about_hits)
        hb.addWidget(self.open_hit_btn)
        hb.addWidget(self.ask_ai_btn)
        hb.addStretch(1)
        rl.addLayout(hb)
        rl.addWidget(divider())
        rl.addWidget(label("OFFICIAL FEDERAL & STATE LAW SOURCES — double-click to open", 8, QFont.Weight.Bold, theme.MUTED))
        self.sources_list = QListWidget()
        self.sources_list.setObjectName("plainList")
        self.sources_list.setWordWrap(True)
        self.sources_list.setMinimumHeight(80)
        self.sources_list.setMaximumHeight(150)
        self.sources_list.itemDoubleClicked.connect(lambda item: open_url(item.data(Qt.ItemDataRole.UserRole) or ""))
        rl.addWidget(self.sources_list)
        rl.addWidget(label("NORTH CAROLINA GENERAL STATUTES BY TOPIC — double-click to open", 8, QFont.Weight.Bold, theme.MUTED))
        self.topics_list = QListWidget()
        self.topics_list.setObjectName("plainList")
        self.topics_list.setWordWrap(True)
        self.topics_list.setMinimumHeight(70)
        self.topics_list.setMaximumHeight(140)
        self.topics_list.itemDoubleClicked.connect(lambda item: open_url(item.data(Qt.ItemDataRole.UserRole) or ""))
        rl.addWidget(self.topics_list)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 5)
        splitter.setStretchFactor(1, 7)
        splitter.setSizes([380, 660])
        tl.addWidget(splitter, 1)
        return tab

    def _populate_sources(self) -> None:
        self.sources_list.clear()
        for src in legal.LAW_SOURCES:
            item = QListWidgetItem(f"{src['name']}\n{src['note']}")
            item.setData(Qt.ItemDataRole.UserRole, src["url"])
            item.setToolTip(src["url"])
            item.setSizeHint(QSize(0, 38))
            self.sources_list.addItem(item)
        self.topics_list.clear()
        for topic in legal.NC_TOPICS:
            item = QListWidgetItem(topic["name"])
            item.setData(Qt.ItemDataRole.UserRole, topic["url"])
            item.setToolTip(topic["url"])
            self.topics_list.addItem(item)

    def _law_search(self) -> None:
        q = self.law_query_edit.text().strip()
        scope = self.scope_combo.currentData() or "all"
        if not q:
            self.law_status.setText("Type a legal topic or keyword first (e.g. “speeding”, “security deposit”, “search warrant”).")
            return
        self._law_token += 1
        token = self._law_token
        self._hit_query = q
        self.hits_list.clear()
        self._hits = []
        if scope == "state":
            self.open_hit_btn.setEnabled(False)
            self.hit_detail.setHtml(
                "<div style='color:#C3CCDC; padding:6px;'>State law lookup uses the official state sources on the right: "
                "the <b>NC General Assembly</b> (General Statutes search and chapters), <b>NC Judicial Branch eCourts</b>, and LawHelpNC. "
                "Double-click a source to open it. For a plain-English explanation of a North Carolina rule, ask the AI Lawyer below.</div>")
            self.law_status.setText("Official state law sources are listed on the right — double-click to open. The AI Lawyer can explain the rule in plain English.")
            return
        self.law_search_btn.setEnabled(False)
        self.law_search_btn.setText("Searching…")
        self.law_status.setText("Searching eCFR regulations and the Federal Register live…")
        run_async(self, lambda: legal.search_laws(q, scope, timeout=16),
                  lambda res: self._law_done(token, res),
                  lambda msg: self._law_failed(token, msg))

    def _law_done(self, token: int, res) -> None:
        if token != self._law_token:
            return
        self.law_search_btn.setEnabled(True)
        self.law_search_btn.setText("Search laws")
        hits, errors = res
        self._hits = list(hits)
        for h in hits:
            line2 = " · ".join(x for x in (h.citation or h.title, h.source, h.kind, h.date) if x)
            item = QListWidgetItem(f"{h.title}\n{line2}")
            item.setToolTip(h.url)
            item.setSizeHint(QSize(0, 56))
            self.hits_list.addItem(item)
        if hits:
            self.law_status.setText(f"{len(hits)} live result(s) from eCFR & Federal Register" + (f" · some sources had errors: {'; '.join(errors)}" if errors else "") + " · double-click a result to open its official source.")
            self.hits_list.setCurrentRow(0)
        else:
            self.open_hit_btn.setEnabled(False)
            self.hit_detail.setHtml("<div style='color:#8A96AC; padding:6px;'>No federal results matched. Try simpler keywords (e.g. “speeding”, “overtime”, “eviction”). "
                                    "State and federal sources on the right are always available, and the AI Lawyer can answer general questions.</div>")
            self.law_status.setText("No federal results" + (f" · {'; '.join(errors)}" if errors else "") + ". Try different keywords or use the official sources on the right.")

    def _law_failed(self, token: int, message: str) -> None:
        if token != self._law_token:
            return
        self.law_search_btn.setEnabled(True)
        self.law_search_btn.setText("Search laws")
        self.law_status.setText(f"Law search failed: {message}")
        self.hit_detail.setHtml(f"<div style='color:#F5B942; padding:6px;'>Law search failed: {esc(message)}</div>")

    def _show_hit(self, index: int) -> None:
        if not (0 <= index < len(self._hits)):
            self.open_hit_btn.setEnabled(False)
            return
        h = self._hits[index]
        parts = [
            f"<div style='font-size:12.5pt; font-weight:800; color:#E8EDF7;'>{esc(h.title)}</div>",
            f"<div style='color:#F5B942; font-weight:600; margin-top:2px;'>{esc(h.citation or h.kind)} <span style='color:#8A96AC; font-weight:400;'>· {esc(h.source)} · {esc(h.kind)}"
            + (f" · {esc(h.date)}" if h.date else "") + "</span></div>",
            f"<div style='color:#C3CCDC; margin-top:6px;'>{esc(h.snippet)}</div>",
            f"<div style='color:#8A96AC; font-size:9pt; margin-top:6px;'>{esc(h.url)}</div>",
        ]
        self.hit_detail.setHtml("<div style='padding:4px;'>" + "".join(parts) + "</div>")
        self.hit_detail.verticalScrollBar().setValue(0)
        self.open_hit_btn.setEnabled(bool(h.url))

    def _open_hit(self) -> None:
        idx = self.hits_list.currentRow()
        if 0 <= idx < len(self._hits):
            open_url(self._hits[idx].url)

    def _ask_about_hits(self) -> None:
        q = self.law_query_edit.text().strip() or "my legal question"
        if self._hits:
            ctx_lines = []
            for h in self._hits[:5]:
                ctx_lines.append(f"- {h.citation or h.title} ({h.source}, {h.kind}{', ' + h.date if h.date else ''}): {h.snippet} — {h.url}")
            context = "\n".join(ctx_lines)
            question = (f"Using these live law-search results where relevant, explain the law on “{q}” for someone in North Carolina. "
                        f"Explain the key rule in plain English, what it means practically, and what the person should do next.\n\nSearch results:\n{context}")
        else:
            question = f"Explain the law on “{q}” for someone in North Carolina in plain English, including practical next steps and whether other states differ."
        self.tabs.setCurrentIndex(1)
        self._send_question(question)

    # ------------------------------------------------------------------- AI tab
    def _build_ai_tab(self) -> QWidget:
        tab = QWidget()
        tl = QVBoxLayout(tab)
        tl.setContentsMargins(12, 12, 12, 12)
        tl.setSpacing(9)

        top = card("panel")
        hb = QHBoxLayout(top)
        hb.setContentsMargins(12, 10, 12, 10)
        hb.setSpacing(12)
        avatar = QLabel()
        avatar.setFixedSize(56, 56)
        pm = _lawyer_pixmap(56)
        if not pm.isNull():
            avatar.setPixmap(pm)
        avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hb.addWidget(avatar)
        col = QVBoxLayout()
        col.setSpacing(1)
        t = QLabel("AI Lawyer")
        t.setObjectName("sectionTitle")
        t.setFont(theme.font(12, QFont.Weight.Bold))
        col.addWidget(t)
        self.ai_status_label = label("Auto — checking for local Ollama (open source), otherwise cloud AI…", 8.7, color=theme.MUTED, wrap=True)
        col.addWidget(self.ai_status_label)
        hb.addLayout(col, 1)
        self.ai_settings_btn = button("AI settings", "ghost", "Choose local Ollama, cloud Pollinations, or a custom OpenAI-compatible endpoint")
        self.ai_settings_btn.clicked.connect(self._open_ai_settings)
        self.ai_clear_btn = button("Clear chat", "ghost", "Start a new conversation")
        self.ai_clear_btn.clicked.connect(self._clear_chat)
        hb.addWidget(self.ai_settings_btn)
        hb.addWidget(self.ai_clear_btn)
        tl.addWidget(top)

        # ---- live research tools (ground the AI in local public records)
        research = card("subtle")
        rb = QVBoxLayout(research)
        rb.setContentsMargins(10, 8, 10, 8)
        rb.setSpacing(6)
        rr = QHBoxLayout()
        rr.setSpacing(7)
        rr.addWidget(label("LIVE RESEARCH", 8, QFont.Weight.Bold, theme.MUTED))
        self.research_source = QComboBox()
        self.research_source.setFixedHeight(32)
        for r_text, r_key in (
            ("Register of Deeds — living wills & records", "deeds"),
            ("Court cases — NC + federal", "courts"),
            ("Offenders & criminal records (NC)", "offenders"),
            ("Property, taxes & utilities (NC)", "property"),
            ("Law updates — guns, driving & more", "updates"),
        ):
            self.research_source.addItem(r_text, r_key)
        self.research_source.setMinimumWidth(250)
        self.research_source.setToolTip("Pick a local/official source to pull live results from before asking the AI")
        rr.addWidget(self.research_source)
        self.research_query = QLineEdit()
        self.research_query.setPlaceholderText("Name, case number, address or keyword (e.g. Smith, John)")
        self.research_query.setFixedHeight(32)
        self.research_query.returnPressed.connect(self._attach_from_inputs)
        rr.addWidget(self.research_query, 1)
        self.research_btn = button("Attach live results", "ghostAccent", "Fetch live results from the selected local source and attach them to the AI's context")
        self.research_btn.clicked.connect(self._attach_from_inputs)
        rr.addWidget(self.research_btn)
        self.research_clear_btn = button("Clear research", "ghost", "Remove attached research")
        self.research_clear_btn.clicked.connect(self._clear_research)
        rr.addWidget(self.research_clear_btn)
        rb.addLayout(rr)
        self.research_label = label(self._research_default_text(), 8.4, color=theme.MUTED, wrap=True)
        rb.addWidget(self.research_label)
        tl.addWidget(research)

        self.chat_view = QTextBrowser()
        self.chat_view.setOpenExternalLinks(True)
        self.chat_view.setMinimumHeight(220)
        tl.addWidget(self.chat_view, 1)

        quick = QGridLayout()
        quick.setHorizontalSpacing(8)
        quick.setVerticalSpacing(6)
        for i, (title, prompt) in enumerate(self.QUICK_PROMPTS):
            b = button(title, "chipButton", prompt)
            b.clicked.connect(lambda checked=False, p=prompt: self._send_question(p))
            quick.addWidget(b, i // 3, i % 3)
        tl.addLayout(quick)

        inp = QHBoxLayout()
        inp.setSpacing(8)
        self.question_edit = QLineEdit()
        self.question_edit.setPlaceholderText("Ask a legal question — e.g. “What are my rights if I'm arrested in NC?”")
        self.question_edit.setFixedHeight(44)
        self.question_edit.setClearButtonEnabled(True)
        self.question_edit.returnPressed.connect(lambda: self._send_question())
        inp.addWidget(self.question_edit, 1)
        self.ask_btn = button("Ask", "primary", "Ask the AI Lawyer (Enter)")
        self.ask_btn.setFixedHeight(44)
        self.ask_btn.setMinimumWidth(96)
        self.ask_btn.clicked.connect(lambda: self._send_question())
        inp.addWidget(self.ask_btn)
        self.stop_btn = button("Stop", "danger", "Stop generating the current answer")
        self.stop_btn.setFixedHeight(44)
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self._cancel_ai)
        inp.addWidget(self.stop_btn)
        tl.addLayout(inp)
        disc = label(
            "AI Lawyer gives general legal information, not legal advice, and is not a lawyer. No attorney-client relationship is created. "
            "Laws vary by state and change over time — verify with official sources and talk to a licensed attorney about your situation. "
            "Emergencies: call 911. Powered by open-source Ollama (local) / Pollinations.AI (cloud) and official public law sources.",
            8.3, color=theme.FAINT, wrap=True,
        )
        tl.addWidget(disc)
        return tab

    def _on_tab_changed(self, index: int) -> None:
        if index == 1 and not self._status_checked:
            self._refresh_ai_status()

    def activated(self) -> None:
        if not self._status_checked:
            self._refresh_ai_status()

    def show_ai_tab(self) -> None:
        self.tabs.setCurrentIndex(1)
        self._refresh_ai_status()

    def _refresh_ai_status(self, force: bool = False) -> None:
        if self._ai_worker is not None:
            return
        if self._status_checked and not force:
            return
        self._status_checked = True
        cfg = legal.load_ai_settings()
        prov = (cfg.get("provider") or "auto").lower()
        if prov == "cloud":
            self.ai_status_label.setText("Cloud AI via Pollinations.AI (keyless). Answers are generated remotely — don't share sensitive personal details.")
            return
        if prov == "custom":
            base = cfg.get("custom_base") or "not configured"
            self.ai_status_label.setText(f"Custom OpenAI-compatible endpoint · {base} · model {cfg.get('custom_model') or 'local-model'}")
            return
        self.ai_status_label.setText(
            "Checking for local Ollama models…" if prov == "local" else "Auto — checking for local Ollama (open-source), otherwise Pollinations cloud…")

        def work():
            return legal.list_ollama_models(timeout=1.6)

        def done(models):
            model = legal._pick_ollama_model(cfg, models)
            if prov == "local":
                if model:
                    self.ai_status_label.setText(f"Local Ollama only · model {model} · open-source, private, running on this computer.")
                else:
                    self.ai_status_label.setText("Local Ollama only · no local model detected. Start Ollama (`ollama serve`) and pull a model, or switch to Auto/Cloud in AI settings.")
            elif model:
                self.ai_status_label.setText(f"Auto · local Ollama ready ({model}) — private on-device answers; falls back to Pollinations cloud if it fails.")
            else:
                self.ai_status_label.setText("Auto · cloud AI via Pollinations.AI (keyless, open). Install and run Ollama for private local answers.")

        def failed(_msg):
            self.ai_status_label.setText("Auto · Pollinations.AI cloud (keyless). Local Ollama not detected.")

        run_async(self, work, done, failed)

    def _open_ai_settings(self) -> None:
        dlg = AiSettingsDialog(self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.saved:
            self._refresh_ai_status(force=True)
            self.ai_status_label.setText(self.ai_status_label.text() + " · settings saved")

    def _fmt_ai(self, text: str) -> str:
        raw = esc(text).replace("\r", "")
        raw = re.sub(r"\*\*(.+?)\*\*", r"<b style='color:#E8EDF7;'>\1</b>", raw)
        out = []
        for line in raw.split("\n"):
            s = line.strip()
            if not s:
                out.append("<br>")
                continue
            if s.startswith("### ") or s.startswith("## ") or s.startswith("# "):
                out.append("<div style='margin-top:6px;'><b style='color:#E8EDF7;'>" + esc(html.unescape(s.lstrip("#").strip())) + "</b></div>")
            elif s.startswith(("- ", "* ", "• ")):
                out.append("<div style='margin-left:8px;'>• " + s[2:].strip() + "</div>")
            else:
                out.append(s + "<br>")
        return "".join(out)

    def _render_chat(self) -> None:
        attach = self._attachments_html()
        if not self._chat:
            pm = _lawyer_pixmap(64)
            img = ""
            if not pm.isNull():
                from PySide6.QtCore import QBuffer, QByteArray, QIODevice
                ba = QByteArray()
                buf = QBuffer(ba)
                buf.open(QIODevice.OpenModeFlag.WriteOnly)
                pm.save(buf, "PNG")
                buf.close()
                img = f"<img src='data:image/png;base64,{base64.b64encode(bytes(ba)).decode('ascii')}' width='64' height='64' style='vertical-align:middle;'>&nbsp;&nbsp;"
            body = (
                "<div style='padding:14px; color:#C3CCDC; font-size:10pt;'>"
                f"<div style='font-size:14pt; font-weight:800; color:#E8EDF7;'>{img}AI Lawyer</div>"
                "<p>Ask me about federal or state law — criminal charges, arrests and rights, traffic tickets, landlord/tenant, family, employment, contracts, property and more. "
                "I know North Carolina law well and can explain how other states generally differ.</p>"
                "<p style='color:#8A96AC;'>Pick a quick question below or type your own. Answers are general legal information, not legal advice.</p>"
                "</div>"
            )
            self.chat_view.setHtml(body.replace("</div>", attach + "</div>", 1) if attach else body)
            return
        blocks = [attach] if attach else []
        for msg in self._chat:
            if msg["role"] == "user":
                blocks.append(
                    "<div style='margin:10px 0 10px 90px; padding:8px 12px; background-color:#14233B;'>"
                    "<span style='color:#F5B942; font-weight:700;'>You</span><br>"
                    f"<span style='color:#E8EDF7;'>{esc(msg['content']).replace(chr(10), '<br>')}</span></div>"
                )
            else:
                content = msg["content"]
                if content.strip():
                    body = self._fmt_ai(content)
                else:
                    body = "<i style='color:#8A96AC;'>Thinking…</i>"
                blocks.append(
                    "<div style='margin:10px 90px 10px 0; padding:8px 12px; background-color:#0E1525;'>"
                    "<span style='color:#60A5FA; font-weight:700;'>AI Lawyer</span><br>"
                    f"<span style='color:#C3CCDC;'>{body}</span></div>"
                )
        self.chat_view.setHtml("<div style='padding:6px;'>" + "".join(blocks) + "</div>")
        bar = self.chat_view.verticalScrollBar()
        QTimer.singleShot(0, lambda: bar.setValue(bar.maximum()))

    def _send_question(self, question: Optional[str] = None) -> None:
        if self._ai_worker is not None:
            return
        q = (question if question is not None else self.question_edit.text()).strip()
        if not q:
            return
        if len(q) > 4000:
            q = q[:4000]
        history = [{"role": m["role"], "content": m["content"]} for m in self._chat if m.get("content", "").strip()]
        self._chat.append({"role": "user", "content": q})
        self._chat.append({"role": "assistant", "content": ""})
        if question is None:
            self.question_edit.clear()
        settings = legal.load_ai_settings()
        try:
            messages = legal.build_legal_messages(q, self._research_context(), history)
        except Exception as exc:  # defensive
            self._chat[-1]["content"] = f"Could not prepare the question: {exc}"
            self._render_chat()
            return
        worker = AiWorker(messages, settings, self)
        self._ai_worker = worker
        self._workers.append(worker)
        worker.delta.connect(self._on_ai_delta)
        worker.done.connect(lambda text, backend, w=worker: self._on_ai_done(w, text, backend))
        worker.failed.connect(lambda msg, w=worker: self._on_ai_failed(w, msg))
        worker.finished.connect(lambda w=worker: self._ai_cleanup(w))
        self.ask_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.question_edit.setEnabled(False)
        self._render_chat()
        worker.start()

    def _on_ai_delta(self, piece: str) -> None:
        if self._ai_worker is None or not self._chat or self._chat[-1]["role"] != "assistant":
            return
        self._chat[-1]["content"] += piece
        if not self._render_timer.isActive():
            self._render_timer.start(70)

    def _on_ai_done(self, worker: AiWorker, text: str, backend: str) -> None:
        if worker is not self._ai_worker:
            return
        if text.strip():
            self._chat[-1]["content"] = text.strip()
        self._last_backend = backend
        if backend:
            self.ai_status_label.setText(f"Last answer: {backend}")
        self._render_chat()

    def _on_ai_failed(self, worker: AiWorker, message: str) -> None:
        if worker is not self._ai_worker:
            return
        self._chat[-1]["content"] = (
            f"⚠ I couldn't get an answer right now: {message}\n\n"
            "Try again, or open AI settings to choose a provider. For local Ollama make sure `ollama serve` is running and a model is installed; "
            "otherwise cloud AI via Pollinations.AI is used automatically."
        )
        self._render_chat()

    def _ai_cleanup(self, worker: AiWorker) -> None:
        try:
            if worker in self._workers:
                self._workers.remove(worker)
        except ValueError:
            pass
        if worker is not self._ai_worker:
            return
        self._ai_worker = None
        self.ask_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        self.question_edit.setEnabled(True)
        if self._chat and self._chat[-1]["role"] == "assistant" and not self._chat[-1]["content"].strip():
            if worker.cancelled:
                self._chat[-1]["content"] = "(Stopped.)"
            else:
                self._chat.pop()
        self._render_chat()

    def _cancel_ai(self) -> None:
        if self._ai_worker is not None:
            self._ai_worker.cancel()
            self.stop_btn.setEnabled(False)
            self.ai_status_label.setText("Stopping…")

    def _clear_chat(self) -> None:
        if self._ai_worker is not None:
            return
        self._chat = []
        self._research = []
        self._update_research_label()
        self._render_chat()
        self.question_edit.setFocus()

    # ------------------------------------------------- live research tools
    def _research_default_text(self) -> str:
        return ("No research attached — the AI answers from general legal knowledge. Attach live results above "
                "(or use the “ Ask AI Lawyer” button on the Deeds, Courts, Offenders, Property and Law Updates pages) "
                "so its answer is grounded in real local records.")

    def _research_context(self) -> str:
        budget = 5000 if len(self._research) <= 1 else 2500
        joined = "\n\n".join(f"[{lbl}]\n{txt[:budget]}" for lbl, txt in self._research)
        return joined[:5200]

    def _update_research_label(self) -> None:
        if self._research:
            names = " · ".join(lbl for lbl, _ in self._research)
            self.research_label.setText("Attached live research: " + names + " — the AI will use these results for your next answers. Press “Clear research” to remove them.")
            self.research_label.setStyleSheet("color: #BFDBFE; background: transparent;")
        else:
            self.research_label.setText(self._research_default_text())
            self.research_label.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")

    def _attachments_html(self) -> str:
        if not self._research:
            return ""
        rows = "".join(f"<div style='margin-top:3px;'>📎 {esc(lbl)}</div>" for lbl, _ in self._research)
        return ("<div style='margin:4px 0 8px 0; padding:8px 10px; background-color:#12243D; border:1px solid #2B4C7E; color:#BFDBFE;'>"
                f"<b>Live research attached ({len(self._research)})</b>{rows}"
                "<div style='color:#8A96AC; margin-top:3px;'>Answers below are grounded in this research. Use “Clear research” to remove it.</div></div>")

    def attach_research(self, label_text: str, context: str, switch: bool = True) -> None:
        """Attach live research results (label + text) for the next AI questions."""
        if not (context or "").strip():
            return
        label_clean = re.sub(r"\s+", " ", str(label_text or "Live research")).strip()[:160]
        ctx = str(context).strip()
        if len(ctx) > 6000:
            ctx = ctx[:5999].rstrip() + "…"
        self._research = [(l, c) for l, c in self._research if l != label_clean]
        self._research.append((label_clean, ctx))
        self._research = self._research[-4:]
        self._update_research_label()
        if switch:
            self.tabs.setCurrentIndex(1)
            self._refresh_ai_status()
            self.question_edit.setFocus()
        self._render_chat()

    def _clear_research(self) -> None:
        self._research = []
        self._update_research_label()
        self._render_chat()

    def _attach_from_inputs(self) -> None:
        if self._research_busy:
            return
        src = self.research_source.currentData() or "deeds"
        q = self.research_query.text().strip()
        if not q and src != "updates":
            self.research_label.setText("Enter a name / case number / address / keyword to research (e.g. “Smith, John”) first.")
            self.research_label.setStyleSheet("color: #F5B942; background: transparent;")
            return
        self._research_busy = True
        self.research_btn.setEnabled(False)
        self.research_btn.setText("Researching…")
        self.research_label.setText("Searching live local sources — this can take a few seconds…")
        self.research_label.setStyleSheet("color: #BFDBFE; background: transparent;")
        run_async(self, lambda: self._do_research(src, q),
                  lambda res: self._research_done(res),
                  lambda msg: self._research_failed(msg))

    def _research_done(self, res) -> None:
        self._research_busy = False
        self.research_btn.setEnabled(True)
        self.research_btn.setText("Attach live results")
        label_text, context = res
        self.attach_research(label_text, context, switch=True)

    def _research_failed(self, msg: str) -> None:
        self._research_busy = False
        self.research_btn.setEnabled(True)
        self.research_btn.setText("Attach live results")
        self.research_label.setText(f"Research failed: {msg}")
        self.research_label.setStyleSheet("color: #F5B942; background: transparent;")

    def _do_research(self, src: str, q: str) -> tuple[str, str]:
        """Worker-thread live research for the AI Lawyer. Returns (label, context text)."""
        if src == "deeds":
            portal = deeds.selected_portal()
            res = deeds.search_deeds(portal["id"], q, filter_advance=False, timeout=36)
            if not res.get("ok"):
                raise RuntimeError(res.get("message") or "Register of Deeds search failed")
            rows = res.get("rows") or []
            ctx = deeds.deeds_context_text(res)
            if not rows:
                ctx += "\n(No recorded-document rows matched that name.)"
            return f"Register of Deeds — {portal.get('name', '')} · “{q}” · {len(rows)} of {res.get('total', 0)} index rows", ctx
        if src == "courts":
            res = courts.lookup_cases(q, timeout=28)
            ctx = res.context_text()
            if not res.all_hits():
                raise RuntimeError("no court cases found" + ((" — " + "; ".join(res.errors[:2])) if res.errors else ""))
            return f"Court cases — “{q}” · {len(res.nc_appellate)} NC appellate + {len(res.opinions)} opinions + {len(res.dockets)} dockets", ctx
        if src == "offenders":
            kind = offenders.classify_query(q)
            lines: list[str] = []
            if kind == "nearby":
                loc = offenders.geocode(q, timeout=12)
                msg, recs = offenders.nearby_pins(loc["lat"], loc["lon"], radius=3, timeout=16)
                lines.append(f"NC SBI Sex Offender Registry — near {loc['address']} (within 3 miles): {msg}")
                from concurrent.futures import ThreadPoolExecutor
                top = recs[:6]
                details = []
                if top:
                    with ThreadPoolExecutor(max_workers=3, thread_name_prefix="sherlock-ai-sbi") as ex:
                        details = list(ex.map(lambda r: offenders.fetch_registry_detail(r.srn, r.name, timeout=14), top))
                    # match details back (order is preserved by map)
                for i, rec in enumerate(top, 1):
                    det = details[i - 1] if i - 1 < len(details) else None
                    bits = [f"{rec.name} (SRN {rec.srn})", rec.full_address, f"{rec.distance_miles:.2f} miles away" if rec.distance_miles is not None else ""]
                    if det is not None:
                        ch = "; ".join(o.summary() for o in det.offenses[:3]) or "no conviction details published"
                        bits.append(f"charges/convictions: {ch}")
                    lines.append(f"{i}. " + " · ".join(b for b in bits if b))
                lines.append("Official registry: https://sexoffender.ncsbi.gov/ — registry data can lag; verify with the sheriff's office.")
                return f"NC Sex Offender Registry — near {loc['address']} · {len(recs)} registered offenders", "\n".join(lines)[:7000]
            first, last = offenders.parse_name(q)
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=2, thread_name_prefix="sherlock-ai-rec") as ex:
                f_reg = ex.submit(offenders.search_registry_names, first, last, 4, 16)
                f_dac = ex.submit(offenders.search_dac, first, last, 4, 20)
            reg_rows: list = []
            dac_rows: list = []
            errs = []
            try:
                _, reg_rows = f_reg.result()
            except Exception as exc:
                errs.append(str(exc))
            try:
                _, dac_rows = f_dac.result()
            except Exception as exc:
                errs.append(str(exc))
            if not reg_rows and not dac_rows:
                raise RuntimeError("; ".join(errs) or "no criminal records matched")
            lines.append(f"NC criminal records for “{q}” — NC SBI Registry: {len(reg_rows)} record(s); NC DAC: {len(dac_rows)} record(s).")
            for rec in reg_rows:
                lines.append(f"[NC SBI Registry] {rec.name} (SRN {rec.srn}, age {rec.age or 'n/a'}, {rec.registration_status or 'status n/a'}) — {rec.full_address}.")
                for off in rec.offenses[:4]:
                    lines.append("   Conviction: " + off.summary() + f" (statute {off.statute or 'n/a'}; probation {off.probation or 'n/a'}; confinement {off.confinement or 'n/a'})")
                lines.append(f"   Official record: {rec.detail_url}")
            for rec in dac_rows:
                lines.append(f"[NC DAC] {rec.name} (offender #{rec.offender_id}, age {rec.age or 'n/a'}, {rec.sex or ''} {rec.race or ''}) — status {rec.inmate_status or 'n/a'}.")
                if rec.incarceration:
                    lines.append("   Incarceration: " + "; ".join(f"{k}: {v}" for k, v in list(rec.incarceration.items())[:6]))
                for off in rec.offenses[:6]:
                    lines.append(f"   Charge: {off.offense} · offense date {off.offense_date or 'n/a'} · {off.offense_type or ''} {off.class_code or ''} · docket {off.docket or 'n/a'} · conviction {off.conviction_date or 'n/a'} · county {off.county or 'n/a'}")
                lines.append(f"   Official record: {rec.detail_url}")
            lines.append("An arrest/charge is not a conviction; only a court decides guilt. Trial-court case files & documents: NC eCourts Portal (https://portal-nc.tylertech.cloud/Portal/).")
            return f"NC criminal records — “{q}” · {len(reg_rows)} registry + {len(dac_rows)} DAC record(s)", "\n".join(lines)[:8000]
        if src == "property":
            res = property_lookup.lookup_property(q, timeout=18)
            if res.error:
                raise RuntimeError(res.error)
            loc = res.location or {}
            lines = [f"Live property & utilities report for {loc.get('address', q)} — parcel found: {'yes' if res.parcel else 'no (NC OneMap covers North Carolina parcels)'}."]
            for row in res.rows:
                lines.append(f"- {row.site}: {row.context or ''}" + (f" ({row.url})" if row.url else ""))
            util = res.utilities or {}
            for label_u, key_u in (("Power lines nearby", "power"), ("Pipelines nearby", "pipelines"), ("Water features nearby", "water")):
                items = util.get(key_u) or []
                for it in items[:4]:
                    lines.append(f"   {label_u}: {it.get('text', '')}")
            return f"Property & utilities — {loc.get('address', q)} · {len(res.rows)} records" + (" · parcel found" if res.parcel else ""), "\n".join(lines)[:7000]
        if src == "updates":
            lc = lawupdates.load_location()
            res = lawupdates.fetch_updates(lc["state"], lc["city"], lc["county"], topics=None, timeout=14)
            ctx = lawupdates.updates_context_text(res)
            total = sum(len(v) for v in res.get("topics", {}).values())
            if not total:
                raise RuntimeError("no recent law-update items were returned")
            return f"Law updates — {res.get('location_text', '')} · {total} live items", ctx
        raise RuntimeError("unknown research source")

    def _on_shutdown(self) -> None:
        if self._ai_worker is not None:
            self._ai_worker.cancel()


# ===========================================================================
# Live Radio Scanner
# ===========================================================================
class AddStationDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Add a scanner station")
        self.setMinimumWidth(480)
        form = QFormLayout(self)
        form.setContentsMargins(20, 18, 20, 14)
        form.setSpacing(10)
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("e.g. My county Fire & EMS dispatch")
        self.url_edit = QLineEdit()
        self.url_edit.setPlaceholderText("https://… direct live audio stream (MP3 / AAC / HLS)")
        self.location_edit = QLineEdit()
        self.location_edit.setPlaceholderText("optional — City, ST")
        self.category = QComboBox()
        for c in ("Police", "Fire", "EMS", "Fire & EMS", "Multi-agency", "Scanner"):
            self.category.addItem(c)
        form.addRow("Station name", self.name_edit)
        form.addRow("Stream URL", self.url_edit)
        form.addRow("Category", self.category)
        form.addRow("Location", self.location_edit)
        note = QLabel("Add only public streams you are allowed to listen to or share. The station is saved locally and automatically added to your Favorites.")
        note.setWordWrap(True)
        note.setFont(theme.font(8.6))
        note.setStyleSheet(f"color: {theme.MUTED};")
        form.addRow(note)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Add station")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def values(self) -> dict:
        return {"name": self.name_edit.text().strip(), "url": self.url_edit.text().strip(),
                "category": self.category.currentText(), "location": self.location_edit.text().strip()}


class ScannerPage(ToolPage):
    page_key = "radio"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.near: Optional[dict] = None
        self.stations: list[dict] = []
        self.selected: Optional[dict] = None
        self.playing: Optional[dict] = None
        self._token = 0
        self._started = False
        self._loaded_once = False
        self._filling = False
        self._select_url = ""
        self._player = None
        self._audio = None
        self._player_available = False

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(page_header(
            "Live Scanner — Police, Fire & EMS",
            "Real live public-safety audio. Use your location to find nearby feeds, play a stream, add your own station, and keep favorites. Public streams only — never use for unlawful purposes.",
        ))

        # ---- controls card
        ctrl = card()
        cl = QVBoxLayout(ctrl)
        cl.setContentsMargins(14, 10, 14, 10)
        cl.setSpacing(8)
        loc_row = QHBoxLayout()
        loc_row.setSpacing(8)
        loc_row.addWidget(label("LOCATION", 8, QFont.Weight.Bold, theme.MUTED))
        self.location_label = label("Not set yet — use your location or enter a city / ZIP", 9.3, QFont.Weight.DemiBold, theme.TEXT_SOFT, wrap=True)
        loc_row.addWidget(self.location_label, 1)
        self.location_edit = QLineEdit()
        self.location_edit.setPlaceholderText("City, ST or ZIP")
        self.location_edit.setFixedHeight(32)
        self.location_edit.setFixedWidth(170)
        self.location_edit.setToolTip("Enter a city/state, ZIP or address to find stations near there")
        self.location_edit.returnPressed.connect(self._set_location)
        loc_row.addWidget(self.location_edit)
        self.set_loc_btn = button("Set", "ghost", "Find stations near this location")
        self.set_loc_btn.clicked.connect(self._set_location)
        loc_row.addWidget(self.set_loc_btn)
        self.locate_btn = button("📍 Use my location", "ghostAccent", "Approximate your location from your public IP address")
        self.locate_btn.clicked.connect(lambda: self._use_my_location(auto=False))
        loc_row.addWidget(self.locate_btn)
        cl.addLayout(loc_row)

        find_row = QHBoxLayout()
        find_row.setSpacing(8)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Search stations — name, county, agency, police, fire, EMS…")
        self.search_edit.setFixedHeight(34)
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.returnPressed.connect(self._load_stations)
        find_row.addWidget(self.search_edit, 1)
        self.category_combo = QComboBox()
        self.category_combo.addItems(scanner.CATEGORIES)
        self.category_combo.setFixedHeight(34)
        self.category_combo.setFixedWidth(130)
        self.category_combo.activated.connect(lambda *_: self._load_stations())
        find_row.addWidget(self.category_combo)
        self.nearby_only = QCheckBox("Within 250 mi")
        self.nearby_only.setToolTip("Show only stations with known coordinates within 250 miles of your location")
        self.nearby_only.setEnabled(False)
        self.nearby_only.toggled.connect(lambda *_: self._fill_all_list())
        find_row.addWidget(self.nearby_only)
        self.find_btn = button("Find stations", "ghostAccent", "Search the live station directory")
        self.find_btn.clicked.connect(self._load_stations)
        find_row.addWidget(self.find_btn)
        self.add_btn = button("＋ Add station", "ghostAccent", "Add your own live stream URL to the catalog and favorites")
        self.add_btn.clicked.connect(self._add_station)
        find_row.addWidget(self.add_btn)
        self.refresh_btn = button("↻ Refresh", "ghost", "Refresh the live station directory from Radio Browser and public stream lists")
        self.refresh_btn.clicked.connect(self._refresh_directory)
        find_row.addWidget(self.refresh_btn)
        cl.addLayout(find_row)
        self.status_label = label("Loading live scanner stations…", 8.8, color=theme.MUTED, wrap=True)
        cl.addWidget(self.status_label)
        lay.addWidget(ctrl)

        # ---- tabs
        self.tabs = QTabWidget()
        all_tab = QWidget()
        al = QVBoxLayout(all_tab)
        al.setContentsMargins(10, 10, 10, 10)
        al.setSpacing(6)
        self.all_list = QListWidget()
        self.all_list.setObjectName("stationList")
        self.all_list.setWordWrap(True)
        self.all_list.setCursor(Qt.CursorShape.PointingHandCursor)
        self.all_list.currentItemChanged.connect(lambda cur, prev: self._on_list_selection(self.all_list, cur))
        self.all_list.itemDoubleClicked.connect(lambda item: self._on_double_click(item))
        al.addWidget(self.all_list, 1)
        self.tabs.addTab(all_tab, "Stations near you")

        fav_tab = QWidget()
        fl = QVBoxLayout(fav_tab)
        fl.setContentsMargins(10, 10, 10, 10)
        fl.setSpacing(6)
        self.fav_list = QListWidget()
        self.fav_list.setObjectName("stationList")
        self.fav_list.setWordWrap(True)
        self.fav_list.setCursor(Qt.CursorShape.PointingHandCursor)
        self.fav_list.currentItemChanged.connect(lambda cur, prev: self._on_list_selection(self.fav_list, cur))
        self.fav_list.itemDoubleClicked.connect(lambda item: self._on_double_click(item))
        fl.addWidget(self.fav_list, 1)
        self.fav_empty_label = label("No favorites yet. Select any station and press “☆ Add to favorites” — or add your own station with “＋ Add station”.", 9, color=theme.FAINT, wrap=True)
        fl.addWidget(self.fav_empty_label)
        self.tabs.addTab(fav_tab, "★ Favorites")
        lay.addWidget(self.tabs, 1)

        # ---- player bar
        bar = card("liveBar")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(14, 10, 14, 10)
        bl.setSpacing(12)
        now_col = QVBoxLayout()
        now_col.setSpacing(1)
        top_now = QHBoxLayout()
        top_now.setSpacing(8)
        self.live_label = QLabel("● LIVE")
        self.live_label.setObjectName("liveBadge")
        self.live_label.hide()
        top_now.addWidget(self.live_label)
        self.now_label = label("No station selected", 11, QFont.Weight.Bold, theme.TEXT)
        top_now.addWidget(self.now_label, 1)
        now_col.addLayout(top_now)
        self.now_sub = label("Pick a station from the list or favorites — double-click to play, or select it and press Play.", 8.7, color=theme.MUTED, wrap=True)
        now_col.addWidget(self.now_sub)
        bl.addLayout(now_col, 1)
        self.play_btn = button("▶ Play live", "playButton", "Play or stop the selected live stream")
        self.play_btn.setMinimumWidth(128)
        self.play_btn.setEnabled(False)
        self.play_btn.clicked.connect(self._play_pause)
        bl.addWidget(self.play_btn)
        self.fav_btn = button("☆ Add to favorites", "favButton", "Save this station to your Favorites tab")
        self.fav_btn.setEnabled(False)
        self.fav_btn.clicked.connect(self._toggle_fav)
        bl.addWidget(self.fav_btn)
        self.open_btn = button("Open stream", "ghost", "Open the stream URL in your default browser / media player")
        self.open_btn.setEnabled(False)
        self.open_btn.clicked.connect(self._open_stream)
        bl.addWidget(self.open_btn)
        vol_lab = label("VOL", 8, QFont.Weight.Bold, theme.MUTED)
        bl.addWidget(vol_lab)
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setValue(80)
        self.volume.setFixedWidth(90)
        self.volume.setToolTip("Playback volume")
        self.volume.valueChanged.connect(self._on_volume)
        bl.addWidget(self.volume)
        lay.addWidget(bar)

        self._init_player()

    # ------------------------------------------------------------------ player
    def _init_player(self) -> None:
        try:
            from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
            self._player = QMediaPlayer(self)
            self._audio = QAudioOutput(self)
            self._audio.setVolume(self.volume.value() / 100.0)
            self._player.setAudioOutput(self._audio)
            self._player.playbackStateChanged.connect(self._on_playback_state)
            self._player.errorOccurred.connect(self._on_player_error)
            self._player.mediaStatusChanged.connect(self._on_media_status)
            self._player_available = True
        except Exception:
            self._player = None
            self._audio = None
            self._player_available = False

    def _on_volume(self, value: int) -> None:
        if self._audio is not None:
            self._audio.setVolume(max(0.0, min(1.0, value / 100.0)))

    def _start_playback(self, st: dict) -> None:
        self.selected = st
        self._update_bar()
        if self._player is None:
            self.playing = st
            open_url(st.get("url", ""))
            self.status_label.setText("Built-in audio player is unavailable in this build — opened the stream in your browser instead.")
            self._update_bar()
            return
        self.live_label.hide()
        self.playing = st
        self._player.stop()
        self._player.setSource(QUrl(st.get("url", "")))
        self._player.play()
        self.status_label.setText(f"Connecting to {st.get('name')}… live audio stream.")
        self._update_bar()

    def _stop_playback(self, manual: bool = False) -> None:
        if self._player is not None:
            self._player.stop()
        self.playing = None
        self.live_label.hide()
        if manual:
            self.status_label.setText("Stopped.")
        self._update_bar()

    def _on_playback_state(self, state) -> None:
        if self._player is None:
            return
        try:
            from PySide6.QtMultimedia import QMediaPlayer
            if state == QMediaPlayer.PlaybackState.PlayingState:
                self.live_label.show()
                self.status_label.setText(f"● LIVE — now playing {self.playing.get('name') if self.playing else 'stream'} ({self.playing.get('source') if self.playing else ''})")
            elif state == QMediaPlayer.PlaybackState.StoppedState:
                self.live_label.hide()
        except Exception:
            pass

    def _on_media_status(self, status) -> None:
        if self._player is None:
            return
        try:
            from PySide6.QtMultimedia import QMediaPlayer
            if status in (QMediaPlayer.MediaStatus.InvalidMedia, QMediaPlayer.MediaStatus.EndOfMedia):
                if self.playing is not None and status == QMediaPlayer.MediaStatus.InvalidMedia:
                    self.status_label.setText(f"Couldn't play {self.playing.get('name')} — the stream may be offline, full, or require a login. Try another station or “Open stream”.")
                self.playing = None
                self.live_label.hide()
                self._update_bar()
        except Exception:
            pass

    def _on_player_error(self, *args) -> None:
        name = self.playing.get("name") if self.playing else "this stream"
        msg = ""
        if len(args) >= 2 and args[1]:
            msg = f" ({args[1]})"
        self.status_label.setText(f"Couldn't play {name}{msg}. The stream may be offline or blocked — try another station or “Open stream”.")
        self.live_label.hide()
        self.playing = None
        self._update_bar()

    # ---------------------------------------------------------------- location
    def activated(self) -> None:
        if not self._started:
            self._started = True
            self._use_my_location(auto=True)

    def _use_my_location(self, auto: bool = False) -> None:
        self.locate_btn.setEnabled(False)
        self.status_label.setText("Detecting your approximate location from your public IP…" if auto else "Detecting your location…")
        run_async(self, lambda: scanner.ip_location(timeout=8),
                  lambda loc: self._near_done(loc, "IP"),
                  lambda msg: self._near_failed(msg, auto))

    def _near_done(self, loc: dict, how: str = "manual") -> None:
        self.near = loc
        self.locate_btn.setEnabled(True)
        self.set_loc_btn.setEnabled(True)
        self.nearby_only.setEnabled(True)
        self.location_label.setText(f"📍 {loc.get('label') or 'Location set'}  ·  {loc.get('source') or ''}")
        self._update_favorites()
        self._load_stations()
        self._refresh_favorites()

    def _near_failed(self, msg: str, auto: bool = False) -> None:
        self.locate_btn.setEnabled(True)
        self.set_loc_btn.setEnabled(True)
        if auto:
            self.status_label.setText(f"Couldn't detect your location automatically ({msg}). Enter a city, ZIP or address and press Set — showing all stations meanwhile.")
        else:
            self.status_label.setText(f"Location failed: {msg} — check the spelling or try a ZIP code.")
        if not self._loaded_once:
            self._load_stations()

    def _set_location(self) -> None:
        text = self.location_edit.text().strip()
        if not text:
            self.status_label.setText("Enter a city, state or ZIP code first (e.g. “Raleigh, NC” or “27601”).")
            return
        self.set_loc_btn.setEnabled(False)
        self.status_label.setText(f"Locating “{text}”…")

        def work():
            return scanner.geocode_location(text, timeout=12)

        def failed(msg):
            self.set_loc_btn.setEnabled(True)
            self.status_label.setText(f"Couldn't set location: {msg}")

        run_async(self, work, lambda loc: self._near_done(loc, "manual"), failed)

    def _use_location_silent(self, loc: dict) -> None:
        self._near_done(loc, "manual")

    # ------------------------------------------------------------------ loading
    def _load_stations(self) -> None:
        self._token += 1
        token = self._token
        q = self.search_edit.text().strip()
        cat = self.category_combo.currentText()
        near = dict(self.near) if self.near else None
        self.find_btn.setEnabled(False)
        self.status_label.setText("Searching live station directory (TrunkRelay, SomaFM, Radio Browser, public feeds)…")
        run_async(self, lambda: scanner.scanner_stations(near=near, query=q, category=cat, timeout=14),
                  lambda res: self._stations_loaded(token, res),
                  lambda msg: self._stations_failed(token, msg))

    def _stations_loaded(self, token: int, res) -> None:
        if token != self._token:
            return
        self.find_btn.setEnabled(True)
        self._loaded_once = True
        stations, warn = res
        self.stations = list(stations)
        self._update_favorites()
        self._fill_all_list()
        self._refresh_favorites()
        if self.stations:
            extra = f" · {warn}" if warn else ""
            near_txt = "nearest first to your location" if self.near else "add a location to sort by distance"
            self.status_label.setText(f"{len(self.stations)} live station(s) · {near_txt} · double-click a station to play{extra}")
        else:
            self.status_label.setText("No stations matched your filters. Try clearing the search/category, or add your own stream with “＋ Add station”." + (f" · {warn}" if warn else ""))
        if self._select_url:
            url = self._select_url
            self._select_url = ""
            for i in range(self.all_list.count()):
                st = self.all_list.item(i).data(Qt.ItemDataRole.UserRole) or {}
                if scanner.station_key(st) == scanner.station_key({"url": url}):
                    self.all_list.setCurrentRow(i)
                    break

    def _stations_failed(self, token: int, msg: str) -> None:
        if token != self._token:
            return
        self.find_btn.setEnabled(True)
        self._loaded_once = True
        self.status_label.setText(f"Station search failed: {msg}")

    def _refresh_directory(self) -> None:
        self.refresh_btn.setEnabled(False)
        self.status_label.setText("Refreshing the live station directory…")

        def work():
            stations, err = scanner.radio_browser_stations(timeout=14, force=True)
            return len(stations), err

        def done(res):
            self.refresh_btn.setEnabled(True)
            count, err = res
            self.status_label.setText(f"Directory refreshed — {count} live directory scanner station(s) found." + (f" · {err}" if err else ""))
            self._load_stations()

        def failed(msg):
            self.refresh_btn.setEnabled(True)
            self.status_label.setText(f"Directory refresh failed: {msg}")

        run_async(self, work, done, failed)

    # ------------------------------------------------------------------- lists
    def _update_favorites(self) -> None:
        favs = scanner.load_favorites()
        for i in range(self.all_list.count()):
            item = self.all_list.item(i)
            st = item.data(Qt.ItemDataRole.UserRole) or {}
            fav = any(scanner.station_key(f) == scanner.station_key(st) for f in favs)
            item.setText(self._station_text(st, fav))

    def _fill_all_list(self) -> None:
        favs = scanner.load_favorites()
        fav_keys = {scanner.station_key(f) for f in favs}
        self._filling = True
        self.all_list.blockSignals(True)
        self.all_list.clear()
        shown = 0
        for st in self.stations:
            if self.near and self.nearby_only.isChecked():
                dist = st.get("distance_miles")
                if dist is None or dist > 250:
                    continue
            item = QListWidgetItem(self._station_text(st, scanner.station_key(st) in fav_keys))
            item.setData(Qt.ItemDataRole.UserRole, st)
            item.setToolTip(f"{st.get('name')} · {st.get('source')}\n{st.get('url')}\n{st.get('tags') or ''}")
            item.setSizeHint(QSize(0, 56))
            self.all_list.addItem(item)
            shown += 1
        # restore selection for the currently selected station
        if self.selected is not None:
            for i in range(self.all_list.count()):
                st = self.all_list.item(i).data(Qt.ItemDataRole.UserRole) or {}
                if scanner.station_key(st) == scanner.station_key(self.selected):
                    self.all_list.setCurrentRow(i)
                    break
        self.all_list.blockSignals(False)
        self._filling = False
        if self.selected is None and self.all_list.count() > 0:
            self.all_list.setCurrentRow(0)
        self._update_bar()

    def _refresh_favorites(self) -> None:
        favs = scanner.load_favorites()
        self._filling = True
        self.fav_list.blockSignals(True)
        self.fav_list.clear()
        near = self.near
        for st0 in favs:
            st = dict(st0)
            st["location"] = st.get("location") or scanner.station_location(st)
            if near and st.get("lat") is not None and st.get("lon") is not None:
                st["distance_miles"] = scanner.haversine_miles(float(near["lat"]), float(near["lon"]), float(st["lat"]), float(st["lon"]))
            else:
                st["distance_miles"] = None
            item = QListWidgetItem(self._station_text(st, True))
            item.setData(Qt.ItemDataRole.UserRole, st)
            item.setToolTip(f"{st.get('name')} · {st.get('source')}\n{st.get('url')}")
            item.setSizeHint(QSize(0, 56))
            self.fav_list.addItem(item)
        self.fav_list.blockSignals(False)
        self._filling = False
        self.fav_empty_label.setVisible(not favs)

    def _station_text(self, st: dict, fav: bool) -> str:
        head = ("★ " if fav else "") + str(st.get("name") or "Station")
        bits = [str(st.get("category") or "Scanner"), st.get("location") or scanner.station_location(st)]
        dist = scanner.distance_text(st.get("distance_miles"))
        if dist:
            bits.append(dist)
        if st.get("source"):
            bits.append(str(st["source"]))
        return head + "\n" + " · ".join(b for b in bits if b)

    def _on_list_selection(self, listw: QListWidget, current: Optional[QListWidgetItem]) -> None:
        if self._filling or current is None:
            return
        st = current.data(Qt.ItemDataRole.UserRole)
        if not isinstance(st, dict):
            return
        self.selected = st
        other = self.fav_list if listw is self.all_list else self.all_list
        other.blockSignals(True)
        other.clearSelection()
        other.blockSignals(False)
        self._update_bar()

    def _on_double_click(self, item: QListWidgetItem) -> None:
        st = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(st, dict):
            self.selected = st
            self._start_playback(st)

    def _update_bar(self) -> None:
        st = self.selected
        if st is None:
            self.now_label.setText("No station selected")
            self.now_sub.setText("Pick a station from the list or favorites — double-click to play, or select it and press Play.")
            self.play_btn.setText("▶ Play live")
            self.play_btn.setEnabled(False)
            self.fav_btn.setText("☆ Add to favorites")
            self.fav_btn.setEnabled(False)
            self.open_btn.setEnabled(False)
            return
        self.now_label.setText(str(st.get("name") or "Station"))
        bits = [str(st.get("category") or "Scanner"), st.get("location") or scanner.station_location(st)]
        dist = scanner.distance_text(st.get("distance_miles"))
        if dist:
            bits.append(dist)
        if st.get("source"):
            bits.append(str(st["source"]))
        self.now_sub.setText(" · ".join(b for b in bits if b))
        playing_this = self.playing is not None and scanner.station_key(self.playing) == scanner.station_key(st)
        self.play_btn.setText("⏹ Stop" if playing_this else "▶ Play live")
        self.play_btn.setEnabled(True)
        fav = scanner.is_favorite(st)
        self.fav_btn.setText("★ Favorited" if fav else "☆ Add to favorites")
        self.fav_btn.setEnabled(True)
        self.open_btn.setEnabled(bool(st.get("url")))

    # ----------------------------------------------------------------- actions
    def _play_pause(self) -> None:
        st = self.selected
        if st is None:
            return
        if self.playing is not None and scanner.station_key(self.playing) == scanner.station_key(st):
            self._stop_playback(manual=True)
        else:
            self._start_playback(st)

    def _toggle_fav(self) -> None:
        st = self.selected
        if st is None:
            return
        now = scanner.toggle_favorite(st)
        self._update_favorites()
        self._refresh_favorites()
        self._update_bar()
        self.status_label.setText(("★ Added to favorites: " if now else "Removed from favorites: ") + str(st.get("name")))
        if now and self.tabs.currentIndex() == 0:
            pass

    def _open_stream(self) -> None:
        if self.selected and self.selected.get("url"):
            open_url(self.selected["url"])

    def _add_station(self) -> None:
        dlg = AddStationDialog(self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        vals = dlg.values()
        st, err = scanner.add_custom_station(vals["name"], vals["url"], vals["category"], vals["location"])
        if err:
            QMessageBox.warning(self, "Add station", err)
            return
        self.category_combo.setCurrentIndex(0)
        self.search_edit.clear()
        self._select_url = st["url"]
        self.status_label.setText(f"Added “{st['name']}” to your stations and favorites.")
        self._load_stations()

    def _on_shutdown(self) -> None:
        try:
            if self._player is not None:
                self._player.stop()
                self._player.setSource(QUrl())
        except Exception:
            pass


# ===========================================================================
# Factory used by MainWindow
# ===========================================================================
def create_tool_pages() -> dict[str, ToolPage]:
    """Instantiate every tool page (imported lazily from MainWindow)."""
    from .tools_extra import BurnPage, CourtsPage, DeedsPage, UpdatesPage
    from .tools_ui import ImeiPage, OffendersPage, PropertyPage

    return {
        "offenders": OffendersPage(),
        "courts": CourtsPage(),
        "property": PropertyPage(),
        "deeds": DeedsPage(),
        "burn": BurnPage(),
        "updates": UpdatesPage(),
        "imei": ImeiPage(),
        "legal": LegalPage(),
        "radio": ScannerPage(),
    }
