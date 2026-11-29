from datetime import datetime, timedelta

import pytest

from app.application.dto import ParseResult
from app.application.rule_parser import FallbackParser, RuleBasedParser
from app.domain.entities import Kind
from app.domain.exceptions import LLMError, ParsingError

NOW = datetime(2026, 11, 20, 14, 30)  # Cuma


@pytest.fixture
def parser():
    return RuleBasedParser(now=lambda: NOW)


def tam(parser, text):
    sonuc = parser.parse(text)
    assert sonuc.is_complete, f"Eksik çıktı: {sonuc.missing}"
    return sonuc.commitment


def test_yarin_saat_ve_kisi(parser):
    c = tam(parser, "yarın 15:00'te Ayşe ile kahve")
    assert c.title == "Kahve"
    assert c.person == "Ayşe"
    assert c.kind == Kind.PROMISE
    assert c.start == datetime(2026, 11, 21, 15, 0)
    assert c.end - c.start == timedelta(hours=1)


def test_hafta_ici_gun_sabah_ve_sure(parser):
    c = tam(parser, "Pazartesi sabah 9da dişçi randevum var, 1 saat sürer")
    assert c.title == "Dişçi randevusu"
    assert c.kind == Kind.PLAN
    assert c.start == datetime(2026, 11, 23, 9, 0)
    assert c.end == datetime(2026, 11, 23, 10, 0)


def test_bugun_aksam(parser):
    c = tam(parser, "bugün akşam 8'de maç")
    assert c.title == "Maç"
    assert c.start == datetime(2026, 11, 20, 20, 0)


def test_haftaya_gun_ve_aralik(parser):
    c = tam(parser, "haftaya salı 14:00-16:00 proje toplantısı")
    assert c.title == "Proje toplantısı"
    assert c.start == datetime(2026, 11, 24, 14, 0)
    assert c.end == datetime(2026, 11, 24, 16, 0)


def test_gunluk_selamlama_plan_degildir(parser):
    sonuc = parser.parse("selam nasılsın")
    assert not sonuc.is_complete
    assert sonuc.missing == ("başlık", "tarih", "saat")
    assert "anlayamadım" in sonuc.question


def test_saat_yoksa_sadece_saat_sorulur(parser):
    sonuc = parser.parse("Cuma Ali'ye sunum yardımı")
    assert not sonuc.is_complete
    assert sonuc.missing == ("saat",)
    assert "saat" in sonuc.question


def test_ayni_gun_adi_gelecek_haftayi_alir_ve_not_dusulur(parser):
    sonuc = parser.parse("Cuma Ali'ye sunum yardımı 15:00")
    assert sonuc.commitment.start == datetime(2026, 11, 27, 15, 0)
    assert any("gelecek hafta" in n for n in sonuc.notes)


def test_bu_cuma_bugunu_kapsar(parser):
    c = tam(parser, "bu cuma 18:00 spor")
    assert c.start == datetime(2026, 11, 20, 18, 0)


def test_gun_ekleri_taninir(parser):
    for metin in ["perşembeye 16:00 rapor", "perşembe günü 16:00 rapor", "Perşembe'ye 16:00 rapor"]:
        assert tam(parser, metin).start == datetime(2026, 11, 26, 16, 0)


def test_belirsiz_saat_ogleden_sonra_sayilir_ve_not_dusulur(parser):
    sonuc = parser.parse("yarın 3'te toplantı")
    assert sonuc.commitment.start == datetime(2026, 11, 21, 15, 0)
    assert any("öğleden sonra" in n for n in sonuc.notes)


def test_acik_saat_icin_not_dusulmez(parser):
    assert parser.parse("yarın 15:00 toplantı").notes == ()
    assert parser.parse("yarın 09:00 toplantı").notes == ()


def test_aksam_yemegi_basligi_korunur_ve_saat_aksam_olur(parser):
    c = tam(parser, "akşam yemeği yarın 8'de")
    assert c.title == "Akşam yemeği"
    assert c.start == datetime(2026, 11, 21, 20, 0)


def test_ders_kelimesindeki_de_saat_eki_sanilmaz(parser):
    c = tam(parser, "salı 14-16 ders")
    assert c.title == "Ders"
    assert c.start == datetime(2026, 11, 24, 14, 0)
    assert c.end == datetime(2026, 11, 24, 16, 0)


def test_acik_tarih_ay_adi(parser):
    c = tam(parser, "25 kasım saat 10:30 doktor")
    assert c.start == datetime(2026, 11, 25, 10, 30)


def test_gecmis_ay_gelecek_yila_gecer(parser):
    c = tam(parser, "3 ocak 10:00 dişçi")
    assert c.start == datetime(2027, 1, 3, 10, 0)


def test_sayisal_tarih(parser):
    c = tam(parser, "5.12 14:00 Ayşe'ye ders")
    assert c.start == datetime(2026, 12, 5, 14, 0)
    assert c.person == "Ayşe"


def test_gecersiz_tarih_hata_verir(parser):
    with pytest.raises(ParsingError):
        parser.parse("31 şubat 10:00 test")


def test_sure_dakika_ve_yarim_saat(parser):
    assert tam(parser, "bu cuma 18:00 spor 90 dakika").end == datetime(2026, 11, 20, 19, 30)
    assert tam(parser, "yarın 09:00 spor yarım saat").end == datetime(2026, 11, 21, 9, 30)


def test_kucuk_harfli_isim_kesme_isaretiyle_bulunur(parser):
    c = tam(parser, "ali'yle perşembe 17:30'da kahve")
    assert c.person == "Ali"
    assert c.title == "Kahve"


def test_kisi_yoksa_plan_olur(parser):
    assert tam(parser, "yarın 10:00 spor").kind == Kind.PLAN


def test_buçuk(parser):
    assert tam(parser, "yarın saat 3 buçuk toplantı").start == datetime(2026, 11, 21, 15, 30)


def test_ogle_ve_gece(parser):
    assert tam(parser, "yarın öğlen 12 yemek").start == datetime(2026, 11, 21, 12, 0)
    assert tam(parser, "cumartesi gece 11'de film").start == datetime(2026, 11, 21, 23, 0)


def test_bos_cumle_hata_verir(parser):
    with pytest.raises(ParsingError):
        parser.parse("   ")


def test_turkce_buyuk_harf_i_dogru_cevrilir(parser):
    c = tam(parser, "yarın 15:00 İzmir'e yolculuk")
    assert c.person == "İzmir"


class _Sabit:
    def __init__(self, sonuc=None, hata=None):
        self.sonuc, self.hata, self.cagri = sonuc, hata, 0

    def parse(self, text):
        self.cagri += 1
        if self.hata:
            raise self.hata
        return self.sonuc


def test_yedek_yoksa_yerel_sonuc_doner(parser):
    zincir = FallbackParser(parser, None)
    assert not zincir.parse("selam nasılsın").is_complete


def test_tam_sonucta_yedege_gidilmez(parser):
    yedek = _Sabit(sonuc=ParseResult(commitment=None))
    zincir = FallbackParser(parser, yedek)
    assert zincir.parse("yarın 15:00 spor").is_complete
    assert yedek.cagri == 0


def test_eksik_sonucta_yedeğe_gidilir(parser):
    kayit = parser.parse("yarın 15:00 spor").commitment
    yedek = _Sabit(sonuc=ParseResult(commitment=kayit))
    zincir = FallbackParser(parser, yedek)
    assert zincir.parse("bi ara spor yapalım").is_complete
    assert yedek.cagri == 1


def test_yedek_hata_verirse_yerel_sonuc_korunur(parser):
    zincir = FallbackParser(parser, _Sabit(hata=LLMError("ağ yok")))
    sonuc = zincir.parse("Cuma Ali'ye sunum yardımı")
    assert not sonuc.is_complete
    assert sonuc.missing == ("saat",)
