"""Envio de mensagens pelo Bot API do Telegram (HTML, com divisão em partes de até 4096 caracteres)."""
from __future__ import annotations

from .http import requisitar

LIMITE = 4000  # margem abaixo do limite de 4096 do Telegram


def dividir(texto: str, limite: int = LIMITE) -> list[str]:
    """Divide em blocos sem quebrar linhas (e preferindo quebrar entre seções)."""
    partes: list[str] = []
    atual = ""
    for bloco in texto.split("\n\n"):
        candidato = f"{atual}\n\n{bloco}" if atual else bloco
        if len(candidato) <= limite:
            atual = candidato
            continue
        if atual:
            partes.append(atual)
            atual = ""
        if len(bloco) <= limite:
            atual = bloco
            continue
        for linha in bloco.split("\n"):
            candidato = f"{atual}\n{linha}" if atual else linha
            if len(candidato) <= limite:
                atual = candidato
            else:
                if atual:
                    partes.append(atual)
                atual = linha[:limite]
    if atual:
        partes.append(atual)
    return partes


def enviar(token: str, chat_id: str, texto: str, base: str = "https://api.telegram.org") -> int:
    partes = dividir(texto)
    total = len(partes)
    for i, parte in enumerate(partes, 1):
        if total > 1:
            parte = f"{parte}\n\n<i>({i}/{total})</i>"
        requisitar(
            "POST",
            f"{base}/bot{token}/sendMessage",
            corpo={
                "chat_id": chat_id,
                "text": parte,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            },
        )
    return total
