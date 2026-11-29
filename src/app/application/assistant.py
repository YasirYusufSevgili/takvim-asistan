from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Callable

from app.application.dto import ParseResult
from app.application.interfaces import CommitmentRepository, LLMClient
from app.application.services import DAY_NAMES, CommitmentParser
from app.domain.entities import Commitment
from app.domain.exceptions import LLMError
from app.domain.rules import find_conflicts, suggest_slots, week_bounds, weekly_load_hours

SUGGESTION_DAYS = 3

_DECLINE_PROMPT = """Sen bir mesaj yazım asistanısın. Kullanıcı birine "evet" demeden önce takvimine baktı ve çakışma buldu.
Kullanıcı adına, karşı tarafa gönderilecek KISA (en fazla 3 cümle) bir Türkçe mesaj yaz.
Mesaj kibar olsun ve mazeret olarak kullanıcının o saatte başka işi olduğunu söylesin.
Üslup: __TONE__.
Kurallar:
- Tarihleri "24.11.2026" gibi değil, "Salı" gibi gün adıyla yaz.
- Boş zaman önerileri verildiyse SADECE onlardan 1 veya 2 tanesini öner. Listede olmayan hiçbir saat uydurma.
- Öneri yoksa saat önerme, uygun bir zamanı sonra haber vereceğini söyle.
Sadece mesajın kendisini yaz. Açıklama, tırnak işareti veya başlık ekleme."""


def format_when(dt: datetime) -> str:
    return f"{DAY_NAMES[dt.weekday()]} {dt:%H:%M}"


@dataclass(frozen=True)
class Evaluation:
    """Bir cümlenin değerlendirme sonucu."""

    parse: ParseResult
    conflicts: tuple[Commitment, ...] = ()
    weekly_load: float = 0.0  # yeni kayıt dahil, o haftanın toplam saati
    suggestions: tuple[tuple[datetime, datetime], ...] = ()

    @property
    def needs_info(self) -> bool:
        return not self.parse.is_complete

    @property
    def has_conflict(self) -> bool:
        return bool(self.conflicts)


class PromiseAssistant:
    """Cümleyi anlar, haftana bakar, çakışmayı bulur, boş saat önerir, ret mesajı yazar."""

    def __init__(
        self,
        repo: CommitmentRepository,
        llm: LLMClient,
        parser: CommitmentParser,
        now: Callable[[], datetime] = datetime.now,
    ) -> None:
        self._repo = repo
        self._llm = llm
        self._parser = parser
        self._now = now

    def evaluate(self, text: str) -> Evaluation:
        result = self._parser.parse(text)
        if not result.is_complete:
            return Evaluation(parse=result)

        new = result.commitment
        overlapping = self._repo.list_between(new.start, new.end)
        conflicts = find_conflicts(new, overlapping)

        day = new.start.date()
        week_start, week_end = week_bounds(day)
        week_items = self._repo.list_between(week_start, week_end)
        load = weekly_load_hours(week_items + [new], day)

        suggestions: tuple[tuple[datetime, datetime], ...] = ()
        if conflicts:
            horizon_start = datetime.combine(day, time.min)
            horizon_end = horizon_start + timedelta(days=SUGGESTION_DAYS + 1)
            busy = self._repo.list_between(horizon_start, horizon_end)
            suggestions = tuple(
                suggest_slots(
                    new.start,
                    busy,
                    new.end - new.start,
                    days_ahead=SUGGESTION_DAYS,
                    not_before=self._now(),
                )
            )

        return Evaluation(
            parse=result,
            conflicts=tuple(conflicts),
            weekly_load=load,
            suggestions=suggestions,
        )

    def confirm(self, commitment: Commitment) -> Commitment:
        """Kullanıcı onayladı: kaydı veritabanına yazar (çakışma olsa bile, karar kullanıcının)."""
        return self._repo.add(commitment)

    def draft_decline(
        self,
        new: Commitment,
        conflicts: tuple[Commitment, ...],
        suggestions: tuple[tuple[datetime, datetime], ...] = (),
        tone: str = "samimi ve sıcak",
    ) -> str:
        system = _DECLINE_PROMPT.replace("__TONE__", tone)
        lines = [f"Gelen istek: {new.title}"]
        if new.person:
            lines.append(f"İsteyen kişi: {new.person}")
        lines.append(f"İstenen zaman: {format_when(new.start)}-{new.end:%H:%M}")
        lines.append("Kullanıcının o saatteki işleri:")
        for c in conflicts:
            lines.append(f"- {c.title} ({c.start:%H:%M}-{c.end:%H:%M})")
        if suggestions:
            options = "; ".join(f"{format_when(s)}-{e:%H:%M}" for s, e in suggestions)
        else:
            options = "yok"
        lines.append(f"Önerilebilecek boş zaman: {options}")

        message = self._llm.complete(system, "\n".join(lines)).strip().strip('"').strip()
        if not message:
            raise LLMError("Model boş mesaj döndürdü.")
        return message
