from datetime import datetime

import pytest

from app.application.decline_templates import TONES, TemplateDeclineWriter
from app.domain.entities import Commitment, Kind

YENI = Commitment(
    title="Sunum yardımı",
    start=datetime(2026, 11, 24, 15, 0),
    end=datetime(2026, 11, 24, 16, 0),
    kind=Kind.PROMISE,
    person="Ali",
)
DERS = Commitment(
    title="Dişçi randevusu",
    start=datetime(2026, 11, 24, 14, 0),
    end=datetime(2026, 11, 24, 16, 0),
    kind=Kind.PLAN,
)
ONERILER = (
    (datetime(2026, 11, 24, 16, 0), datetime(2026, 11, 24, 17, 0)),
    (datetime(2026, 11, 25, 10, 0), datetime(2026, 11, 25, 11, 0)),
    (datetime(2026, 11, 25, 15, 0), datetime(2026, 11, 25, 16, 0)),
)

yazar = TemplateDeclineWriter()


@pytest.mark.parametrize("ton", TONES)
def test_her_uslupta_zaman_ve_kisi_yer_alir(ton):
    mesaj = yazar.write(YENI, (DERS,), ONERILER, tone=ton)
    assert "Salı 15:00" in mesaj
    assert "Ali" in mesaj


@pytest.mark.parametrize("ton", TONES)
def test_cakisan_isin_adi_karsi_tarafa_sizdirilmaz(ton):
    for varyant in range(4):
        mesaj = yazar.write(YENI, (DERS,), ONERILER, tone=ton, variant=varyant)
        assert "Dişçi" not in mesaj
        assert "randevu" not in mesaj


@pytest.mark.parametrize("ton", TONES)
def test_en_fazla_iki_oneri_yazilir(ton):
    mesaj = yazar.write(YENI, (DERS,), ONERILER, tone=ton)
    assert "Salı 16:00" in mesaj
    assert "Çarşamba 10:00" in mesaj
    assert "Çarşamba 15:00" not in mesaj


@pytest.mark.parametrize("ton", TONES)
def test_oneri_yoksa_genel_cumle_kullanilir(ton):
    mesaj = yazar.write(YENI, (DERS,), (), tone=ton)
    assert mesaj
    assert "Çarşamba" not in mesaj


def test_tek_oneri_baglacsiz_yazilir():
    mesaj = yazar.write(YENI, (DERS,), ONERILER[:1], tone="samimi")
    assert "Salı 16:00 olur mu?" in mesaj


def test_samimi_iki_oneri_ya_da_ile_baglanir():
    assert "Salı 16:00 ya da Çarşamba 10:00 olur mu?" in yazar.write(YENI, (DERS,), ONERILER, tone="samimi")


def test_kisi_yoksa_isimsiz_selam():
    anonim = Commitment("Yardım", YENI.start, YENI.end, Kind.PROMISE, person=None)
    mesaj = yazar.write(anonim, (DERS,), ONERILER, tone="samimi")
    assert mesaj.startswith("Selam!")
    assert "None" not in mesaj


def test_varyantlar_farkli_cumle_uretir_ve_basa_doner():
    mesajlar = [yazar.write(YENI, (DERS,), ONERILER, tone="samimi", variant=v) for v in range(3)]
    assert len(set(mesajlar)) == 3
    assert yazar.write(YENI, (DERS,), ONERILER, tone="samimi", variant=3) == mesajlar[0]


def test_bilinmeyen_uslup_samimiye_duser():
    assert yazar.write(YENI, (DERS,), ONERILER, tone="bilinmeyen") == yazar.write(
        YENI, (DERS,), ONERILER, tone="samimi"
    )


def test_cift_bosluk_ve_bos_yer_tutucu_kalmaz():
    for ton in TONES:
        for v in range(3):
            mesaj = yazar.write(YENI, (DERS,), (), tone=ton, variant=v)
            assert "  " not in mesaj
            assert "{" not in mesaj and "}" not in mesaj


def test_resmi_selamdan_sonra_cumle_kucuk_harfle_devam_eder():
    mesaj = yazar.write(YENI, (DERS,), ONERILER, tone="resmi", variant=0)
    assert mesaj.startswith("Merhaba Ali, teklifiniz için teşekkür ederim.")


def test_isimsiz_kisa_mesaj_buyuk_harfle_baslar():
    anonim = Commitment("Yardım", YENI.start, YENI.end, Kind.PROMISE, person=None)
    assert yazar.write(anonim, (DERS,), (), tone="kısa", variant=1).startswith("O saat olmuyor.")


def test_ayni_gundeki_oneriler_gun_adi_tekrarlamadan_yazilir():
    ayni_gun = (
        (datetime(2026, 11, 24, 13, 0), datetime(2026, 11, 24, 14, 0)),
        (datetime(2026, 11, 24, 16, 0), datetime(2026, 11, 24, 17, 0)),
    )
    mesaj = yazar.write(YENI, (DERS,), ayni_gun, tone="samimi")
    assert "Salı 13:00 ya da 16:00 olur mu?" in mesaj


def test_istenen_saate_en_yakin_oneriler_secilir():
    oneriler = (
        (datetime(2026, 11, 24, 9, 0), datetime(2026, 11, 24, 10, 0)),
        (datetime(2026, 11, 24, 11, 30), datetime(2026, 11, 24, 12, 30)),
        (datetime(2026, 11, 24, 16, 0), datetime(2026, 11, 24, 17, 0)),
        (datetime(2026, 11, 24, 13, 0), datetime(2026, 11, 24, 14, 0)),
    )
    mesaj = yazar.write(YENI, (DERS,), oneriler, tone="samimi")  # istenen 15:00
    assert "13:00" in mesaj and "16:00" in mesaj
    assert "09:00" not in mesaj and "11:30" not in mesaj
