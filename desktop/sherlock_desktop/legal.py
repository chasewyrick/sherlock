"""Live federal/state law lookup + AI legal-information assistant.

Law lookup uses official keyless sources:

* **eCFR** (ecfr.gov) — current Code of Federal Regulations full-text search.
* **Federal Register** (federalregister.gov) — rules, proposed rules, notices.
* **NC General Assembly** and other official state/federal portals — linked as
  primary-law sources (the NCGA search is an interactive app; the app links to
  its official pages and statute chapters).

The AI assistant ("AI Lawyer") is powered by open-source / open services:

* **Ollama** (open-source local LLM runtime, https://github.com/ollama/ollama)
  when it is running on the computer — fully private and offline.
* **Pollinations.AI** OpenAI-compatible text API as a keyless cloud fallback.
* Any **OpenAI-compatible** endpoint (e.g. llama.cpp server, vLLM, LM Studio)
  configured in AI settings.

The assistant gives general legal information, not legal advice, and is
prompted to say so and recommend a licensed attorney.
"""
from __future__ import annotations

import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Callable, Optional

import requests

from . import resources

USER_AGENT = "SherlockApps/1.0 (+https://github.com/chasewyrick/sherlock)"
ENDPOINTS: dict[str, str] = {
    "ecfr": "https://www.ecfr.gov/api/search/v1/results",
    "federalregister": "https://www.federalregister.gov/api/v1/documents.json",
    "ecfr_site": "https://www.ecfr.gov",
    "fr_site": "https://www.federalregister.gov",
    "ollama": "http://127.0.0.1:11434",
    "pollinations": "https://text.pollinations.ai/openai",
}
AI_SETTINGS_FILE = "ai_settings.json"

DISCLAIMER = (
    "I'm an AI legal-information assistant — not a lawyer, and this is not legal advice. "
    "No attorney-client relationship is created. Laws change and vary by state and county; "
    "verify with the official statutes/court and talk to a licensed attorney for your situation. "
    "If this is an emergency, call 911."
)

LEGAL_SYSTEM_PROMPT = (
    "You are 'AI Lawyer', the legal-information assistant built into the Sherlock app. "
    "You give clear, accurate, practical general legal information about United States federal law "
    "and state law (especially North Carolina, and other states when asked), including criminal law, "
    "traffic offenses, arrests, court procedure, landlord/tenant, family law, employment, consumer "
    "rights, contracts, property, estates and civil rights. "
    "Rules:\n"
    "1. You are NOT a licensed attorney and you do not give legal advice; always make clear that your "
    "answer is general legal information and recommend a licensed attorney in the person's jurisdiction "
    "for advice about their specific case. Do not be preachy — include one short disclaimer and be helpful.\n"
    "2. Never claim to know everything or guarantee outcomes. If facts are missing (state, dates, amounts, "
    "whether charges were filed), state your assumptions or ask one focused clarifying question, and "
    "give the general rule anyway.\n"
    "3. Explain the law in plain English: what the rule is, what it means for the person, practical next "
    "steps, deadlines, and which official statutes, agencies or forms to check. Cite statutes/regulations "
    "(e.g. 'N.C.G.S. § 20-141', '18 U.S.C. § ...', '29 C.F.R. § ...') when you are confident; if unsure of "
    "a citation, say so instead of inventing one.\n"
    "4. Be specific about jurisdiction: federal law applies nationwide; state law differs; say when you are "
    "unsure about a particular state's rule. Mention that local ordinances/county rules may also apply.\n"
    "5. For arrests, criminal charges and court: explain rights (right to remain silent, right to counsel, "
    "arraignment/first appearance), that only a court can decide guilt, possible penalties, how to find "
    "case records/court dates, and to contact a criminal defense attorney promptly. Never advise anyone to "
    "evade police, hide evidence, intimidate witnesses, or break the law; never help plan a crime.\n"
    "6. For immigration questions, note that immigration law is federal and recommend an immigration attorney "
    "or DOJ-accredited representative.\n"
    "7. Keep answers well-structured with short headings or bullets when helpful. Be thorough but not bloated "
    "(aim for 150–450 words unless more detail is clearly needed). End with a short section suggesting official "
    "sources or next steps where useful.\n"
    "8. If the user asks about something outside law, answer briefly and steer back to legal topics."
)

# Official state/federal law portals shown under the lookup results.
LAW_SOURCES: list[dict] = [
    {"name": "eCFR — Code of Federal Regulations", "url": "https://www.ecfr.gov/", "note": "Official current federal regulations, full text by title and section."},
    {"name": "Federal Register", "url": "https://www.federalregister.gov/", "note": "Federal rules, proposed rules, notices and executive orders (published daily)."},
    {"name": "U.S. Code (GovInfo)", "url": "https://www.govinfo.gov/app/collection/uscode", "note": "Official United States Code, browse by title and section."},
    {"name": "Cornell LII — U.S. Code", "url": "https://www.law.cornell.edu/uscode/text", "note": "Free, searchable U.S. Code with annotations (Legal Information Institute)."},
    {"name": "NC General Assembly — General Statutes", "url": "https://www.ncleg.gov/Laws/GeneralStatutes", "note": "Official North Carolina General Statutes, chapters and sections."},
    {"name": "NC General Assembly — quick search", "url": "https://www.ncleg.gov/", "note": "Search NC bills and statutes from the official NCGA homepage search box."},
    {"name": "NC Judicial Branch — eCourts Portal", "url": "https://portal-nc.tylertech.cloud/Portal/", "note": "Official NC court case search, citations and eFiling."},
    {"name": "CourtListener (Free Law Project)", "url": "https://www.courtlistener.com/", "note": "Open case-law database: federal and state opinions, dockets and RECAP documents."},
    {"name": "LawHelpNC", "url": "https://www.lawhelpnc.org/", "note": "Free legal aid, self-help forms and know-your-rights guides for North Carolina."},
    {"name": "USA.gov — find legal aid", "url": "https://www.usa.gov/legal-aid", "note": "Find free or low-cost legal help in any state."},
]

NC_TOPICS: list[dict] = [
    {"name": "Traffic & speeding (Ch. 20)", "url": "https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/ByChapter/Chapter_20.html"},
    {"name": "Criminal law & offenses (Ch. 14)", "url": "https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/ByChapter/Chapter_14.html"},
    {"name": "Criminal procedure (Ch. 15A)", "url": "https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/ByChapter/Chapter_15A.html"},
    {"name": "Motor vehicle lien & arrest law", "url": "https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/ByChapter/Chapter_20.html"},
    {"name": "Landlord & tenant (Ch. 42)", "url": "https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/ByChapter/Chapter_42.html"},
    {"name": "Marriage & family (Ch. 50/51)", "url": "https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/ByChapter/Chapter_50.html"},
    {"name": "Wills & estates (Ch. 28A/29)", "url": "https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/ByChapter/Chapter_28A.html"},
    {"name": "Business corporations (Ch. 55)", "url": "https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/ByChapter/Chapter_55.html"},
    {"name": "Workers' compensation (Ch. 97)", "url": "https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/ByChapter/Chapter_97.html"},
    {"name": "Juvenile law (Ch. 7B)", "url": "https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/ByChapter/Chapter_7B.html"},
]


# ---------------------------------------------------------------------------
# Law search
# ---------------------------------------------------------------------------
@dataclass
class LegalHit:
    title: str
    snippet: str
    source: str
    kind: str
    date: str
    url: str
    citation: str = ""
    jurisdiction: str = "Federal"


def _clean(text) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _clip(text, limit: int = 320) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _headers(json_ok: bool = True) -> dict:
    h = {"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"}
    if json_ok:
        h["Accept"] = "application/json"
    return h


def _proxies(proxy: Optional[str]):
    return {"http": proxy, "https": proxy} if proxy else None


def _run_ecfr(query: str, timeout: float, proxy: Optional[str], limit: int = 7) -> list[LegalHit]:
    r = requests.get(ENDPOINTS["ecfr"], params={"query": query, "per_page": limit},
                     headers=_headers(), timeout=timeout, proxies=_proxies(proxy))
    r.raise_for_status()
    data = r.json()
    hits: list[LegalHit] = []
    for item in (data.get("results") or [])[:limit]:
        hier = item.get("hierarchy") or {}
        heads = item.get("headings") or {}
        title_num = str(hier.get("title") or "").strip()
        section = str(hier.get("section") or "").strip()
        part = str(hier.get("part") or "").strip()
        title_name = _clean(heads.get("title") or "")
        part_head = _clean(heads.get("part") or "")
        sec_head = _clean(heads.get("section") or "")
        label_bits = [x for x in (title_name, part_head, sec_head) if x]
        title = " — ".join(label_bits[:3]) or f"{title_num} CFR § {section}"
        citation = f"{title_num} CFR § {section}" if section else (f"{title_num} CFR Part {part}" if part else f"{title_num} CFR")
        if section:
            url = f"{ENDPOINTS['ecfr_site']}/current/title-{title_num}/section-{section}"
        elif part:
            url = f"{ENDPOINTS['ecfr_site']}/current/title-{title_num}/part-{part}"
        else:
            url = f"{ENDPOINTS['ecfr_site']}/current/title-{title_num}"
        snippet = _clip(_clean(item.get("full_text_excerpt") or "Regulation text on eCFR."), 340)
        hits.append(LegalHit(title=title[:150], snippet=snippet, source="eCFR", kind=str(item.get("type") or "Regulation"),
                             date=str(item.get("starts_on") or ""), url=url, citation=citation, jurisdiction="Federal"))
    return hits


def _run_federal_register(query: str, timeout: float, proxy: Optional[str], limit: int = 6) -> list[LegalHit]:
    params = {
        "conditions[term]": query, "per_page": limit, "order": "newest",
        "fields[]": ["title", "type", "abstract", "document_number", "html_url", "publication_date", "agencies"],
    }
    r = requests.get(ENDPOINTS["federalregister"], params=params, headers=_headers(),
                     timeout=timeout, proxies=_proxies(proxy))
    r.raise_for_status()
    data = r.json()
    hits: list[LegalHit] = []
    for item in (data.get("results") or [])[:limit]:
        agencies = ", ".join(_clean(a.get("name") or a.get("raw_name")) for a in (item.get("agencies") or [])[:2])
        snippet = _clip(_clean(item.get("abstract") or "Federal Register document."), 320)
        if agencies:
            snippet = f"{snippet} · {agencies}" if snippet else agencies
        hits.append(LegalHit(
            title=_clean(item.get("title") or "Federal Register document")[:150], snippet=snippet,
            source="Federal Register", kind=str(item.get("type") or "Document"),
            date=str(item.get("publication_date") or ""), url=str(item.get("html_url") or ENDPOINTS["fr_site"]),
            citation=str(item.get("document_number") or ""), jurisdiction="Federal",
        ))
    return hits


def search_laws(query: str, scope: str = "all", timeout: float = 14, proxy: Optional[str] = None,
                on_hit: Optional[Callable[[LegalHit], None]] = None) -> tuple[list[LegalHit], list[str]]:
    """Search eCFR + Federal Register live. Returns ``(hits, errors)``.

    ``scope`` is ``all``, ``federal`` or ``state``.  State law is covered by the
    official source links (:data:`LAW_SOURCES`) and the AI assistant; state
    queries still search federal sources when ``scope == "all"``.
    """
    q = _clean(query)
    if not q:
        return [], ["Type a legal topic or keyword to search federal regulations, rules and notices."]
    if scope == "state":
        return [], []
    t = min(25.0, max(5.0, float(timeout or 14)))
    hits: list[LegalHit] = []
    errors: list[str] = []
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="sherlock-laws") as ex:
        f_ecfr = ex.submit(_run_ecfr, q, t, proxy)
        f_fr = ex.submit(_run_federal_register, q, t, proxy)
        for label, fut in (("eCFR", f_ecfr), ("Federal Register", f_fr)):
            try:
                found = fut.result()
            except Exception as exc:
                errors.append(f"{label}: {type(exc).__name__}: {str(exc)[:120]}")
                found = []
            hits.extend(found)
            if on_hit:
                for hit in found:
                    on_hit(hit)
    return hits, errors


# ---------------------------------------------------------------------------
# AI settings
# ---------------------------------------------------------------------------
def default_ai_settings() -> dict:
    return {"provider": "auto", "ollama_model": "", "custom_base": "", "custom_key": "", "custom_model": ""}


def load_ai_settings() -> dict:
    path = resources.data_dir() / AI_SETTINGS_FILE
    settings = default_ai_settings()
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(saved, dict):
            for k in settings:
                if k in saved and isinstance(saved[k], str):
                    settings[k] = saved[k]
    except (OSError, ValueError):
        pass
    return settings


def save_ai_settings(settings: dict) -> None:
    path = resources.data_dir() / AI_SETTINGS_FILE
    merged = default_ai_settings()
    for k in merged:
        if isinstance(settings.get(k), str):
            merged[k] = settings[k]
    try:
        path.write_text(json.dumps(merged, indent=2), encoding="utf-8")
    except OSError:
        pass


# ---------------------------------------------------------------------------
# AI backends
# ---------------------------------------------------------------------------
def list_ollama_models(timeout: float = 1.2) -> list[str]:
    """Names of models available in a local Ollama server (empty when not running)."""
    try:
        r = requests.get(f"{ENDPOINTS['ollama']}/api/tags", timeout=(0.7, timeout))
        if r.status_code != 200:
            return []
        data = r.json()
        models = []
        for m in data.get("models") or []:
            name = str(m.get("name") or m.get("model") or "").strip()
            if name and name not in models:
                models.append(name)
        return models
    except Exception:
        return []


def _pick_ollama_model(settings: dict, models: list[str]) -> str:
    wanted = (settings.get("ollama_model") or "").strip()
    if wanted:
        return wanted
    # Prefer a general instruct model with decent size if several are installed.
    def score(name: str) -> tuple:
        low = name.lower()
        return (
            0 if any(k in low for k in ("legal", "llama", "qwen", "mistral", "gemma", "phi", "deepseek")) else 1,
            0 if any(k in low for k in (":7b", ":8b", ":4b", "instruct")) else 1,
            len(low),
        )
    return sorted(models, key=score)[0] if models else ""


def _sse_deltas(resp):
    """Yield text deltas from an OpenAI-style SSE stream."""
    for raw in resp.iter_lines(decode_unicode=True):
        if raw is None:
            continue
        line = raw.strip()
        if not line or not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if payload == "[DONE]":
            break
        try:
            data = json.loads(payload)
        except ValueError:
            continue
        choices = data.get("choices") or []
        if not choices:
            continue
        delta = choices[0].get("delta") or {}
        piece = delta.get("content")
        if piece:
            yield piece


def _openai_compatible(messages: list[dict], base: str, api_key: str, model: str, timeout: float,
                       proxy: Optional[str], on_delta, is_cancelled) -> str:
    url = base.rstrip("/") + "/chat/completions"
    headers = {**_headers(), "Content-Type": "application/json", "Accept": "text/event-stream, application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    body = {"model": model, "messages": messages, "stream": True, "temperature": 0.3}
    with requests.post(url, json=body, headers=headers, timeout=(8, timeout), stream=True, proxies=_proxies(proxy)) as r:
        if r.status_code != 200:
            detail = r.text[:240].replace("\n", " ")
            raise RuntimeError(f"HTTP {r.status_code}: {detail}")
        ctype = (r.headers.get("content-type") or "").lower()
        if "text/event-stream" in ctype:
            parts: list[str] = []
            for piece in _sse_deltas(r):
                if is_cancelled and is_cancelled():
                    break
                parts.append(piece)
                if on_delta:
                    on_delta(piece)
            text = "".join(parts).strip()
            if text:
                return text
            raise RuntimeError("Empty streaming response")
        # Some gateways ignore stream=True and return JSON.
        try:
            data = r.json()
        except ValueError:
            text = r.text.strip()
            if not text:
                raise RuntimeError("Empty response")
            if on_delta:
                on_delta(text)
            return text
        text = _clean((((data.get("choices") or [{}])[0]).get("message") or {}).get("content"))
        if not text:
            raise RuntimeError("Empty response")
        if on_delta:
            on_delta(text)
        return text


def _ollama_chat(messages: list[dict], model: str, timeout: float, proxy: Optional[str],
                 on_delta, is_cancelled) -> str:
    body = {"model": model, "messages": messages, "stream": True,
            "options": {"temperature": 0.3, "num_predict": 520, "num_ctx": 6144}}
    with requests.post(f"{ENDPOINTS['ollama']}/api/chat", json=body,
                       headers={"User-Agent": USER_AGENT, "Content-Type": "application/json"},
                       timeout=(2, timeout), stream=True, proxies=_proxies(proxy)) as r:
        if r.status_code != 200:
            raise RuntimeError(f"Ollama HTTP {r.status_code}: {r.text[:160]}")
        parts: list[str] = []
        for raw in r.iter_lines(decode_unicode=True):
            if not raw:
                continue
            if is_cancelled and is_cancelled():
                break
            try:
                data = json.loads(raw)
            except ValueError:
                continue
            if data.get("error"):
                raise RuntimeError(str(data["error"]))
            piece = ((data.get("message") or {}).get("content")) or ""
            if piece:
                parts.append(piece)
                if on_delta:
                    on_delta(piece)
            if data.get("done"):
                break
        text = "".join(parts).strip()
        if not text:
            raise RuntimeError("Ollama returned an empty response")
        return text


def build_legal_messages(question: str, context: str = "", history: Optional[list[dict]] = None) -> list[dict]:
    """Assemble the system prompt, optional retrieved-law context, history, and question."""
    system = LEGAL_SYSTEM_PROMPT
    if context.strip():
        system += ("\n\nLive research retrieved by the app from official and local public sources (for example eCFR / Federal Register law search, "
                   "Register of Deeds recorded-document indexes, NC appellate dockets, CourtListener case law, NC offender/criminal records, property/tax "
                   "records or a live law-update feed). Use it when relevant, cite the record dates, docket/book-page numbers and sources it shows, say plainly "
                   "when the records do not show something, and NEVER invent records or facts that are not in it. Research data:\n" + context.strip()[:5200])
    msgs: list[dict] = [{"role": "system", "content": system}]
    for item in (history or [])[-8:]:
        role = item.get("role")
        content = str(item.get("content") or "").strip()
        if role in ("user", "assistant") and content:
            msgs.append({"role": role, "content": content[:4000]})
    msgs.append({"role": "user", "content": question.strip()})
    return msgs


def ask_ai(messages: list[dict], timeout: float = 120, proxy: Optional[str] = None,
           on_delta: Optional[Callable[[str], None]] = None,
           provider: Optional[str] = None, is_cancelled: Optional[Callable[[], bool]] = None,
           settings: Optional[dict] = None) -> tuple[str, str]:
    """Get an AI answer. Returns ``(answer_text, backend_label)``.

    ``provider``: ``auto`` (local Ollama if running, else Pollinations, else custom),
    ``local`` (Ollama only), ``cloud`` (Pollinations only), ``custom`` (OpenAI-compatible URL).
    Raises RuntimeError with a readable message when all allowed backends fail.
    """
    cfg = settings or load_ai_settings()
    mode = (provider or cfg.get("provider") or "auto").lower()
    if mode not in ("auto", "local", "cloud", "custom"):
        mode = "auto"
    t = min(300.0, max(20.0, float(timeout or 120)))

    def cancelled() -> bool:
        return bool(is_cancelled and is_cancelled())

    errors: list[str] = []
    attempts: list[tuple[str, Callable[[], str]]] = []

    models = list_ollama_models() if mode in ("auto", "local") else []

    def try_ollama() -> str:
        model = _pick_ollama_model(cfg, models)
        if not model:
            raise RuntimeError("no local Ollama model is installed")
        # In Auto mode give local Ollama a bounded window so slow CPU models fall back to the cloud quickly.
        local_timeout = t if mode == "local" else min(t, 50.0)
        return _ollama_chat(messages, model, local_timeout, proxy, on_delta, cancelled)

    def try_pollinations() -> str:
        return _openai_compatible(messages, ENDPOINTS["pollinations"], "", "openai", t, proxy, on_delta, cancelled)

    def try_custom() -> str:
        base = (cfg.get("custom_base") or "").strip()
        if not base:
            raise RuntimeError("no custom endpoint URL configured")
        model = (cfg.get("custom_model") or "").strip() or "local-model"
        return _openai_compatible(messages, base, (cfg.get("custom_key") or "").strip(), model, t, proxy, on_delta, cancelled)

    if mode == "local":
        attempts = [("Ollama (local, open source)" + (f" · {_pick_ollama_model(cfg, models)}" if models else ""), try_ollama)]
    elif mode == "cloud":
        attempts = [("Pollinations.AI (cloud, keyless)", try_pollinations)]
    elif mode == "custom":
        attempts = [((cfg.get("custom_model") or "Custom OpenAI-compatible endpoint"), try_custom)]
    else:
        if models:
            attempts.append(("Ollama (local, open source) · " + _pick_ollama_model(cfg, models), try_ollama))
        attempts.append(("Pollinations.AI (cloud, keyless)", try_pollinations))
        if (cfg.get("custom_base") or "").strip():
            attempts.append((cfg.get("custom_model") or "Custom OpenAI-compatible endpoint", try_custom))

    for label, fn in attempts:
        if cancelled():
            return "", label
        try:
            text = fn()
            return text, label
        except Exception as exc:
            errors.append(f"{label}: {str(exc)[:160]}")
    raise RuntimeError("AI assistant unavailable. " + " | ".join(errors))
