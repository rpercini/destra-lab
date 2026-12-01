"""Datas no fuso de Brasília (UTC-3 fixo; o Brasil não tem horário de verão desde 2019)."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone

BRT = timezone(timedelta(hours=-3), "BRT")


def agora() -> datetime:
    return datetime.now(BRT)


def parse(valor: str | None) -> datetime | None:
    """Aceita ISO 8601 (com +0000, +00:00, Z), 'AAAA-MM-DD', 'DD/MM/AAAA' e 'DD/MM/AAAA HH:MM'."""
    if not valor:
        return None
    v = str(valor).strip()
    m = re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})(?:[ T,]+(\d{1,2}):(\d{2})(?::(\d{2}))?)?", v)
    if m:
        d, mth, a, h, mi, s = m.groups()
        return datetime(int(a), int(mth), int(d), int(h or 0), int(mi or 0), int(s or 0), tzinfo=BRT)
    v = v.replace("Z", "+00:00")
    v = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", v)
    try:
        dt = datetime.fromisoformat(v)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=BRT)
    return dt.astimezone(BRT)


def dias_uteis_entre(inicio: datetime, fim: datetime, feriados: set[str] | None = None) -> int:
    """Dias úteis completos decorridos entre as duas datas (não conta o dia inicial)."""
    feriados = feriados or set()
    d: date = inicio.astimezone(BRT).date()
    fim_d = fim.astimezone(BRT).date()
    n = 0
    while d < fim_d:
        d += timedelta(days=1)
        if d.weekday() < 5 and d.isoformat() not in feriados:
            n += 1
    return n


def dias_corridos(inicio: datetime, fim: datetime) -> int:
    return (fim.astimezone(BRT).date() - inicio.astimezone(BRT).date()).days


def fmt(dt: datetime | None, com_hora: bool = False) -> str:
    if not dt:
        return "?"
    dt = dt.astimezone(BRT)
    return dt.strftime("%d/%m %H:%M" if com_hora else "%d/%m")
