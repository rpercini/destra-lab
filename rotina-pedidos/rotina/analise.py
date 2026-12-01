"""Cruza pedidos da Nuvemshop, situação na Mandaê e ocorrências, e decide ações e alertas."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime

from . import classificacao as C
from .config import Config
from .datas import dias_corridos, dias_uteis_entre, fmt, parse
from .nuvemshop import forma_envio, nome_cliente, retirada_na_loja
from .painel import normalizar_numero

ALTA, MEDIA = "alta", "media"


@dataclass
class Problema:
    gravidade: str
    texto: str
    pedido: str = ""


@dataclass
class PedidoAnalisado:
    id: int
    numero: str
    cliente: str
    pago: bool
    status_pagamento: str
    status_envio: str          # unpacked | unfulfilled
    pago_em: datetime | None
    criado_em: datetime | None
    dias_uteis: int            # dias úteis desde o pagamento (ou criação)
    forma_envio: str
    retirada: bool
    mandae: dict | None
    categoria: str
    rastreio: str
    link_rastreio: str
    marcar_enviado: bool = False
    resultado_atualizacao: str = ""   # "", "ok", "simulado", "erro: ..."
    problemas: list[Problema] = field(default_factory=list)

    @property
    def situacao_loja(self) -> str:
        return "não embalado" if self.status_envio == "unpacked" else "embalado, não enviado"

    @property
    def situacao_mandae(self) -> str:
        if self.retirada:
            return "retirada na loja"
        if not self.mandae:
            return "não conferido na Mandaê"
        if self.mandae.get("encontrado") is False:
            return "não consta na Mandaê"
        texto = self.mandae.get("status_painel") or self.mandae.get("ultimo_evento")
        return texto or C.ROTULOS[self.categoria]


@dataclass
class OcorrenciaAnalisada:
    dados: dict
    nova: bool = False
    nova_resposta: bool = False
    encerrada_agora: bool = False
    alertas: list[Problema] = field(default_factory=list)

    @property
    def aberta(self) -> bool:
        return self.dados["situacao"] == "aberta"


@dataclass
class Analise:
    gerado_em: datetime
    pedidos: list[PedidoAnalisado]
    ocorrencias: list[OcorrenciaAnalisada]
    painel_ok: bool
    observacoes_painel: str
    sem_conferencia: list[str]
    erros_tecnicos: list[str] = field(default_factory=list)

    @property
    def problemas(self) -> list[Problema]:
        todos = [pr for p in self.pedidos for pr in p.problemas]
        todos += [a for o in self.ocorrencias for a in o.alertas]
        return sorted(todos, key=lambda pr: 0 if pr.gravidade == ALTA else 1)


def hash_resposta(o: dict) -> str:
    base = f"{o.get('ultima_resposta', '')}|{o.get('ultima_resposta_em', '')}"
    return hashlib.sha1(base.encode("utf-8")).hexdigest()[:12]


def _indexar_mandae(painel: dict, api: dict[str, dict]) -> tuple[dict[str, dict], dict[str, dict]]:
    por_numero: dict[str, dict] = {}
    por_rastreio: dict[str, dict] = {}
    for numero, reg in api.items():
        por_numero[numero] = reg
    # O painel tem prioridade sobre a API (é o que foi conferido visualmente)
    for reg in painel.get("pedidos", []):
        por_numero[reg["pedido"]] = reg
    for reg in por_numero.values():
        if reg.get("rastreio"):
            por_rastreio[reg["rastreio"].strip().upper()] = reg
    return por_numero, por_rastreio


def analisar(
    cfg: Config,
    pedidos_ns: list[dict],
    painel: dict,
    api_mandae: dict[str, dict],
    estado_anterior: dict,
    agora: datetime,
) -> Analise:
    por_numero, por_rastreio = _indexar_mandae(painel, api_mandae)
    analisados: list[PedidoAnalisado] = []
    sem_conferencia: list[str] = []

    for p in sorted(pedidos_ns, key=lambda x: x.get("number") or 0):
        numero = normalizar_numero(p.get("number"))
        pago = p.get("payment_status") == "paid"
        pago_em = parse(p.get("paid_at"))
        criado_em = parse(p.get("created_at"))
        referencia = pago_em or criado_em or agora
        retirada = retirada_na_loja(p)

        rastreio_ns = (p.get("shipping_tracking_number") or "").strip()
        mandae = por_numero.get(numero) or (por_rastreio.get(rastreio_ns.upper()) if rastreio_ns else None)
        categoria = mandae.get("categoria", C.DESCONHECIDO) if mandae else C.DESCONHECIDO
        rastreio = ((mandae or {}).get("rastreio") or rastreio_ns).strip()
        link = (mandae or {}).get("link_rastreio") or ""
        if rastreio and not link:
            link = cfg.mandae_modelo_url_rastreio.format(codigo=rastreio)

        a = PedidoAnalisado(
            id=p["id"], numero=numero, cliente=nome_cliente(p), pago=pago,
            status_pagamento=p.get("payment_status") or "?", status_envio=p.get("shipping_status"),
            pago_em=pago_em, criado_em=criado_em,
            dias_uteis=dias_uteis_entre(referencia, agora, cfg.feriados),
            forma_envio=forma_envio(p), retirada=retirada, mandae=mandae,
            categoria=categoria, rastreio=rastreio, link_rastreio=link,
        )
        if pago and not retirada and mandae is None:
            sem_conferencia.append(numero)
        _avaliar_pedido(cfg, a, agora)
        analisados.append(a)

    ocorrencias = _avaliar_ocorrencias(painel, estado_anterior, analisados, por_numero, agora)
    return Analise(
        gerado_em=agora,
        pedidos=analisados,
        ocorrencias=ocorrencias,
        painel_ok=bool(painel.get("painel_acessivel", bool(painel))),
        observacoes_painel=str(painel.get("observacoes") or ""),
        sem_conferencia=sem_conferencia,
    )


def _avaliar_pedido(cfg: Config, a: PedidoAnalisado, agora: datetime) -> None:
    num = a.numero
    limite = cfg.dias_uteis_alerta_sem_envio
    ja_saiu = a.categoria in C.JA_ENVIADO

    if ja_saiu:
        if not a.rastreio:
            a.problemas.append(Problema(ALTA, f"#{num} saiu pela Mandaê ({a.situacao_mandae}), mas não há código de rastreio para atualizar a Nuvemshop", num))
        elif not a.pago:
            a.problemas.append(Problema(ALTA, f"#{num} já foi enviado pela Mandaê, mas o pagamento na Nuvemshop está '{a.status_pagamento}'. Não atualizei; conferir", num))
        else:
            a.marcar_enviado = True

    if a.categoria == C.PROBLEMA:
        bruto = (a.mandae or {}).get("ultimo_evento_em") or ""
        dt = parse(bruto)
        quando = f" ({fmt(dt, True) if dt else bruto})" if bruto else ""
        a.problemas.append(Problema(ALTA, f"#{num} {a.cliente}: ocorrência na entrega: \"{a.situacao_mandae}\"{quando}", num))
    elif a.categoria == C.CANCELADO:
        a.problemas.append(Problema(ALTA, f"#{num} está cancelado na Mandaê, mas segue aberto na Nuvemshop", num))
    elif a.categoria == C.EM_TRANSITO and a.mandae:
        ultimo = parse(a.mandae.get("ultimo_evento_em"))
        if ultimo and dias_corridos(ultimo, agora) >= cfg.dias_alerta_sem_movimento:
            a.problemas.append(Problema(MEDIA, f"#{num} sem movimentação na Mandaê há {dias_corridos(ultimo, agora)} dias (\"{a.situacao_mandae}\")", num))

    if a.pago and not ja_saiu and a.dias_uteis >= limite:
        grav = ALTA if a.dias_uteis >= 2 * limite else MEDIA
        local = "retirada na loja" if a.retirada else f"Mandaê: {a.situacao_mandae}"
        a.problemas.append(Problema(grav, f"#{num} {a.cliente}: pago há {a.dias_uteis} dias úteis e {a.situacao_loja} ({local})", num))


def _avaliar_ocorrencias(
    painel: dict,
    estado_anterior: dict,
    pedidos: list[PedidoAnalisado],
    mandae_por_numero: dict[str, dict],
    agora: datetime,
) -> list[OcorrenciaAnalisada]:
    anteriores: dict[str, dict] = (estado_anterior or {}).get("ocorrencias", {})
    primeira_execucao = not estado_anterior
    pendentes = {p.numero: p for p in pedidos}
    resultado: list[OcorrenciaAnalisada] = []

    for o in painel.get("ocorrencias", []):
        oa = OcorrenciaAnalisada(dados=o)
        ant = anteriores.get(o["id"])
        h = hash_resposta(o)
        if ant is None:
            oa.nova = not primeira_execucao
            if o["situacao"] == "encerrada":
                fechada = parse(o.get("encerrada_em")) or parse(o.get("ultima_resposta_em"))
                # Sem histórico: considera "encerrada agora" se fechou nos últimos 7 dias
                oa.encerrada_agora = (not primeira_execucao) or (
                    fechada is not None and dias_corridos(fechada, agora) <= 7
                )
        else:
            oa.nova_resposta = ant.get("hash") != h and bool(o.get("ultima_resposta"))
            oa.encerrada_agora = ant.get("situacao") == "aberta" and o["situacao"] == "encerrada"

        ref = f"Ocorrência {o['id']}" + (f" (#{o['pedido']})" if o.get("pedido") else "")
        num = o.get("pedido") or ""
        pedido_pendente = pendentes.get(num)
        mandae = mandae_por_numero.get(num) if num else None

        if o["situacao"] == "encerrada" and (oa.encerrada_agora or pedido_pendente):
            motivo = None
            if o.get("pedido_no_painel") is False:
                motivo = "o pedido ainda não aparece na Mandaê"
            elif mandae is not None and mandae.get("encontrado") is False:
                motivo = "o pedido ainda não aparece na Mandaê"
            elif pedido_pendente and pedido_pendente.categoria not in C.JA_ENVIADO:
                motivo = f"o pedido segue {pedido_pendente.situacao_loja} ({pedido_pendente.situacao_mandae})"
            if motivo:
                oa.alertas.append(Problema(ALTA, f"{ref} foi encerrada, mas {motivo}. Reabrir/cobrar a Mandaê", num))

        if oa.aberta:
            autor = C.normalizar(o.get("ultima_resposta_autor"))
            resp_em = parse(o.get("ultima_resposta_em")) or parse(o.get("aberta_em"))
            if autor.startswith("mandae") and o.get("ultima_resposta"):
                oa.alertas.append(Problema(MEDIA, f"{ref}: a Mandaê respondeu e aguarda retorno da loja", num))
            elif resp_em and dias_corridos(resp_em, agora) >= 2:
                oa.alertas.append(Problema(MEDIA, f"{ref}: sem resposta da Mandaê há {dias_corridos(resp_em, agora)} dias", num))

        resultado.append(oa)

    resultado.sort(key=lambda x: (not x.aberta, x.dados.get("id")))
    return resultado


def novo_estado(analise: Analise) -> dict:
    return {
        "atualizado_em": analise.gerado_em.isoformat(),
        "ocorrencias": {
            o.dados["id"]: {"situacao": o.dados["situacao"], "hash": hash_resposta(o.dados)}
            for o in analise.ocorrencias
        },
    }
