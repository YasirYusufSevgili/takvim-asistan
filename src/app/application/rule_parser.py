"""Kural tabanlı Türkçe ayrıştırıcı: internet ve API gerektirmez, milisaniyede çalışır.

Cümleyi sırayla ayrıştırır (süre, tarih, gün, saat, kişi) ve her bulduğu parçayı
"tüketir". Geriye kalan kelimeler başlığı oluşturur.
"""

import re
from datetime import date, datetime, time, timedelta
from typing import Callable

from app.application.dto import ParseResult
from app.application.services import DAY_NAMES, DEFAULT_DURATION_MIN
from app.domain.entities import Commitment, Kind
from app.domain.exceptions import DomainError, LLMError, ParsingError

WEEKDAYS = {
    "pazartesi": 0, "salı": 1, "çarşamba": 2, "perşembe": 3,
    "cuma": 4, "cumartesi": 5, "pazar": 6,
}
MONTHS = {
    "ocak": 1, "şubat": 2, "mart": 3, "nisan": 4, "mayıs": 5, "haziran": 6,
    "temmuz": 7, "ağustos": 8, "eylül": 9, "ekim": 10, "kasım": 11, "aralık": 12,
}
PERIODS = {"sabah": "am", "öğlen": "noon", "öğle": "noon", "akşam": "pm", "gece": "night"}

_PERIOD_WORDS = r"öğleden\s+sonra|sabah|öğlen|öğle|akşam|gece"
_DAY_WORDS = "|".join(sorted(WEEKDAYS, key=len, reverse=True))
_MONTH_WORDS = "|".join(MONTHS)
_LOC = r"(?:'?(?:da|de|ta|te)(?![\w]))"

# Kelimenin sonundaki hâl ekleri: "cumaya", "salıya", "pazartesiye", "cuma'dan"
_DAY_SUFFIX = r"(?:'?(?:y[ae]|[ae]|y?[ıiuü]|[dt][ae]n?|n?[ıiuü]n|s[ıiuü]))?"

_RE_DUR_HALF = re.compile(r"\byarım\s+saat(?:lik)?\b")
_RE_DUR_ONEHALF = re.compile(r"\bbir\s+buçuk\s+saat(?:lik)?\b")
_RE_DUR_HOUR = re.compile(r"(?<![\d:.,])(\d+(?:[.,]\d+)?)\s*saat(?:lik)?\b(?!\s*sonra)")
_RE_DUR_ONE_HOUR = re.compile(r"\bbir\s+saat(?:lik)?\b(?!\s*sonra)")
_RE_DUR_MIN = re.compile(r"(?<![\d:.,])(\d+)\s*(?:dakika|dk)(?:lık)?\b")

_RE_DATE_NUM = re.compile(r"(?<![\d:.,/])(\d{1,2})[./](\d{1,2})(?:[./](\d{4}|\d{2}))?(?![\d:])")
_RE_DATE_MONTH = re.compile(
    rf"(?<![\d:.,/])(\d{{1,2}})\s+({_MONTH_WORDS})\w*(?:\s+(\d{{4}}))?\b"
)

_RE_REL_DAY = re.compile(r"\b(bugün|yarından\s+sonra|yarın|öbür\s+gün|ertesi\s+gün)\b")
_RE_WEEKDAY = re.compile(
    rf"(?:\b(haftaya|bu|önümüzdeki|gelecek)\s+)?\b({_DAY_WORDS}){_DAY_SUFFIX}(?:\s+günü?)?(?![\w])"
)

_RE_RANGE = re.compile(
    rf"(?:(?P<p>{_PERIOD_WORDS})\w*\s+)?(?:saat\s+)?"
    rf"(?<![\d:.,])(?P<h1>\d{{1,2}})(?::(?P<m1>\d{{2}}))?\s*{_LOC}?\s*"
    rf"(?:-|–|—|\bile\b|\bila\b)\s*"
    rf"(?P<h2>\d{{1,2}})(?::(?P<m2>\d{{2}}))?(?![\d:])(?:\s*{_LOC})?(?:\s+arası(?:nda)?)?"
)
_RE_TIME = re.compile(
    rf"(?:(?P<p>{_PERIOD_WORDS})\w*\s+)?(?P<saat>saat\s+)?"
    rf"(?<![\d:.,])(?P<h>\d{{1,2}})(?::(?P<m>\d{{2}}))?(?![\d:])"
    rf"(?P<buc>\s*buçuk\b)?(?P<suf>{_LOC}(?![\w]))?"
)
_RE_PERIOD_ANY = re.compile(rf"\b({_PERIOD_WORDS})")

_LETTER = r"[^\W\d_]"
_RE_PERSON_APOS = re.compile(
    rf"\b({_LETTER}{{2,}})'(?:y?[ae]|y?[ıiuü]|y?l[ae]|n?[ıiuü]n|[dt][ae]n?)(?![\w])"
)
_RE_PERSON_ILE = re.compile(rf"\b([A-ZÇĞİÖŞÜ]{_LETTER}+)\s+ile\b")

_EDGE_WORDS = {
    "ile", "için", "ve", "var", "yok", "olacak", "lazım", "gerek", "gerekiyor",
    "gerekli", "sürer", "sürüyor", "sürecek", "kadar", "de", "da", "bir",
}
_GREETINGS = {
    "selam", "merhaba", "nasılsın", "nasılsınız", "naber", "teşekkürler",
    "sağol", "günaydın", "iyi", "akşamlar", "geceler", "hey", "slm",
}
_NOT_NAMES = set(WEEKDAYS) | set(MONTHS) | {"bugün", "yarın", "haftaya", "bu", "saat"}
_POSSESSIVE_ALONE = {"randevum": "randevu", "toplantım": "toplantı", "dersim": "ders", "sınavım": "sınav"}
_POSSESSIVE_COMPOUND = {
    "randevum": "randevusu", "toplantım": "toplantısı", "dersim": "dersi", "sınavım": "sınavı",
}


def _lower(text: str) -> str:
    return text.replace("İ", "i").replace("I", "ı").lower()


def _cap(word: str) -> str:
    if not word:
        return word
    first = {"i": "İ", "ı": "I"}.get(word[0], word[0].upper())
    return first + word[1:]


class _Text:
    """Cümle üzerinde 'bulduğunu tüket' mantığı. Konumlar orijinal metinle hizalı kalır."""

    def __init__(self, text: str) -> None:
        self.orig = re.sub(r"[’‘´`]", "'", text.strip())
        self.low = _lower(self.orig)
        self.used = [False] * len(self.orig)

    def view(self, source: str = "low") -> str:
        s = self.low if source == "low" else self.orig
        return "".join(" " if u else ch for ch, u in zip(s, self.used))

    def consume(self, match: re.Match, group: int = 0) -> None:
        a, b = match.span(group)
        for i in range(a, b):
            self.used[i] = True

    def leftover(self) -> str:
        return re.sub(r"\s+", " ", self.view("orig")).strip()


def _valid_hm(h: int, m: int) -> bool:
    return 0 <= h <= 24 and 0 <= m <= 59


def _resolve_hour(h: int, m: int, period: str | None, explicit: bool) -> tuple[int, bool]:
    """Saati 24 saat biçimine çevirir. Dönüş: (saat, tahmin_edildi_mi)."""
    if period == "pm":
        return (h + 12 if h < 12 else h), False
    if period == "noon":
        return (h + 12 if 1 <= h <= 5 else h), False
    if period == "night":
        if h == 12:
            return 0, False
        return (h + 12 if 6 <= h < 12 else h), False
    if period == "am":
        return (0 if h == 12 else h), False
    if not explicit and 1 <= h <= 6:
        return h + 12, True  # "3'te" -> büyük ihtimalle öğleden sonra
    return h, False


def _period_key(raw: str | None) -> str | None:
    if not raw:
        return None
    raw = re.sub(r"\s+", " ", raw)
    if raw.startswith("öğleden"):
        return "pm"
    return PERIODS.get(raw)


class RuleBasedParser:
    """Doğal dil cümlesini Commitment'a çevirir. İnternet ve model gerektirmez."""

    def __init__(self, now: Callable[[], datetime] = datetime.now) -> None:
        self._now = now

    # ---------------------------------------------------------------- ana akış
    def parse(self, text: str) -> ParseResult:
        if not text or not text.strip():
            raise ParsingError("Boş cümle.")

        t = _Text(text)
        today = self._now().date()
        notes: list[str] = []

        duration = self._take_duration(t)
        explicit_day = self._take_explicit_date(t, today)
        weekday_day = self._take_weekday_or_relative(t, today, notes)
        day = explicit_day or weekday_day

        start_t, end_t, time_notes = self._take_time(t)
        notes.extend(time_notes)

        person = self._take_person(t)
        title = self._clean_title(t.leftover())

        missing = []
        if not title:
            missing.append("başlık")
        if day is None:
            missing.append("tarih")
        if start_t is None:
            missing.append("saat")
        if missing:
            return self._missing(tuple(missing), tuple(notes), anything_found=bool(
                day or start_t or person or duration
            ))

        start = datetime.combine(day, start_t)
        if end_t is not None:
            end = datetime.combine(day, end_t)
        else:
            end = start + timedelta(minutes=duration or DEFAULT_DURATION_MIN)
        if end <= start:
            raise ParsingError("Bitiş saati başlangıçtan sonra olmalı.")

        kind = Kind.PROMISE if person else Kind.PLAN
        commitment = Commitment(title=title, start=start, end=end, kind=kind, person=person)
        return ParseResult(commitment=commitment, notes=tuple(notes))

    @staticmethod
    def _missing(missing: tuple[str, ...], notes: tuple[str, ...], anything_found: bool) -> ParseResult:
        if anything_found:
            question = f"Şu bilgi eksik: {', '.join(missing)}. Ekleyebilir misin?"
        else:
            question = (
                "Bunu bir plan ya da söz olarak anlayamadım. "
                "Örneğin: \"Cuma 15:00'te Ali'ye sunum yardımı\" gibi yazabilirsin."
            )
        return ParseResult(commitment=None, missing=missing, question=question, notes=notes)

    # ------------------------------------------------------------------- süre
    @staticmethod
    def _take_duration(t: _Text) -> int | None:
        total = 0.0
        found = False
        for regex, fn in (
            (_RE_DUR_ONEHALF, lambda m: 90),
            (_RE_DUR_HALF, lambda m: 30),
            (_RE_DUR_HOUR, lambda m: float(m.group(1).replace(",", ".")) * 60),
            (_RE_DUR_ONE_HOUR, lambda m: 60),
            (_RE_DUR_MIN, lambda m: int(m.group(1))),
        ):
            while True:
                m = regex.search(t.view())
                if not m:
                    break
                total += fn(m)
                found = True
                t.consume(m)
        return int(total) if found and total > 0 else None

    # ----------------------------------------------------------------- tarihler
    @staticmethod
    def _take_explicit_date(t: _Text, today: date) -> date | None:
        view = t.view()
        for m in _RE_DATE_MONTH.finditer(view):
            day, month = int(m.group(1)), MONTHS[m.group(2)]
            year = int(m.group(3)) if m.group(3) else None
            result = RuleBasedParser._build_date(day, month, year, today)
            t.consume(m)
            return result
        for m in _RE_DATE_NUM.finditer(view):
            day, month = int(m.group(1)), int(m.group(2))
            if not (1 <= month <= 12 and 1 <= day <= 31):
                continue  # "15.30" gibi saat yazımı olabilir
            raw_year = m.group(3)
            year = None
            if raw_year:
                year = int(raw_year) + (2000 if len(raw_year) == 2 else 0)
            result = RuleBasedParser._build_date(day, month, year, today)
            t.consume(m)
            return result
        return None

    @staticmethod
    def _build_date(day: int, month: int, year: int | None, today: date) -> date:
        try:
            if year is not None:
                return date(year, month, day)
            candidate = date(today.year, month, day)
            if candidate < today:
                candidate = date(today.year + 1, month, day)
            return candidate
        except ValueError as exc:
            raise ParsingError(f"Geçersiz tarih: {day}.{month}") from exc

    @staticmethod
    def _take_weekday_or_relative(t: _Text, today: date, notes: list[str]) -> date | None:
        result: date | None = None

        m = _RE_REL_DAY.search(t.view())
        if m:
            word = re.sub(r"\s+", " ", m.group(1))
            offset = {"bugün": 0, "yarın": 1}.get(word, 2)
            result = today + timedelta(days=offset)
            t.consume(m)

        m = _RE_WEEKDAY.search(t.view())
        if m:
            prefix, name = m.group(1), m.group(2)
            weekday = WEEKDAYS[name]
            if prefix == "haftaya":
                monday = today - timedelta(days=today.weekday()) + timedelta(days=7)
                found = monday + timedelta(days=weekday)
            elif prefix == "bu":
                found = today + timedelta(days=(weekday - today.weekday()) % 7)
            else:
                ahead = (weekday - today.weekday()) % 7 or 7
                found = today + timedelta(days=ahead)
                if ahead == 7:
                    notes.append(
                        f"{DAY_NAMES[weekday]} dedin, bugün de {DAY_NAMES[weekday]} olduğu için "
                        f"gelecek haftayı ({found:%d.%m}) aldım."
                    )
            t.consume(m)
            if result is None:
                result = found
        return result

    # -------------------------------------------------------------------- saat
    def _take_time(self, t: _Text) -> tuple[time | None, time | None, list[str]]:
        notes: list[str] = []

        for m in _RE_RANGE.finditer(t.view()):
            h1, m1 = int(m.group("h1")), int(m.group("m1") or 0)
            h2, m2 = int(m.group("h2")), int(m.group("m2") or 0)
            if not (_valid_hm(h1, m1) and _valid_hm(h2, m2)):
                continue
            period = _period_key(m.group("p")) or self._period_hint(t, m)
            explicit1 = h1 >= 12 or m.group("h1").startswith("0")
            sh, guessed = _resolve_hour(h1, m1, period, explicit1)
            eh = h2
            if period:
                eh, _ = _resolve_hour(h2, m2, period, h2 >= 12)
            elif guessed and h2 < 12:
                eh = h2 + 12
            if (eh, m2) <= (sh, m1) and eh < 12:
                eh += 12
            if (eh, m2) <= (sh, m1) or eh > 24:
                continue
            if eh == 24:
                eh, m2 = 23, 59
            if guessed:
                notes.append(f"Saati öğleden sonra olarak anladım ({sh:02d}:{m1:02d}).")
            t.consume(m)
            return time(sh, m1), time(eh, m2), notes

        for m in _RE_TIME.finditer(t.view()):
            h, minute = int(m.group("h")), int(m.group("m") or 0)
            has_signal = bool(
                m.group("m") or m.group("saat") or m.group("p") or m.group("suf") or m.group("buc")
            )
            if not has_signal or not _valid_hm(h, minute) or h == 24:
                continue
            if m.group("buc"):
                minute = 30
            period = _period_key(m.group("p")) or self._period_hint(t, m)
            explicit = h >= 12 or m.group("h").startswith("0")
            hour, guessed = _resolve_hour(h, minute, period, explicit)
            if guessed:
                notes.append(f"Saati öğleden sonra olarak anladım ({hour:02d}:{minute:02d}).")
            t.consume(m)
            return time(hour, minute), None, notes

        return None, None, notes

    @staticmethod
    def _period_hint(t: _Text, m: re.Match) -> str | None:
        """'akşam yemeği 8'de' gibi: sabah/akşam kelimesi saate bitişik değilse bile ipucu olur."""
        found = _RE_PERIOD_ANY.search(t.view())
        return _period_key(found.group(1)) if found else None

    # -------------------------------------------------------------------- kişi
    @staticmethod
    def _take_person(t: _Text) -> str | None:
        m = _RE_PERSON_APOS.search(t.view("orig"))
        while m:
            if _lower(m.group(1)) not in _NOT_NAMES:
                t.consume(m)
                return _cap(_lower(m.group(1)))
            m = _RE_PERSON_APOS.search(t.view("orig"), m.end())
        m = _RE_PERSON_ILE.search(t.view("orig"))
        while m:
            if _lower(m.group(1)) not in _NOT_NAMES:
                t.consume(m)
                return m.group(1)
            m = _RE_PERSON_ILE.search(t.view("orig"), m.end())
        return None

    # ------------------------------------------------------------------ başlık
    @staticmethod
    def _clean_title(left: str) -> str | None:
        words = re.sub(r"[,;.!?]+", " ", left).split()
        while words and _lower(words[0]) in _EDGE_WORDS:
            words.pop(0)
        while words and _lower(words[-1]) in _EDGE_WORDS:
            words.pop()
        if not words:
            return None
        if all(_lower(w) in _GREETINGS for w in words):
            return None
        compound = len(words) > 1
        fixed = []
        for w in words:
            key = _lower(w)
            table = _POSSESSIVE_COMPOUND if compound else _POSSESSIVE_ALONE
            fixed.append(table.get(key, w))
        return _cap(" ".join(fixed))


class FallbackParser:
    """Önce yerel (kural tabanlı) ayrıştırıcıyı dener; çözemezse ve izin varsa modele sorar."""

    def __init__(self, primary, secondary=None) -> None:
        self._primary = primary
        self._secondary = secondary

    def parse(self, text: str) -> ParseResult:
        result = self._primary.parse(text)
        if result.is_complete or self._secondary is None:
            return result
        try:
            second = self._secondary.parse(text)
        except (DomainError, LLMError):
            return result
        return second if second.is_complete else result
