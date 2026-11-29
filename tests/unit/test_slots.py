from datetime import date, datetime, time, timedelta

from app.domain.entities import Commitment, Status
from app.domain.rules import free_slots_on_day, suggest_slots

HOUR = timedelta(hours=1)


def make(title, start_h, end_h, day=24, status=Status.PLANNED):
    return Commitment(
        title=title,
        start=datetime(2026, 11, day, start_h),
        end=datetime(2026, 11, day, end_h),
        status=status,
    )


def starts(slots):
    return [s.strftime("%H:%M") for s, _ in slots]


def test_bos_gunun_butun_saatleri_doner():
    slots = starts(free_slots_on_day(date(2026, 11, 24), [], HOUR))
    assert slots[0] == "09:00"
    assert slots[-1] == "20:00"


def test_dolu_aralik_atlanir_bitisik_olanlar_kabul_edilir():
    slots = starts(free_slots_on_day(date(2026, 11, 24), [make("Ders", 14, 16)], HOUR))
    assert "13:00" in slots  # 13-14, Ders'e bitişik
    assert "14:00" not in slots
    assert "15:00" not in slots
    assert "15:30" not in slots
    assert "16:00" in slots


def test_iptal_edilen_kayit_saati_bloklamaz():
    ders = make("Ders", 14, 16, status=Status.CANCELLED)
    assert "14:00" in starts(free_slots_on_day(date(2026, 11, 24), [ders], HOUR))


def test_gun_sonunu_asan_slot_olmaz():
    slots = free_slots_on_day(date(2026, 11, 24), [], timedelta(hours=3))
    assert all(end.time() <= time(21, 0) for _, end in slots)
    assert starts(slots)[-1] == "18:00"


def test_oneriler_cakismaz_yakindan_baslar_ve_sirali():
    existing = [make("Ders", 14, 16), make("Spor", 18, 19)]
    sonuc = suggest_slots(datetime(2026, 11, 24, 15, 0), existing, HOUR)
    assert len(sonuc) == 3
    assert sonuc == sorted(sonuc)
    for start, end in sonuc:
        assert not any(c.start < end and start < c.end for c in existing)
    assert "16:00" in starts(sonuc)


def test_oneriler_arasinda_en_az_bosluk_vardir():
    sonuc = suggest_slots(datetime(2026, 11, 24, 15, 0), [make("Ders", 14, 16)], HOUR)
    for (a, _), (b, _) in zip(sonuc, sonuc[1:]):
        assert b - a >= timedelta(minutes=90)


def test_gecmis_zamanlar_onerilmez():
    now = datetime(2026, 11, 24, 17, 0)
    sonuc = suggest_slots(datetime(2026, 11, 24, 15, 0), [], HOUR, not_before=now)
    assert sonuc
    assert all(start >= now for start, _ in sonuc)
