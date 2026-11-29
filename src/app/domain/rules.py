from datetime import date, datetime, time, timedelta

from app.domain.entities import Commitment


def overlaps(a: Commitment, b: Commitment) -> bool:
    """İki kayıt zamanda kesişiyor mu? Arka arkaya olanlar çakışma sayılmaz."""
    return a.start < b.end and b.start < a.end


def find_conflicts(new: Commitment, existing: list[Commitment]) -> list[Commitment]:
    """Yeni kayıtla çakışan aktif kayıtları başlangıç saatine göre döndürür."""
    found = [c for c in existing if c.is_active and overlaps(new, c)]
    return sorted(found, key=lambda c: c.start)


def week_bounds(day: date) -> tuple[datetime, datetime]:
    """Verilen günün haftası: pazartesi 00:00 (dahil) -> sonraki pazartesi 00:00 (hariç)."""
    monday = day - timedelta(days=day.weekday())
    start = datetime.combine(monday, time.min)
    return start, start + timedelta(days=7)


def weekly_load_hours(existing: list[Commitment], day: date) -> float:
    """O hafta aktif kayıtların toplam saati. Hafta sınırını aşan kısım kesilir."""
    week_start, week_end = week_bounds(day)
    total = 0.0
    for c in existing:
        if not c.is_active:
            continue
        start = max(c.start, week_start)
        end = min(c.end, week_end)
        if start < end:
            total += (end - start).total_seconds() / 3600
    return total


def free_slots_on_day(
    day: date,
    existing: list[Commitment],
    duration: timedelta,
    day_start: time = time(9, 0),
    day_end: time = time(21, 0),
    step: timedelta = timedelta(minutes=30),
) -> list[tuple[datetime, datetime]]:
    """O gün, süreye sığan ve aktif kayıtlarla çakışmayan boş aralıklar."""
    active = [c for c in existing if c.is_active]
    slots = []
    cursor = datetime.combine(day, day_start)
    limit = datetime.combine(day, day_end)
    while cursor + duration <= limit:
        end = cursor + duration
        if not any(cursor < c.end and c.start < end for c in active):
            slots.append((cursor, end))
        cursor += step
    return slots


def suggest_slots(
    preferred: datetime,
    existing: list[Commitment],
    duration: timedelta,
    days_ahead: int = 3,
    limit: int = 3,
    min_gap: timedelta = timedelta(minutes=90),
    not_before: datetime | None = None,
) -> list[tuple[datetime, datetime]]:
    """İstenen zamana en yakın boş aralıklar. Birbirine çok yakın olanları eler."""
    candidates: list[tuple[datetime, datetime]] = []
    for offset in range(days_ahead + 1):
        day = preferred.date() + timedelta(days=offset)
        candidates.extend(free_slots_on_day(day, existing, duration))
    if not_before is not None:
        candidates = [s for s in candidates if s[0] >= not_before]

    candidates.sort(key=lambda s: abs(s[0] - preferred))
    chosen: list[tuple[datetime, datetime]] = []
    for slot in candidates:
        if all(abs(slot[0] - c[0]) >= min_gap for c in chosen):
            chosen.append(slot)
        if len(chosen) == limit:
            break
    return sorted(chosen)
