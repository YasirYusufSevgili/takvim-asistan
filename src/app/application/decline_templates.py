"""Şablonlu ret mesajları: model, internet ve API gerektirmez, anında üretilir.

Gizlilik kuralı: Mesaj karşı tarafa gideceği için çakışan işin adı (ör. "Dişçi") ASLA
yazılmaz; sadece "başka bir işim var" gibi genel bir mazeret kullanılır.
"""

from datetime import datetime

from app.application.services import DAY_NAMES
from app.domain.entities import Commitment

TONES = ("samimi", "resmi", "kısa")
DEFAULT_TONE = "samimi"
MAX_SUGGESTIONS = 2

# Her üslup için birkaç varyant. {hitap}, {zaman}, {oneri} yer tutucularıdır.
_BODIES = {
    "samimi": [
        "{hitap}Çok isterdim ama {zaman} benim için olmuyor, o saatte başka bir işim var. {oneri}",
        "{hitap}Düşündüm ama {zaman} başka bir işim çıkıyor. {oneri}",
        "{hitap}Maalesef {zaman} müsait değilim, o saat dolu. {oneri}",
    ],
    "resmi": [
        "{hitap}teklifiniz için teşekkür ederim. Ne yazık ki {zaman} için başka bir programım bulunuyor. {oneri}",
        "{hitap}{zaman} için daha önceden planladığım bir işim olduğundan uygun değilim. {oneri}",
    ],
    "kısa": [
        "{hitap}{zaman} dolu, başka bir işim var. {oneri}",
        "{hitap}o saat olmuyor. {oneri}",
    ],
}

_GREETING_NAMED = {"samimi": "Selam {kisi}! ", "resmi": "Merhaba {kisi}, ", "kısa": "{kisi}, "}
_GREETING_ANON = {"samimi": "Selam! ", "resmi": "Merhaba, ", "kısa": ""}

_JOIN_WORD = {"samimi": "ya da", "resmi": "veya", "kısa": "veya"}
_WITH_SUGGESTIONS = {
    "samimi": "{liste} olur mu?",
    "resmi": "{liste} benim için uygun, size de uygunsa görüşebiliriz.",
    "kısa": "Uygun: {liste}.",
}
_NO_SUGGESTIONS = {
    "samimi": "Başka bir zaman bakalım mı?",
    "resmi": "Uygun bir zaman planlayabilirsek memnun olurum.",
    "kısa": "Başka zaman?",
}


def format_when(dt: datetime) -> str:
    return f"{DAY_NAMES[dt.weekday()]} {dt:%H:%M}"


class TemplateDeclineWriter:
    """Çakışma bulunduğunda karşı tarafa gönderilecek kibar bir ret mesajı yazar."""

    def write(
        self,
        new: Commitment,
        conflicts: tuple[Commitment, ...] = (),
        suggestions: tuple[tuple[datetime, datetime], ...] = (),
        tone: str = DEFAULT_TONE,
        variant: int = 0,
    ) -> str:
        """`variant` artırılarak aynı üslupta farklı bir cümle seçilebilir ("başka versiyon")."""
        if tone not in _BODIES:
            tone = DEFAULT_TONE
        bodies = _BODIES[tone]
        body = bodies[variant % len(bodies)]

        if new.person:
            hitap = _GREETING_NAMED[tone].format(kisi=new.person)
        else:
            hitap = _GREETING_ANON[tone]

        message = body.format(
            hitap=hitap,
            zaman=format_when(new.start),
            oneri=self._suggestion_text(tone, new, suggestions),
        )
        message = " ".join(message.split())
        first = {"i": "İ", "ı": "I"}.get(message[0], message[0].upper())
        return first + message[1:]

    @staticmethod
    def _suggestion_text(tone: str, new: Commitment, suggestions: tuple[tuple[datetime, datetime], ...]) -> str:
        # İstenen saate en yakın iki boş zamanı seç, sonra zaman sırasına diz.
        nearest = sorted(suggestions, key=lambda s: abs(s[0] - new.start))[:MAX_SUGGESTIONS]
        starts = sorted(start for start, _ in nearest)
        if not starts:
            return _NO_SUGGESTIONS[tone]
        options = []
        for i, start in enumerate(starts):
            same_day = i > 0 and start.date() == starts[i - 1].date()
            options.append(f"{start:%H:%M}" if same_day else format_when(start))
        liste = f" {_JOIN_WORD[tone]} ".join(options)
        return _WITH_SUGGESTIONS[tone].format(liste=liste)
