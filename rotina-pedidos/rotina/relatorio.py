"""Monta o relatório diário (HTML do Telegram) para o gestor."""
from __future__ import annotations

from html import escape

from . import classificacao as C
from .analise import ALTA, Analise
from .datas import fmt, parse

MAX_RESPOSTA = 280
MAX_PENDENTES_LISTADOS = 40


def _resumir(texto: str, limite: int = MAX_RESPOSTA) -> str:
    texto = " ".join((texto or "").split())
    return texto if len(texto) <= limite else texto[: limite - 1].rstrip() + "…"


def montar(a: Analise, simulado: bool = False) -> str:
    e = escape
    pedidos = a.pedidos
    pagos = [p for p in pedidos if p.pago]
    nao_pagos = [p for p in pedidos if not p.pago]
    atualizados = [p for p in pedidos if p.marcar_enviado and p.resultado_atualizacao in ("ok", "simulado")]
    falhas = [p for p in pedidos if p.resultado_atualizacao.startswith("erro")]
    ids_atualizados = {p.numero for p in atualizados}
    restantes = [p for p in pagos if p.numero not in ids_atualizados]
    problemas = a.problemas
    abertas = [o for o in a.ocorrencias if o.aberta]
    encerradas_novas = [o for o in a.ocorrencias if not o.aberta and o.encerrada_agora]

    L: list[str] = []
    titulo = "📦 <b>Relatório diário de pedidos</b>"
    if simulado:
        titulo += " <i>(SIMULAÇÃO: nada foi alterado na Nuvemshop)</i>"
    L.append(f"{titulo}\n{e(a.gerado_em.strftime('%d/%m/%Y %H:%M'))}")

    # ---------------- Resumo
    altas = sum(1 for p in problemas if p.gravidade == ALTA)
    r = ["<b>Resumo</b>"]
    r.append(f"• Pedidos pagos sem envio na Nuvemshop: <b>{len(pagos)}</b>"
             f" (não embalados: {sum(1 for p in pagos if p.status_envio == 'unpacked')}"
             f" · embalados: {sum(1 for p in pagos if p.status_envio == 'unfulfilled')})")
    verbo = "seriam marcados" if simulado else "marcados"
    r.append(f"• {verbo.capitalize()} como enviados na Nuvemshop: <b>{len(atualizados)}</b>")
    r.append(f"• Seguem pendentes de envio: <b>{len(restantes)}</b>")
    if nao_pagos:
        r.append(f"• Aguardando pagamento: {len(nao_pagos)}")
    r.append(f"• Problemas: <b>{len(problemas)}</b> ({altas} urgentes)")
    r.append(f"• Ocorrências: {len(abertas)} abertas · {len(encerradas_novas)} encerradas desde o último relatório")
    L.append("\n".join(r))

    # ---------------- Problemas
    if problemas or falhas:
        s = ["🚨 <b>Precisa de atenção</b>"]
        for p in falhas:
            s.append(f"🔴 #{e(p.numero)}: falha ao atualizar na Nuvemshop: {e(p.resultado_atualizacao[5:])}")
        for pr in problemas:
            s.append(f"{'🔴' if pr.gravidade == ALTA else '🟡'} {e(pr.texto)}")
        L.append("\n".join(s))
    else:
        L.append("✅ <b>Nenhum problema encontrado.</b>")

    # ---------------- Atualizados
    if atualizados:
        s = [f"✅ <b>{'Seriam atualizados' if simulado else 'Atualizados'} na Nuvemshop como enviados</b>"]
        for p in atualizados:
            s.append(f"• #{e(p.numero)} {e(p.cliente)}: {e(p.rastreio)} ({e(C.ROTULOS[p.categoria])})")
        L.append("\n".join(s))

    # ---------------- Ocorrências abertas
    if abertas:
        s = ["🎫 <b>Ocorrências em aberto</b>"]
        for o in abertas:
            s.append(_linha_ocorrencia(o))
        L.append("\n".join(s))

    # ---------------- Ocorrências encerradas
    if encerradas_novas:
        s = ["☑️ <b>Ocorrências encerradas desde o último relatório</b>"]
        for o in encerradas_novas:
            s.append(_linha_ocorrencia(o))
        L.append("\n".join(s))

    # ---------------- Pendentes dentro do prazo
    com_problema = {pr.pedido for pr in problemas}
    no_prazo = [p for p in restantes if p.numero not in com_problema]
    if no_prazo:
        s = ["⏳ <b>Pendentes dentro do prazo</b>"]
        for p in no_prazo[:MAX_PENDENTES_LISTADOS]:
            s.append(f"• #{e(p.numero)} {e(p.cliente)}: {e(p.situacao_loja)}, "
                     f"{p.dias_uteis}d úteis · {e(p.situacao_mandae)}")
        if len(no_prazo) > MAX_PENDENTES_LISTADOS:
            s.append(f"… e mais {len(no_prazo) - MAX_PENDENTES_LISTADOS}")
        L.append("\n".join(s))

    # ---------------- Conferência
    notas = []
    if not a.painel_ok:
        notas.append("⚠️ O painel da Mandaê não pôde ser conferido nesta execução.")
    if a.observacoes_painel:
        notas.append(f"Obs. da conferência: {e(_resumir(a.observacoes_painel, 400))}")
    if a.sem_conferencia:
        lista = ", ".join(f"#{n}" for n in a.sem_conferencia[:30])
        notas.append(f"⚠️ Pedidos pagos não conferidos no painel Mandaê: {e(lista)}")
    for erro in a.erros_tecnicos:
        notas.append(f"⚠️ {e(erro)}")
    if notas:
        L.append("ℹ️ <b>Conferência</b>\n" + "\n".join(notas))

    return "\n\n".join(L)


def _linha_ocorrencia(o) -> str:
    e = escape
    d = o.dados
    marcas = ""
    if o.nova:
        marcas += "🆕 "
    elif o.nova_resposta:
        marcas += "💬 "
    if o.alertas:
        marcas += "⚠️ "
    cab = f"{marcas}<b>{e(d['id'])}</b>"
    if d.get("pedido"):
        cab += f" · #{e(d['pedido'])}"
    if d.get("assunto"):
        cab += f" · {e(d['assunto'])}"
    aberta = parse(d.get("aberta_em"))
    if aberta:
        cab += f" · aberta {fmt(aberta)}"
    if d["situacao"] == "encerrada":
        enc = parse(d.get("encerrada_em"))
        cab += f" · encerrada {fmt(enc)}" if enc else " · encerrada"
    linhas = [cab]
    if d.get("ultima_resposta"):
        quem = d.get("ultima_resposta_autor") or "?"
        quando = parse(d.get("ultima_resposta_em"))
        quando_txt = f", {fmt(quando, True)}" if quando else ""
        linhas.append(f"   ↳ <i>{e(quem)}{quando_txt}:</i> “{e(_resumir(d['ultima_resposta']))}”")
    else:
        linhas.append("   ↳ <i>sem resposta ainda</i>")
    if d.get("observacao"):
        linhas.append(f"   ↳ obs.: {e(_resumir(d['observacao'], 200))}")
    return "\n".join(linhas)
