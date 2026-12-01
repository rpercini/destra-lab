"""Consulta OPCIONAL de rastreio pela API da Mandaê.

A fonte principal da rotina é o painel da Mandaê, lido pelo Claude in Chrome. Esta API só é
usada se MANDAE_API_TOKEN estiver configurado (o token é solicitado à própria Mandaê).

Formato esperado (a confirmar na primeira execução, documentação pública não disponível):
  GET {MANDAE_API_BASE}/trackings/{codigo}   cabeçalho  Authorization: <token>
  -> {"trackingCode": "...", "carrierName": "...", "events": [{"date": "...", "name": "...",
      "description": "..."}]}
"""
from __future__ import annotations

from datetime import datetime
from urllib.parse import quote

from .classificacao import classificar
from .config import Config
from .datas import BRT, parse
from .http import ErroHTTP, requisitar


def consultar(cfg: Config, codigo: str) -> dict | None:
    """Retorna um registro no mesmo formato de `pedidos` do mandae_painel.json, ou None."""
    try:
        r = requisitar(
            "GET",
            f"{cfg.mandae_api_base}/trackings/{quote(codigo, safe='')}",
            {"Authorization": cfg.mandae_token},
            tentativas=2,
        )
    except ErroHTTP as e:
        if e.status == 404:
            return None
        raise
    dados = r.corpo if isinstance(r.corpo, dict) else {}
    eventos = dados.get("events") or []
    minimo = datetime.min.replace(tzinfo=BRT)
    eventos = sorted(eventos, key=lambda ev: parse(ev.get("date")) or minimo)
    ultimo = eventos[-1] if eventos else {}
    texto = " - ".join(x for x in (ultimo.get("name"), ultimo.get("description")) if x)
    return {
        "encontrado": True,
        "rastreio": dados.get("trackingCode") or codigo,
        "transportadora": dados.get("carrierName") or "",
        "status_painel": texto,
        "ultimo_evento": texto,
        "ultimo_evento_em": ultimo.get("date") or "",
        "categoria": classificar(texto),
        "fonte": "api",
    }
