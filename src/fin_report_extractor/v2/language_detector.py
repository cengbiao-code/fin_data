"""#22 — Language detection for filing PDFs.

Heuristics to determine whether a filing PDF is Chinese, English, or
bilingual, using filename patterns, PDF metadata, and text samples.

Order of preference (most reliable first):
1. Filename suffix (``_c.pdf`` / ``_e.pdf`` / ``_zh.pdf`` / ``_en.pdf``)
2. PyMuPDF ``/Lang`` metadata entry
3. CJK character ratio in text sample
"""

from __future__ import annotations

from pathlib import Path


# ═════════════════════════════════════════════════════════════════════
#  Public API
# ═════════════════════════════════════════════════════════════════════


def detect_language(
    path: str | Path,
    text_sample: str | None = None,
) -> str:
    """Detect the language of a filing PDF.

    Returns ``"zh"``, ``"en"``, or ``"zh_en"`` (if both detected).

    Tries detectors in order of reliability:
    1. Filename suffix (e.g. ``_c.pdf`` → zh, ``_e.pdf`` → en)
    2. PyMuPDF ``/Lang`` metadata (requires pymupdf)
    3. CJK character ratio in a text sample (fallback)
    """
    path = Path(path)

    # 1. Filename-based
    lang = detect_language_from_filename(path)
    if lang:
        return lang

    # 2. PDF metadata (PyMuPDF)
    lang = detect_language_from_pdf_metadata(path)
    if lang:
        return lang

    # 3. Text sample CJK ratio
    if text_sample:
        lang = detect_language_from_text_sample(text_sample)
        if lang:
            return lang

    return "en"


# ═════════════════════════════════════════════════════════════════════
#  Individual detectors
# ═════════════════════════════════════════════════════════════════════


def detect_language_from_filename(path: str | Path) -> str | None:
    """Detect language from HKEX-style filename suffixes.

    Common patterns:
        ``XXXX_c.pdf``  → Chinese
        ``XXXX_e.pdf``  → English
        ``XXXX_zh.pdf`` → Chinese
        ``XXXX_en.pdf`` → English
        ``XXXX.pdf``    → unknown (returns None)
    """
    name = Path(path).stem.lower()  # e.g. "2026042400180_c"

    # Check the last suffix-like segment after '_'
    suffixes = name.split("_")
    if not suffixes:
        return None

    last = suffixes[-1]
    if last in ("c", "zh"):
        return "zh"
    if last in ("e", "en"):
        return "en"

    return None


def detect_language_from_pdf_metadata(path: str | Path) -> str | None:
    """Detect language from the PDF ``/Lang`` entry via PyMuPDF.

    Returns ``None`` if PyMuPDF is not installed or the entry is absent.
    """
    try:
        import fitz  # type: ignore[import-untyped]

        doc = fitz.open(str(path))
        try:
            lang = doc.metadata.get("language") or ""
        finally:
            doc.close()

        if not lang:
            return None
        lang = lang.strip().lower()
        if lang.startswith("zh"):
            return "zh"
        if lang.startswith("en"):
            return "en"
        return None
    except ImportError:
        return None
    except Exception:
        return None


def detect_language_from_text_sample(text: str) -> str | None:
    """Detect language by CJK character ratio in a text sample.

    If the sample has < 50 characters, returns ``None`` (too short to
    be reliable).  Otherwise:
        - CJK ratio > 20%  → ``"zh"``
        - CJK ratio < 10%  → ``"en"``
        - Otherwise         → ``"zh_en"`` (bilingual)

    A CJK character is any Unicode codepoint in the range
    ``\\u4e00``–``\\u9fff`` (CJK Unified Ideographs).
    """
    text = text.strip()
    if len(text) < 50:
        return None

    cjk_count = sum(1 for ch in text if "一" <= ch <= "鿿")
    ratio = cjk_count / len(text)

    if ratio > 0.20:
        return "zh"
    if ratio < 0.10:
        return "en"
    return "zh_en"
