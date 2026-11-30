"""İnternetsiz uçtan uca deneme: anla -> takvime bak -> çakışmayı bul -> öner -> ret mesajı yaz."""

from datetime import datetime, time, timedelta

from app.application.assistant import PromiseAssistant, format_when
from app.application.decline_templates import TONES, TemplateDeclineWriter
from app.application.rule_parser import RuleBasedParser
from app.domain.entities import Commitment, Kind
from app.domain.exceptions import DomainError
from app.infrastructure.db.session import init_db, make_engine
from app.infrastructure.repositories import SqlCommitmentRepository

engine = make_engine("sqlite://")  # geçici, bellek içi
init_db(engine)
repo = SqlCommitmentRepository(engine)

yarin = datetime.combine(datetime.now().date() + timedelta(days=1), time.min)
repo.add(Commitment("Ders", yarin.replace(hour=14), yarin.replace(hour=16), Kind.PLAN))
repo.add(Commitment("Spor", yarin.replace(hour=18), yarin.replace(hour=19), Kind.PLAN))

assistant = PromiseAssistant(repo, None, RuleBasedParser())  # model yok, tamamen yerel
yazar = TemplateDeclineWriter()

print(f"Takvimin: yarın ({yarin:%d.%m}) 14:00-16:00 Ders, 18:00-19:00 Spor")
print("Bir söz ya da plan yaz, çakışma varsa ret mesajı hazırlayayım (boş Enter ile çıkış).")
print("Örnek: yarın 15:00'te Ali'ye sunum yardımı\n")

while True:
    try:
        cumle = input("> ").strip()
    except (EOFError, KeyboardInterrupt):
        break
    if not cumle:
        break
    try:
        sonuc = assistant.evaluate(cumle)
    except DomainError as exc:
        print(f"  HATA  {exc}\n")
        continue

    for not_ in sonuc.parse.notes:
        print(f"  not: {not_}")
    if sonuc.needs_info:
        print(f"  EKSİK  {sonuc.parse.question}\n")
        continue

    c = sonuc.parse.commitment
    print(f"  Anladım: {c.title} | {format_when(c.start)}-{c.end:%H:%M}" + (f" | kişi: {c.person}" if c.person else ""))
    print(f"  Bu haftaki yük: {sonuc.weekly_load:.1f} saat")
    if not sonuc.has_conflict:
        print("  Çakışma yok, kabul edebilirsin.\n")
        continue

    print("  ÇAKIŞMA: " + ", ".join(f"{x.title} ({x.start:%H:%M}-{x.end:%H:%M})" for x in sonuc.conflicts))
    if sonuc.suggestions:
        print("  Boş zamanlar: " + ", ".join(f"{format_when(a)}-{b:%H:%M}" for a, b in sonuc.suggestions))
    for ton in TONES:
        print(f"\n  [{ton}] " + yazar.write(c, sonuc.conflicts, sonuc.suggestions, tone=ton))
    print()
