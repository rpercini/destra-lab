"""Rotina diária de pedidos: Nuvemshop + Mandaê + Telegram.

Uso (a partir da pasta rotina-pedidos):
  python -m rotina testar                      # confere tokens e conexões
  python -m rotina coletar                     # 1) busca pedidos pendentes na Nuvemshop
  (Claude preenche dados/AAAA-MM-DD/mandae_painel.json pelo painel da Mandaê)
  python -m rotina finalizar                   # 3) simulação: mostra o relatório, não altera nada
  python -m rotina finalizar --aplicar --enviar  # 3) atualiza a Nuvemshop e envia ao Telegram
  python -m rotina alerta "texto"              # aviso avulso ao Telegram (falhas)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import config as cfgmod
from . import mandae_api, painel, relatorio, telegram
from .analise import analisar, novo_estado
from .datas import agora
from .http import ErroHTTP, requisitar
from .nuvemshop import Nuvemshop, nome_cliente, retirada_na_loja


def _pasta_do_dia(data: str | None) -> Path:
    pasta = cfgmod.PASTA_DADOS / (data or agora().date().isoformat())
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta


def _salvar(caminho: Path, dados) -> None:
    caminho.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")


def _ler(caminho: Path, padrao):
    if caminho.exists():
        return json.loads(caminho.read_text(encoding="utf-8"))
    return padrao


def _exigir(cfg, *grupos) -> None:
    faltando = cfg.faltando(*grupos)
    if faltando:
        sys.exit(f"Configuração incompleta: preencha {', '.join(faltando)} no arquivo rotina-pedidos/.env")


# --------------------------------------------------------------------------- testar
def cmd_testar(cfg, args) -> int:
    ok = True
    if cfg.faltando("nuvemshop"):
        print(f"✗ Nuvemshop: faltam {', '.join(cfg.faltando('nuvemshop'))}")
        ok = False
    else:
        try:
            loja = Nuvemshop(cfg).loja()
            nome = loja.get("name")
            nome = nome.get("pt") if isinstance(nome, dict) else nome
            print(f"✓ Nuvemshop: conectado à loja '{nome}'")
        except ErroHTTP as e:
            print(f"✗ Nuvemshop: {e}")
            ok = False
    if cfg.faltando("telegram"):
        print(f"✗ Telegram: faltam {', '.join(cfg.faltando('telegram'))}")
        ok = False
    else:
        try:
            bot = requisitar("GET", f"{cfg.telegram_api_base}/bot{cfg.telegram_token}/getMe").corpo
            print(f"✓ Telegram: bot @{bot['result']['username']}")
            if args.mensagem:
                telegram.enviar(cfg.telegram_token, cfg.telegram_chat_id,
                                "✅ Teste da rotina de pedidos: o bot consegue enviar mensagens aqui.",
                                cfg.telegram_api_base)
                print("✓ Telegram: mensagem de teste enviada")
        except ErroHTTP as e:
            print(f"✗ Telegram: {e}")
            ok = False
    if cfg.mandae_token:
        if args.rastreio:
            try:
                print(f"✓ Mandaê API: {mandae_api.consultar(cfg, args.rastreio)}")
            except ErroHTTP as e:
                print(f"✗ Mandaê API: {e}")
                ok = False
        else:
            print("• Mandaê API: token configurado (use --rastreio CODIGO para testar)")
    else:
        print("• Mandaê API: sem token, a situação dos pedidos vem só do painel (Claude in Chrome)")
    return 0 if ok else 1


# --------------------------------------------------------------------------- coletar
def cmd_coletar(cfg, args) -> int:
    _exigir(cfg, "nuvemshop")
    pasta = _pasta_do_dia(args.data)
    agora_ = agora()
    pedidos = Nuvemshop(cfg).pedidos_pendentes(cfg.dias_historico, agora_)
    pedidos.sort(key=lambda p: p.get("number") or 0)
    _salvar(pasta / "pedidos.json", {"coletado_em": agora_.isoformat(), "pedidos": pedidos})

    api: dict[str, dict] = {}
    erros_api: list[str] = []
    if cfg.mandae_token:
        for p in pedidos:
            if p.get("payment_status") != "paid" or retirada_na_loja(p):
                continue
            codigo = (p.get("shipping_tracking_number") or "").strip() or \
                cfg.mandae_modelo_rastreio.format(number=p.get("number"), id=p.get("id"))
            try:
                reg = mandae_api.consultar(cfg, codigo)
            except ErroHTTP as e:
                erros_api.append(f"#{p.get('number')}: {e}")
                continue
            if reg:
                reg["pedido"] = str(p.get("number"))
                api[str(p.get("number"))] = reg
        _salvar(pasta / "mandae_api.json", {"resultados": api, "erros": erros_api})

    _escrever_conferencia(pasta, pedidos, api)
    pagos = [p for p in pedidos if p.get("payment_status") == "paid"]
    print(f"Pedidos abertos não enviados: {len(pedidos)} (pagos: {len(pagos)})")
    if cfg.mandae_token:
        print(f"Mandaê API: {len(api)} encontrados, {len(erros_api)} erros")
    print(f"Lista para conferência no painel: {pasta / 'conferencia_mandae.md'}")
    print(f"Grave o resultado da conferência em: {pasta / 'mandae_painel.json'}")
    return 0


def _escrever_conferencia(pasta: Path, pedidos: list[dict], api: dict[str, dict]) -> None:
    linhas = [
        f"# Conferência no painel da Mandaê ({pasta.name})",
        "",
        "Pedidos pagos e ainda não enviados na Nuvemshop. Procure CADA um no painel da Mandaê",
        "e registre em `mandae_painel.json` (formato em `rotina/painel.py`).",
        "",
        "| Pedido | Cliente | Na Nuvemshop | Pago em | Rastreio na Nuvemshop | API Mandaê |",
        "|---|---|---|---|---|---|",
    ]
    for p in pedidos:
        if p.get("payment_status") != "paid":
            continue
        num = str(p.get("number"))
        situacao = "não embalado" if p.get("shipping_status") == "unpacked" else "embalado, não enviado"
        if retirada_na_loja(p):
            situacao += " (retirada na loja: não precisa conferir)"
        reg = api.get(num)
        api_txt = f"{reg.get('rastreio')}: {reg.get('status_painel')}" if reg else "-"
        linhas.append(
            f"| {num} | {nome_cliente(p)} | {situacao} | {(p.get('paid_at') or '')[:10]} "
            f"| {p.get('shipping_tracking_number') or '-'} | {api_txt} |"
        )
    (pasta / "conferencia_mandae.md").write_text("\n".join(linhas) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------- finalizar
def cmd_finalizar(cfg, args) -> int:
    pasta = _pasta_do_dia(args.data)
    arq_pedidos = pasta / "pedidos.json"
    if not arq_pedidos.exists():
        sys.exit(f"Não encontrei {arq_pedidos}. Rode primeiro: python -m rotina coletar")
    pedidos = json.loads(arq_pedidos.read_text(encoding="utf-8"))["pedidos"]

    arq_painel = pasta / "mandae_painel.json"
    erros_tecnicos: list[str] = []
    if arq_painel.exists():
        dados_painel = painel.carregar(arq_painel)
    else:
        dados_painel = {"painel_acessivel": False, "pedidos": [], "ocorrencias": []}
        erros_tecnicos.append("Arquivo de conferência do painel Mandaê não foi gerado hoje; ocorrências não verificadas.")

    api = _ler(pasta / "mandae_api.json", {}).get("resultados", {})
    for erro in _ler(pasta / "mandae_api.json", {}).get("erros", [])[:5]:
        erros_tecnicos.append(f"API Mandaê: {erro}")

    arq_estado = cfgmod.PASTA_DADOS / "estado.json"
    estado = _ler(arq_estado, {})

    analise = analisar(cfg, pedidos, dados_painel, api, estado, agora())
    analise.erros_tecnicos.extend(erros_tecnicos)

    if args.aplicar:
        _exigir(cfg, "nuvemshop")
        ns = Nuvemshop(cfg)
        for p in analise.pedidos:
            if not p.marcar_enviado:
                continue
            try:
                atual = ns.pedido(p.id)
                if atual.get("shipping_status") != "fulfilled":
                    ns.marcar_enviado(p.id, p.rastreio, p.link_rastreio)
                p.resultado_atualizacao = "ok"
            except Exception as e:  # noqa: BLE001 - qualquer falha vira alerta no relatório
                p.resultado_atualizacao = f"erro:{e}"
    else:
        for p in analise.pedidos:
            if p.marcar_enviado:
                p.resultado_atualizacao = "simulado"

    texto = relatorio.montar(analise, simulado=not args.aplicar)
    (pasta / "relatorio.html").write_text(texto, encoding="utf-8")
    _salvar(pasta / "resultado.json", {
        "gerado_em": analise.gerado_em.isoformat(),
        "aplicado": args.aplicar,
        "atualizacoes": [
            {"pedido": p.numero, "rastreio": p.rastreio, "resultado": p.resultado_atualizacao}
            for p in analise.pedidos if p.marcar_enviado
        ],
        "problemas": [{"gravidade": pr.gravidade, "texto": pr.texto} for pr in analise.problemas],
    })
    print(texto)

    if args.enviar:
        _exigir(cfg, "telegram")
        partes = telegram.enviar(cfg.telegram_token, cfg.telegram_chat_id, texto, cfg.telegram_api_base)
        estado_novo = novo_estado(analise)
        # Mantém ocorrências antigas que sumiram da listagem do painel (evita "nova" falsa)
        estado_novo["ocorrencias"] = {**estado.get("ocorrencias", {}), **estado_novo["ocorrencias"]}
        _salvar(arq_estado, estado_novo)
        print(f"\n✓ Relatório enviado ao Telegram ({partes} mensagem(ns)).")
    return 0


# --------------------------------------------------------------------------- configuração inicial
def cmd_nuvemshop_token(cfg, args) -> int:
    """Troca o código de autorização (da instalação do app) pelo token de acesso permanente."""
    r = requisitar("POST", "https://www.tiendanube.com/apps/authorize/token", corpo={
        "client_id": args.client_id,
        "client_secret": args.client_secret,
        "grant_type": "authorization_code",
        "code": args.code,
    }, tentativas=1).corpo
    if not isinstance(r, dict) or "access_token" not in r:
        print(f"Resposta inesperada: {r}")
        return 1
    print("Copie para o arquivo .env:")
    print(f"NUVEMSHOP_STORE_ID={r.get('user_id')}")
    print(f"NUVEMSHOP_ACCESS_TOKEN={r['access_token']}")
    print(f"(permissões concedidas: {r.get('scope')})")
    return 0


def cmd_telegram_chats(cfg, args) -> int:
    """Lista os chats que falaram com o bot recentemente, para descobrir o TELEGRAM_CHAT_ID."""
    if not cfg.telegram_token:
        sys.exit("Preencha TELEGRAM_BOT_TOKEN no .env primeiro.")
    r = requisitar("GET", f"{cfg.telegram_api_base}/bot{cfg.telegram_token}/getUpdates").corpo
    chats = {}
    for upd in r.get("result", []):
        msg = upd.get("message") or upd.get("channel_post") or upd.get("my_chat_member") or {}
        chat = msg.get("chat")
        if chat:
            chats[chat["id"]] = chat.get("title") or chat.get("first_name") or chat.get("username")
    if not chats:
        print("Nenhum chat encontrado. Mande uma mensagem ao bot (ou adicione-o ao grupo e escreva algo) e rode de novo.")
        return 1
    for cid, nome in chats.items():
        print(f"TELEGRAM_CHAT_ID={cid}    # {nome}")
    return 0


# --------------------------------------------------------------------------- alerta
def cmd_alerta(cfg, args) -> int:
    """Envia um aviso curto ao Telegram (usado quando alguma etapa da rotina falha)."""
    from html import escape
    _exigir(cfg, "telegram")
    texto = f"⚠️ <b>Rotina de pedidos</b>\n{escape(args.texto)}"
    telegram.enviar(cfg.telegram_token, cfg.telegram_chat_id, texto, cfg.telegram_api_base)
    print("✓ Alerta enviado.")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m rotina", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="comando", required=True)

    t = sub.add_parser("testar", help="confere configuração e conexões")
    t.add_argument("--mensagem", action="store_true", help="envia uma mensagem de teste ao Telegram")
    t.add_argument("--rastreio", help="código para testar a API da Mandaê")

    c = sub.add_parser("coletar", help="busca pedidos pendentes na Nuvemshop")
    c.add_argument("--data", help="AAAA-MM-DD (padrão: hoje)")

    f = sub.add_parser("finalizar", help="analisa, atualiza a Nuvemshop e gera/envia o relatório")
    f.add_argument("--data", help="AAAA-MM-DD (padrão: hoje)")
    f.add_argument("--aplicar", action="store_true", help="marca pedidos como enviados na Nuvemshop")
    f.add_argument("--enviar", action="store_true", help="envia o relatório ao Telegram")

    for fluxo in (sys.stdout, sys.stderr):  # emojis no console do Windows
        try:
            fluxo.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    al = sub.add_parser("alerta", help="envia um aviso curto ao Telegram")
    al.add_argument("texto")

    nt = sub.add_parser("nuvemshop-token", help="obtém o token de acesso da Nuvemshop (configuração inicial)")
    nt.add_argument("--client-id", required=True)
    nt.add_argument("--client-secret", required=True)
    nt.add_argument("--code", required=True, help="código recebido após instalar o app na loja")

    sub.add_parser("telegram-chats", help="mostra o ID dos chats que falaram com o bot")

    args = ap.parse_args(argv)
    cfg = cfgmod.carregar()
    comandos = {
        "testar": cmd_testar, "coletar": cmd_coletar, "finalizar": cmd_finalizar, "alerta": cmd_alerta,
        "nuvemshop-token": cmd_nuvemshop_token, "telegram-chats": cmd_telegram_chats,
    }
    return comandos[args.comando](cfg, args)


if __name__ == "__main__":
    sys.exit(main())
