"""Project Gutenberg plain-text cleaning and real chapter splitting for full books.

Turns a raw Gutenberg ``.txt`` download into a list of readable chapters:
  * strips the Project Gutenberg licence header/footer (a short credit line is kept by the caller),
  * removes ``[Illustration]`` markers and ``_italic_`` underscores,
  * unwraps hard-wrapped prose paragraphs (verse/lists keep their line breaks),
  * detects real chapter headings (CHAPTER I, BOOK II, LETTER 3, bare roman numerals,
    "THE FIRST BOOK", ALL-CAPS story titles, ...), skips tables of contents,
    merges label-only/tiny sections and splits over-long ones.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

PARSER_VERSION = 4

MIN_SECTION_WORDS = 150
MAX_SECTION_WORDS = 12000
TARGET_SPLIT_WORDS = 6000
MAX_CHAPTERS = 160

_ROMAN = r"[IVXLCDM]{1,8}"
_NUM_WORDS = (
    "ONE|TWO|THREE|FOUR|FIVE|SIX|SEVEN|EIGHT|NINE|TEN|ELEVEN|TWELVE|THIRTEEN|FOURTEEN|FIFTEEN|"
    "SIXTEEN|SEVENTEEN|EIGHTEEN|NINETEEN|TWENTY(?:[- ](?:ONE|TWO|THREE|FOUR|FIVE|SIX|SEVEN|EIGHT|NINE))?|"
    "THIRTY|FORTY|FIFTY|FIRST|SECOND|THIRD|FOURTH|FIFTH|SIXTH|SEVENTH|EIGHTH|NINTH|TENTH|ELEVENTH|TWELFTH|LAST"
)
_KEYWORDS = (
    "CHAPTER|CHAP\\.|BOOK|PART|LETTER|STAVE|ADVENTURE|ACT|SECTION|LECTURE|ESSAY|CANTO|EPISODE|VOLUME"
)

KEYWORD_HEADING_RE = re.compile(
    rf"^(?P<kw>{_KEYWORDS})\s*(?P<num>{_ROMAN}|\d{{1,3}}|(?:{_NUM_WORDS}))\b\.?"
    rf"(?:\s*[:.\-\u2013\u2014]*\s*(?P<rest>.{{0,110}}))?$",
    re.IGNORECASE,
)
ORDINAL_BOOK_RE = re.compile(rf"^THE\s+(?:{_NUM_WORDS})\s+(?:BOOK|PART|CHAPTER)\.?$", re.IGNORECASE)
_VALID_ROMAN = r"(?=[IVXLCDM]{1,8}\b)(?:M{0,3}(?:CM|CD|D?C{0,3})(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3}))"
BARE_NUMERAL_RE = re.compile(rf"^(?P<num>{_VALID_ROMAN}|\d{{1,3}})\.?$")
NUMERAL_TITLE_RE = re.compile(rf"^(?P<num>{_VALID_ROMAN})\.\s+(?P<rest>[A-Z\"'\u201c].{{1,90}})$")
_SINGLE_LETTER_NOT_NUMERAL = {"L", "C", "D", "M"}
STANDALONE_WORD_HEADINGS = {
    "PREFACE", "INTRODUCTION", "PROLOGUE", "EPILOGUE", "CONCLUSION", "APPENDIX", "POSTSCRIPT",
    "AFTERWORD", "FOREWORD", "INTRODUCTORY", "AUTHOR'S PREFACE", "TRANSLATOR'S PREFACE",
    "PREFACE TO THE FIRST EDITION", "INTRODUCTORY NOTE", "FINALE",
}

SMALL_WORDS = {"a", "an", "and", "as", "at", "but", "by", "for", "in", "of", "on", "or", "the", "to", "with", "from", "into"}


@dataclass
class GutenbergChapter:
    chapter_number: int
    title: str
    content: str
    word_count: int


@dataclass
class _Section:
    title: str
    blocks: list[str]
    kind: str  # keyword | bare | caps | front | split

    @property
    def words(self) -> int:
        return sum(len(b.split()) for b in self.blocks)


def strip_gutenberg_boilerplate(raw_text: str) -> str:
    text = raw_text.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")
    start = re.search(r"^\*\*\*\s*START OF (?:THE|THIS) PROJECT GUTENBERG E-?BOOK[^\n]*$", text, re.I | re.M)
    end = re.search(r"^\*\*\*\s*END OF (?:THE|THIS) PROJECT GUTENBERG E-?BOOK[^\n]*$", text, re.I | re.M)
    body = text[start.end() if start else 0 : end.start() if end else len(text)]
    # Older files: "End of the Project Gutenberg EBook of ..." line before the licence
    tail = re.search(r"^\s*End of (?:the )?Project Gutenberg'?s? .*$", body, re.I | re.M)
    if tail and tail.start() > len(body) * 0.8:
        body = body[: tail.start()]
    return body.strip("\n")


def parse_metadata(raw_text: str) -> dict[str, str]:
    head = raw_text[:6000]
    meta = {}
    for key in ("Title", "Author", "Translator", "Release date", "Language"):
        m = re.search(rf"^{key}:\s*(.+(?:\n {{2,}}.+)*)$", head, re.M | re.I)
        if m:
            meta[key.lower()] = re.sub(r"\s+", " ", m.group(1)).strip()
    return meta


def _clean_inline(text: str) -> str:
    def _illus(m: re.Match) -> str:
        inner = m.group(0)
        hm = re.search(r"\b(CHAPTER|Chapter)\s+([IVXLCDM]+|\d+)\.?", inner)
        return f"\n\n{hm.group(1)} {hm.group(2)}.\n\n" if hm else ""

    text = re.sub(r"\[Illustration[^\]]*\]", _illus, text, flags=re.S | re.I)
    text = re.sub(r"\[Footnote[^\]]{0,4000}\]", "", text, flags=re.S)  # inline footnotes clutter reading
    text = re.sub(r"(?<![\w_])_([^_\n][^_]{0,400}?)_(?![\w_])", r"\1", text)
    text = text.replace("\t", "    ")
    return text


def _blocks(text: str) -> list[list[str]]:
    out: list[list[str]] = []
    cur: list[str] = []
    for line in text.split("\n"):
        if line.strip():
            cur.append(line.rstrip())
        elif cur:
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return out


def _render_block(lines: list[str]) -> str:
    stripped = [ln.strip() for ln in lines]
    if len(stripped) == 1:
        return re.sub(r"\s{2,}", " ", stripped[0])
    avg = sum(len(s) for s in stripped) / len(stripped)
    indented = sum(1 for ln in lines if ln.startswith("  ")) / len(lines)
    lined = sum(1 for s in stripped if len(s) < 48) / len(stripped)
    if avg < 46 or (lined > 0.6 and len(stripped) >= 3) or (indented > 0.7 and avg < 60):
        # verse, letters' addresses, tables: keep line breaks
        return "\n".join(re.sub(r"\s{2,}", " ", s) for s in stripped)
    joined = " ".join(stripped)
    joined = re.sub(r"(\w)- (\w)", r"\1-\2", joined) if False else joined
    return re.sub(r"\s{2,}", " ", joined)


def _smart_title(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"^[~*=#\-\u2013\u2014:.\s]+", "", text)
    text = re.sub(r"\s*~+\s*", " ", text)
    text = text.strip().strip(".").strip()
    letters = [c for c in text if c.isalpha()]
    if letters and sum(1 for c in letters if c.isupper()) / len(letters) > 0.8:
        words = text.lower().split(" ")
        out = []
        for i, w in enumerate(words):
            if re.fullmatch(r"[ivxlcdm]+\.?", w) and len(w) <= 6 and w not in {"i", "dim", "mix", "civil", "vivid", "mild", "livid", "lid", "did", "mid"} or w in {"i."}:
                out.append(w.upper())
            elif i > 0 and w in SMALL_WORDS:
                out.append(w)
            else:
                out.append(w[:1].upper() + w[1:])
        text = " ".join(out)
        text = re.sub(r"\bMr\b", "Mr", text)
    return text[:140]


def _is_short_title_line(line: str) -> bool:
    s = line.strip()
    if not s or len(s) > 90:
        return False
    if s.endswith((",", ";")):
        return False
    if KEYWORD_HEADING_RE.match(s) or BARE_NUMERAL_RE.match(s):
        return False
    words = s.split()
    return 1 <= len(words) <= 14


def _looks_like_title(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    if letters and sum(1 for c in letters if c.isupper()) / len(letters) > 0.75:
        return True
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z'’-]*", text)]
    if not words:
        return False
    content = [w for w in words if w.lower() not in SMALL_WORDS]
    caps = sum(1 for w in content if w[0].isupper())
    return bool(content) and caps / len(content) >= 0.8 and not text.rstrip().endswith((".", "?", "!")) or (
        bool(content) and caps / len(content) >= 0.8 and len(words) <= 8
    )


def _toc_like(section: "_Section") -> bool:
    if not section.blocks:
        return True
    w = section.words
    return w < 400 and w / max(1, len(section.blocks)) < 12


def _heading_from_block(blocks: list[list[str]], i: int) -> tuple[str, str, int] | None:
    """Return (kind, title, blocks_consumed) if block i is a chapter heading."""
    block = blocks[i]
    first = block[0].strip()
    if len(first) > 110:
        return None
    if len(block) > 3:
        return None

    kind = None
    title = None
    needs_sub = False
    m = KEYWORD_HEADING_RE.match(first)
    if m and len(block) <= 4:
        kw = m.group("kw").rstrip(".").capitalize()
        num = m.group("num")
        rest = (m.group("rest") or "").strip()
        if rest and re.match(r"^\d+$", rest):  # page numbers inside contents tables
            return None
        kind = "keyword"
        title = f"{kw} {num.upper() if re.fullmatch(_ROMAN, num, re.I) else num.capitalize()}"
        if rest:
            title = f"{title}. {_smart_title(rest)}" if _smart_title(rest) else title
        else:
            needs_sub = True
        if len(block) >= 2:
            subs = [x.strip() for x in block[1:]]
            sub = " ".join(subs)
            if all(_is_short_title_line(x) or len(x) <= 90 for x in subs) and len(sub) <= 220 and not sub.endswith((",", ";")):
                title = f"{title}. {_smart_title(sub)}" if needs_sub else f"{title} {_smart_title(sub)}"
                needs_sub = False
            else:
                return None
    elif len(block) == 1 and ORDINAL_BOOK_RE.match(first):
        kind, title = "keyword", _smart_title(first)
    elif len(block) <= 2 and BARE_NUMERAL_RE.match(first) and first.rstrip(".") not in _SINGLE_LETTER_NOT_NUMERAL:
        kind = "bare"
        num = BARE_NUMERAL_RE.match(first).group("num")
        title = f"Chapter {num}"
        needs_sub = True
        if len(block) == 2:
            sub = block[1].strip()
            if not _is_short_title_line(sub):
                return None
            title = f"{num}. {_smart_title(sub)}"
            needs_sub = False
    elif (
        len(block) == 1
        and NUMERAL_TITLE_RE.match(first)
        and len(first) <= 80
        and not first.endswith((",", ";"))
        and NUMERAL_TITLE_RE.match(first).group("num") not in _SINGLE_LETTER_NOT_NUMERAL
        and _looks_like_title(NUMERAL_TITLE_RE.match(first).group("rest"))
    ):
        mm = NUMERAL_TITLE_RE.match(first)
        kind, title = "bare", f"{mm.group('num')}. {_smart_title(mm.group('rest'))}"
    else:
        return None

    consumed = 1
    if needs_sub and i + 1 < len(blocks):
        nxt = blocks[i + 1]
        if len(nxt) <= 2 and all(_is_short_title_line(x) for x in nxt):
            sub = " ".join(x.strip() for x in nxt)
            if len(sub) <= 110:
                title = f"{title}. {_smart_title(sub)}" if kind == "keyword" else f"{title.replace('Chapter ', '')}. {_smart_title(sub)}"
                consumed = 2
    return kind, title, consumed


def _caps_heading(block: list[str]) -> str | None:
    if len(block) != 1:
        return None
    s = block[0].strip()
    if len(s) > 70 or len(s) < 3:
        return None
    letters = [c for c in s if c.isalpha()]
    if len(letters) < 3 or any(c.islower() for c in letters):
        return None
    if s.upper() in STANDALONE_WORD_HEADINGS:
        return _smart_title(s)
    words = s.split()
    if not (1 <= len(words) <= 10):
        return None
    if re.fullmatch(r"[\W\d_]+", s) or re.match(r"^(THE END|FINIS)\.?$", s):
        return None
    return _smart_title(s)


def _make_sections(blocks: list[list[str]], use_caps: bool) -> tuple[list[str], list[_Section]]:
    front: list[str] = []
    sections: list[_Section] = []
    i = 0
    while i < len(blocks):
        head = _heading_from_block(blocks, i)
        if head is None and use_caps:
            t = _caps_heading(blocks[i])
            if t:
                head = ("caps", t, 1)
        if head is None and len(blocks[i]) == 1 and blocks[i][0].strip().upper().rstrip(".") in STANDALONE_WORD_HEADINGS:
            head = ("word", _smart_title(blocks[i][0]), 1)
        if head:
            kind, title, consumed = head
            sections.append(_Section(title=title, blocks=[], kind=kind))
            i += consumed
            continue
        rendered = _render_block(blocks[i])
        if sections:
            sections[-1].blocks.append(rendered)
        else:
            front.append(rendered)
        i += 1
    return front, sections


def _merge_and_split(front: list[str], sections: list[_Section], min_words: int) -> list[_Section]:
    # 1. find body start: first section with enough words
    def _key(sec: _Section) -> str:
        return " ".join(sec.title.lower().replace(".", " ").split()[:2])

    big = next((k for k, s in enumerate(sections) if s.words >= 1000), None)
    toc_front: list[_Section] = []
    # Contents tables that sit after a preface: tiny, list-like sections whose heading repeats later
    if big is not None:
        keys = [_key(x) for x in sections]
        filtered: list[_Section] = []
        for k, sec in enumerate(sections):
            if k > big and sec.words < 400 and _toc_like(sec) and keys[k] in set(keys[k + 1 :]):
                continue
            filtered.append(sec)
        sections = filtered
    if big is not None and big > 0:
        keep: list[_Section] = []
        head = sections[:big]
        # keep a label (e.g. "BOOK I") that sits right before the first long section
        label = head[-1] if head and head[-1].words <= 12 and head[-1].kind in {"keyword", "word", "bare"} else None
        later_keys = {_key(x) for x in sections[big:]}
        for k, s in enumerate(head):
            if s is label:
                keep.append(s)
            elif _toc_like(s) or (_key(s) in later_keys and s.words < 1000):
                toc_front.append(s)
            else:
                keep.append(s)
        sections = keep + sections[big:]
    start = next((k for k, s in enumerate(sections) if s.words >= min_words), None)
    if start is None:
        return []
    front_blocks = list(front)
    for s in toc_front:
        front_blocks.append(s.title)
        front_blocks.extend(s.blocks)
    pre = sections[:start]
    carry_label: _Section | None = None
    if pre and pre[-1].words <= 12 and pre[-1].kind in {"keyword", "word", "bare"}:
        carry_label = pre.pop()
    for s in pre:
        front_blocks.append(s.title)
        front_blocks.extend(s.blocks)

    out: list[_Section] = []
    prose_words = sum(len(b.split()) for b in front_blocks if len(b.split()) >= 20)
    if prose_words >= 120:
        out.append(_Section(title="Introduction" if prose_words >= 3000 else ("Opening Pages" if prose_words >= 1500 else "Front Matter"), blocks=front_blocks, kind="front"))

    pending: list[_Section] = [carry_label] if carry_label else []
    for s in sections[start:]:
        pending.append(s)
        total = sum(p.words for p in pending)
        if total < min_words:
            continue
        if len(pending) == 1:
            out.append(s)
        else:
            label_only = all(p.words <= 12 for p in pending[:-1])
            if label_only:
                title = " · ".join(p.title for p in pending)
                blocks = [b for p in pending for b in p.blocks]
            else:
                title = f"{pending[0].title} – {pending[-1].title}"
                blocks = []
                for p in pending:
                    blocks.append(p.title)
                    blocks.extend(p.blocks)
            out.append(_Section(title=title[:160], blocks=blocks, kind="merged"))
        pending = []
    if pending:
        tail_blocks = []
        for p in pending:
            tail_blocks.append(p.title)
            tail_blocks.extend(p.blocks)
        if out and sum(p.words for p in pending) < min_words:
            out[-1].blocks.extend(tail_blocks)
        else:
            out.append(_Section(title=pending[0].title, blocks=tail_blocks[1:], kind="merged"))

    # 2. split very long sections at paragraph boundaries
    final: list[_Section] = []
    for s in out:
        if s.words <= MAX_SECTION_WORDS:
            final.append(s)
            continue
        parts: list[list[str]] = [[]]
        count = 0
        for b in s.blocks:
            bw = len(b.split())
            if count >= TARGET_SPLIT_WORDS and parts[-1]:
                parts.append([])
                count = 0
            parts[-1].append(b)
            count += bw
        if len(parts) > 1 and sum(len(b.split()) for b in parts[-1]) < 800:
            last = parts.pop()
            parts[-1].extend(last)
        for n, blocks in enumerate(parts, start=1):
            title = s.title if len(parts) == 1 else f"{s.title} (Part {n} of {len(parts)})"
            final.append(_Section(title=title, blocks=blocks, kind="split"))
    return final


def _bucket_fallback(front: list[str], sections: list[_Section], target: int = 4000) -> list[_Section]:
    blocks = list(front)
    for s in sections:
        blocks.append(s.title)
        blocks.extend(s.blocks)
    out: list[_Section] = []
    cur: list[str] = []
    count = 0
    for b in blocks:
        if count >= target and cur:
            out.append(_Section(title=f"Part {len(out) + 1}", blocks=cur, kind="split"))
            cur, count = [], 0
        cur.append(b)
        count += len(b.split())
    if cur:
        out.append(_Section(title=f"Part {len(out) + 1}", blocks=cur, kind="split"))
    return out


def split_gutenberg_book(raw_text: str) -> list[GutenbergChapter]:
    body = _clean_inline(strip_gutenberg_boilerplate(raw_text))
    blocks = _blocks(body)
    if not blocks:
        return []

    result: list[_Section] = []
    for use_caps in (False, True):
        front, sections = _make_sections(blocks, use_caps=use_caps)
        real = [s for s in sections if s.words >= MIN_SECTION_WORDS]
        if len(real) < 3:
            continue
        min_words = MIN_SECTION_WORDS
        merged = _merge_and_split(front, sections, min_words)
        while len(merged) > MAX_CHAPTERS and min_words < 6000:
            min_words *= 2
            merged = _merge_and_split(front, sections, min_words)
        if len(merged) >= 2:
            result = merged
            break
    if not result:
        front, sections = _make_sections(blocks, use_caps=False)
        result = _bucket_fallback(front, sections)

    seen_titles: dict[str, int] = {}
    for s in result:
        key = s.title.strip().lower()
        if key in seen_titles:
            seen_titles[key] += 1
            s.title = f"{s.title} (continued{'' if seen_titles[key] == 2 else ' ' + str(seen_titles[key] - 1)})"
        else:
            seen_titles[key] = 1

    chapters: list[GutenbergChapter] = []
    for n, s in enumerate(result, start=1):
        content = "\n\n".join(b for b in s.blocks if b.strip()).strip()
        if not content:
            continue
        chapters.append(
            GutenbergChapter(
                chapter_number=len(chapters) + 1,
                title=s.title.strip() or f"Chapter {n}",
                content=content,
                word_count=len(content.split()),
            )
        )
    return chapters
