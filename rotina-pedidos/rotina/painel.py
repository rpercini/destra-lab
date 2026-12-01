"""Arquivo preenchido pelo Claude a partir do painel da Mandaê (via Claude in Chrome).

dados/AAAA-MM-DD/mandae_painel.json
{
  "coletado_em": "2026-12-01T08:10:00-03:00",
  "painel_acessivel": true,
  "observacoes": "texto livre (ex.: painel pediu login, filtro X não carregou)",
  "pedidos": [
    {
      "pedido": "1234",                 # número do pedido na Nuvemshop
      "encontrado": true,               # o pedido existe no painel da Mandaê?
      "rastreio": "ABC123456BR",        # código de rastreio mostrado no painel ("" se não houver)
      "link_rastreio": "",              # link de rastreio, se o painel mostrar
      "transportadora": "",
      "status_painel": "Em trânsito",   # situação exatamente como aparece no painel
      "ultimo_evento": "Objeto em trânsito para ...",
      "ultimo_evento_em": "30/11/2026 14:20",
      "ja_enviado": true,               # o pacote já saiu da loja (coletado/postado)? true/false/null
      "observacao": ""
    }
  ],
  "ocorrencias": [
    {
      "id": "5567",
      "pedido": "1201",                 # número do pedido na Nuvemshop, se identificável
      "rastreio": "",
      "situacao": "aberta",             # "aberta" ou "encerrada" (conforme a aba do painel)
      "assunto": "Extravio",
      "aberta_em": "28/11/2026",
      "encerrada_em": "",
      "ultima_resposta": "texto integral da última resposta",
      "ultima_resposta_em": "30/11/2026 10:02",
      "ultima_resposta_autor": "Mandaê",  # "Mandaê" ou "Loja"
      "pedido_no_painel": true,         # o pedido/envio aparece de fato na lista de pedidos da Mandaê?
      "observacao": ""
    }
  ]
}
"""
from __future__ import annotations

import json
from pathlib import Path

from .classificacao import JA_ENVIADO, classificar, normalizar

# Qualquer situação fora desta lista é tratada como ABERTA (mais seguro: pede atenção).
SITUACOES_ENCERRADAS = {
    "encerrada", "encerrado", "fechada", "fechado", "resolvida", "resolvido",
    "finalizada", "finalizado", "concluida", "concluido", "closed",
}


def normalizar_numero(valor) -> str:
    return str(valor or "").strip().lstrip("#").strip()


def carregar(caminho: Path) -> dict:
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    erros = validar(dados)
    if erros:
        raise ValueError("mandae_painel.json inválido:\n- " + "\n- ".join(erros))
    for p in dados.get("pedidos", []):
        p["pedido"] = normalizar_numero(p.get("pedido"))
        p.setdefault("fonte", "painel")
        p["categoria"] = categoria_pedido(p)
    for o in dados.get("ocorrencias", []):
        o["id"] = str(o.get("id", "")).strip()
        o["pedido"] = normalizar_numero(o.get("pedido"))
        situacao = normalizar(str(o.get("situacao", "")))
        o["situacao"] = "encerrada" if situacao in SITUACOES_ENCERRADAS else "aberta"
    return dados


def validar(dados) -> list[str]:
    erros: list[str] = []
    if not isinstance(dados, dict):
        return ["o arquivo deve conter um objeto JSON"]
    for chave in ("pedidos", "ocorrencias"):
        if not isinstance(dados.get(chave, []), list):
            erros.append(f"'{chave}' deve ser uma lista")
    for i, p in enumerate(dados.get("pedidos", []) or []):
        if not isinstance(p, dict) or not normalizar_numero(p.get("pedido")):
            erros.append(f"pedidos[{i}] sem o campo 'pedido'")
    for i, o in enumerate(dados.get("ocorrencias", []) or []):
        if not isinstance(o, dict) or not str(o.get("id", "")).strip():
            erros.append(f"ocorrencias[{i}] sem o campo 'id'")
        elif str(o.get("situacao", "")).strip() == "":
            erros.append(f"ocorrencias[{i}] (id {o.get('id')}) sem 'situacao'")
    return erros


def categoria_pedido(p: dict) -> str:
    """Categoria do pedido no painel. `ja_enviado` explícito tem prioridade sobre o texto."""
    from .classificacao import AGUARDANDO, DESCONHECIDO, EM_TRANSITO
    if p.get("encontrado") is False:
        return DESCONHECIDO
    cat = classificar(p.get("status_painel"), p.get("ultimo_evento"))
    ja = p.get("ja_enviado")
    if ja is True and cat not in JA_ENVIADO:
        return EM_TRANSITO
    if ja is False and cat in JA_ENVIADO:
        return AGUARDANDO
    return cat
