"""İnternetsiz deneme: kendi cümlelerini yaz, ayrıştırıcı ne anladığını göstersin."""

from app.application.rule_parser import RuleBasedParser
from app.domain.exceptions import DomainError

parser = RuleBasedParser()
print("Bir plan ya da söz yaz (çıkmak için boş bırakıp Enter'a bas).")
print("Örnek: Cuma 15:00'te Ali'ye sunum yardımı\n")

while True:
    try:
        cumle = input("> ").strip()
    except (EOFError, KeyboardInterrupt):
        break
    if not cumle:
        break
    try:
        sonuc = parser.parse(cumle)
    except DomainError as exc:
        print(f"  HATA  {exc}\n")
        continue
    if sonuc.is_complete:
        c = sonuc.commitment
        tur = "söz" if c.kind.value == "promise" else "plan"
        kisi = f" | kişi: {c.person}" if c.person else ""
        print(f"  OK  [{tur}] {c.title}{kisi} | {c.start:%d.%m.%Y %H:%M} -> {c.end:%H:%M}")
    else:
        print(f"  EKSİK  {sonuc.question}")
    for not_ in sonuc.notes:
        print(f"  not: {not_}")
    print()
