"""Classificação de situações/eventos de rastreio (Mandaê, transportadoras) por palavras-chave."""
from __future__ import annotations

import unicodedata

AGUARDANDO = "aguardando"   # pedido existe na Mandaê, mas ainda não foi coletado/postado
EM_TRANSITO = "em_transito"  # já saiu fisicamente da loja
ENTREGUE = "entregue"
PROBLEMA = "problema"        # ocorrência na entrega (ainda assim já foi enviado)
CANCELADO = "cancelado"
DESCONHECIDO = "desconhecido"

# Situações em que o pacote já saiu da loja -> pode marcar "enviado" na Nuvemshop
JA_ENVIADO = {EM_TRANSITO, ENTREGUE, PROBLEMA}

ROTULOS = {
    AGUARDANDO: "aguardando coleta",
    EM_TRANSITO: "em trânsito",
    ENTREGUE: "entregue",
    PROBLEMA: "ocorrência na entrega",
    CANCELADO: "cancelado",
    DESCONHECIDO: "situação não identificada",
}

# A ordem importa: a primeira regra que casar vence.
_REGRAS: list[tuple[str, tuple[str, ...]]] = [
    (CANCELADO, ("cancelad",)),
    (PROBLEMA, (
        "ausente", "nao localizado", "endereco incorreto", "endereco insuficiente",
        "endereco nao", "recusad", "devolu", "devolvid", "extravi", "avaria", "avariad",
        "roubo", "roubad", "sinistro", "tentativa", "nao entregue", "falha", "retido",
        "fiscaliza", "aguardando retirada", "disponivel para retirada", "ocorrencia",
        "atraso", "bloquead", "mudou-se", "destinatario desconhecido",
    )),
    (ENTREGUE, ("entregue", "entrega realizada", "entrega efetuada")),
    # Frases que indicam que o pacote AINDA NÃO saiu, avaliadas antes de "em trânsito"
    # para que "aguardando envio"/"pedido recebido" não sejam lidos como enviados.
    (AGUARDANDO, (
        "aguardando coleta", "aguardando postagem", "aguardando envio", "aguardando despacho",
        "pedido recebido", "pedido criado", "etiqueta gerada", "pronto para coleta",
        "pronto para envio", "pre-postagem", "pre postagem", "a coletar",
        "coleta agendada", "coleta solicitada",
    )),
    (EM_TRANSITO, (
        "transito", "coletad", "coleta realizada", "postad", "recebido", "recebida",
        "encaminhad", "transferencia", "saiu para entrega", "em rota", "despachad",
        "em processamento no centro", "unidade de tratamento", "chegou", "expedid",
        "enviad", "triagem", "em distribuicao",
    )),
    (AGUARDANDO, (
        "aguardando", "pendente", "criado", "etiqueta", "pronto para", "agendad",
        "solicitad", "pre-postagem", "pre postagem", "a coletar",
    )),
]


def normalizar(texto: str | None) -> str:
    if not texto:
        return ""
    sem_acento = unicodedata.normalize("NFKD", texto)
    sem_acento = "".join(c for c in sem_acento if not unicodedata.combining(c))
    return " ".join(sem_acento.lower().split())


def classificar(*textos: str | None) -> str:
    """Classifica a partir de um ou mais textos (situação, nome do evento, descrição)."""
    alvo = " | ".join(normalizar(t) for t in textos if t)
    if not alvo:
        return DESCONHECIDO
    for categoria, chaves in _REGRAS:
        if any(c in alvo for c in chaves):
            return categoria
    return DESCONHECIDO
