"""Cliente HTTP mínimo (somente biblioteca padrão) com retentativas."""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any


class ErroHTTP(Exception):
    def __init__(self, status: int, url: str, corpo: str):
        super().__init__(f"HTTP {status} em {url}: {corpo[:300]}")
        self.status = status
        self.url = url
        self.corpo = corpo


@dataclass
class Resposta:
    status: int
    cabecalhos: dict[str, str]
    corpo: Any


def requisitar(
    metodo: str,
    url: str,
    cabecalhos: dict[str, str] | None = None,
    corpo: Any = None,
    tentativas: int = 4,
    timeout: int = 30,
) -> Resposta:
    dados = None
    cab = {"Accept": "application/json", **(cabecalhos or {})}
    if corpo is not None:
        dados = json.dumps(corpo).encode("utf-8")
        cab["Content-Type"] = "application/json"

    espera = 2.0
    for tentativa in range(1, tentativas + 1):
        req = urllib.request.Request(url, data=dados, headers=cab, method=metodo)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                texto = r.read().decode("utf-8") or "null"
                try:
                    conteudo = json.loads(texto)
                except json.JSONDecodeError:
                    conteudo = texto
                return Resposta(r.status, {k.lower(): v for k, v in r.headers.items()}, conteudo)
        except urllib.error.HTTPError as e:
            texto = e.read().decode("utf-8", "replace")
            if e.code == 429 or e.code >= 500:
                if tentativa < tentativas:
                    reset = e.headers.get("x-rate-limit-reset") if e.headers else None
                    pausa = espera
                    if reset and reset.isdigit():
                        pausa = max(pausa, int(reset) / 1000)
                    time.sleep(min(pausa, 60))
                    espera *= 2
                    continue
            raise ErroHTTP(e.code, url, texto) from None
        except (urllib.error.URLError, TimeoutError) as e:
            if tentativa < tentativas:
                time.sleep(espera)
                espera *= 2
                continue
            raise ErroHTTP(0, url, str(e)) from None
    raise RuntimeError("inalcançável")
