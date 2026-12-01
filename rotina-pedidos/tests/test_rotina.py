"""Testes da rotina (somente biblioteca padrão).

Rodar a partir da pasta rotina-pedidos:  python -m unittest discover -s tests -v
O teste de ponta a ponta sobe um servidor falso que imita a Nuvemshop e o Telegram.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from rotina import classificacao as C  # noqa: E402
from rotina import telegram  # noqa: E402
from rotina.analise import analisar, novo_estado  # noqa: E402
from rotina.config import Config  # noqa: E402
from rotina.datas import BRT, agora, dias_uteis_entre, parse  # noqa: E402
from rotina.painel import categoria_pedido, validar  # noqa: E402
from rotina.relatorio import montar  # noqa: E402


class TestClassificacao(unittest.TestCase):
    def test_casos(self):
        casos = {
            "Em trânsito": C.EM_TRANSITO,
            "Objeto coletado": C.EM_TRANSITO,
            "Saiu para entrega ao destinatário": C.EM_TRANSITO,
            "Entregue": C.ENTREGUE,
            "Destinatário ausente": C.PROBLEMA,
            "Endereço não localizado": C.PROBLEMA,
            "Em devolução ao remetente": C.PROBLEMA,
            "Aguardando coleta": C.AGUARDANDO,
            "Aguardando envio": C.AGUARDANDO,
            "Pedido recebido": C.AGUARDANDO,
            "Etiqueta gerada": C.AGUARDANDO,
            "Aguardando retirada na agência": C.PROBLEMA,
            "Cancelado": C.CANCELADO,
            "": C.DESCONHECIDO,
            "Qualquer coisa": C.DESCONHECIDO,
        }
        for texto, esperado in casos.items():
            with self.subTest(texto=texto):
                self.assertEqual(C.classificar(texto), esperado)

    def test_ja_enviado_explicito_prevalece(self):
        self.assertEqual(categoria_pedido({"status_painel": "Processando", "ja_enviado": True}), C.EM_TRANSITO)
        self.assertEqual(categoria_pedido({"status_painel": "Em trânsito", "ja_enviado": False}), C.AGUARDANDO)
        self.assertEqual(categoria_pedido({"encontrado": False, "status_painel": "Em trânsito"}), C.DESCONHECIDO)


class TestDatas(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse("2026-11-28T14:03:11+0000").hour, 11)  # UTC -> BRT
        self.assertEqual(parse("30/11/2026 10:02").day, 30)
        self.assertEqual(parse("30/11/2026").month, 11)
        self.assertIsNone(parse("ontem"))

    def test_dias_uteis(self):
        sexta = parse("2026-11-27T10:00:00-03:00")
        terca = parse("2026-12-01T08:00:00-03:00")
        self.assertEqual(dias_uteis_entre(sexta, terca), 2)  # seg + ter
        self.assertEqual(dias_uteis_entre(sexta, terca, {"2026-11-30"}), 1)


class TestTelegram(unittest.TestCase):
    def test_divide_sem_estourar(self):
        texto = "\n\n".join(f"<b>Seção {i}</b>\n" + "\n".join("linha " * 20 for _ in range(10)) for i in range(15))
        partes = telegram.dividir(texto)
        self.assertGreater(len(partes), 1)
        self.assertTrue(all(len(p) <= telegram.LIMITE for p in partes))
        self.assertEqual("".join(partes).replace("\n", ""), texto.replace("\n", ""))


def _cenario(agora_):
    """Pedidos da Nuvemshop + painel Mandaê com todos os tipos de situação."""
    def iso(dias_atras: float) -> str:
        return (agora_ - timedelta(days=dias_atras)).isoformat()

    def pedido(num, envio="unpacked", pagamento="paid", pago_ha=0.1, **extra):
        return {
            "id": 9000 + num, "number": num, "status": "open", "payment_status": pagamento,
            "shipping_status": envio, "created_at": iso(pago_ha + 0.1),
            "paid_at": iso(pago_ha) if pagamento == "paid" else None,
            "customer": {"name": "Maria da Souza"}, "shipping_option": "Mandaê Econômico",
            "shipping_tracking_number": None, **extra,
        }

    pedidos = [
        pedido(1001, pago_ha=8),                          # atrasado e não está na Mandaê
        pedido(1002, envio="unfulfilled", pago_ha=1),     # em trânsito -> marcar enviado
        pedido(1003),                                      # aguardando coleta, no prazo
        pedido(1004, envio="unfulfilled", pago_ha=3),     # ocorrência na entrega
        pedido(1005, pagamento="pending"),                 # aguardando pagamento
        pedido(1006),                                      # não conferido no painel
        pedido(1007, pago_ha=1),                           # coletado sem rastreio
    ]
    painel = {
        "painel_acessivel": True,
        "pedidos": [
            {"pedido": "1001", "encontrado": False},
            {"pedido": "1002", "encontrado": True, "rastreio": "MDE1002", "status_painel": "Em trânsito",
             "ultimo_evento_em": iso(0.5)},
            {"pedido": "1003", "encontrado": True, "status_painel": "Aguardando coleta"},
            {"pedido": "1004", "encontrado": True, "rastreio": "MDE1004", "status_painel": "Destinatário ausente",
             "ultimo_evento_em": iso(1)},
            {"pedido": "1007", "encontrado": True, "status_painel": "Coletado", "rastreio": ""},
        ],
        "ocorrencias": [
            {"id": "T1", "pedido": "1004", "situacao": "aberta", "assunto": "Destinatário ausente",
             "aberta_em": iso(1), "ultima_resposta": "Favor confirmar o endereço & complemento <apto>.",
             "ultima_resposta_em": iso(0.5), "ultima_resposta_autor": "Mandaê", "pedido_no_painel": True},
            {"id": "T2", "pedido": "1001", "situacao": "encerrada", "assunto": "Coleta não realizada",
             "aberta_em": iso(4), "encerrada_em": iso(1), "ultima_resposta": "Coleta reagendada.",
             "ultima_resposta_em": iso(1), "ultima_resposta_autor": "Mandaê", "pedido_no_painel": False},
            {"id": "T3", "pedido": "900", "situacao": "encerrada", "assunto": "Antiga",
             "aberta_em": iso(40), "encerrada_em": iso(30), "ultima_resposta": "ok",
             "ultima_resposta_em": iso(30), "ultima_resposta_autor": "Mandaê"},
            {"id": "T4", "pedido": "", "situacao": "Em aberto", "assunto": "Atraso",
             "aberta_em": iso(5), "ultima_resposta": "Cobrando posição.", "ultima_resposta_em": iso(4),
             "ultima_resposta_autor": "Loja"},
        ],
    }
    for o in painel["ocorrencias"]:
        o["situacao"] = "aberta" if o["situacao"].lower() in ("aberta", "em aberto") else "encerrada"
    for p in painel["pedidos"]:
        p["categoria"] = categoria_pedido(p)
    return pedidos, painel


class TestAnalise(unittest.TestCase):
    def setUp(self):
        self.agora = parse("2026-12-01T08:00:00-03:00")
        self.cfg = Config()
        self.pedidos, self.painel = _cenario(self.agora)
        self.a = analisar(self.cfg, self.pedidos, self.painel, {}, {}, self.agora)
        self.por_num = {p.numero: p for p in self.a.pedidos}

    def test_acoes(self):
        marcar = {p.numero for p in self.a.pedidos if p.marcar_enviado}
        self.assertEqual(marcar, {"1002", "1004"})
        self.assertEqual(self.por_num["1002"].link_rastreio, "https://rastreae.com.br/busca/MDE1002")

    def test_problemas(self):
        textos = " || ".join(pr.texto for pr in self.a.problemas)
        self.assertIn("#1001 Maria S.: pago há", textos)
        self.assertIn("não consta na Mandaê", textos)
        self.assertIn("#1004 Maria S.: ocorrência na entrega", textos)
        self.assertIn("#1007 saiu pela Mandaê", textos)
        self.assertIn("Ocorrência T2 (#1001) foi encerrada, mas o pedido ainda não aparece na Mandaê", textos)
        self.assertIn("Ocorrência T1 (#1004): a Mandaê respondeu", textos)
        self.assertIn("Ocorrência T4: sem resposta da Mandaê há 4 dias", textos)
        self.assertNotIn("#1003", textos)
        self.assertEqual(self.a.sem_conferencia, ["1006"])
        self.assertEqual(self.a.problemas[0].gravidade, "alta")

    def test_ocorrencias_primeira_execucao(self):
        por_id = {o.dados["id"]: o for o in self.a.ocorrencias}
        self.assertTrue(por_id["T2"].encerrada_agora)      # fechada ontem
        self.assertFalse(por_id["T3"].encerrada_agora)     # fechada há 30 dias
        self.assertFalse(por_id["T1"].nova)                # 1ª execução não marca "nova"

    def test_segunda_execucao_detecta_novidades(self):
        estado = novo_estado(self.a)
        pedidos, painel = _cenario(self.agora)
        painel["ocorrencias"][0]["ultima_resposta"] = "Nova resposta"
        painel["ocorrencias"][3]["situacao"] = "encerrada"
        painel["ocorrencias"].append({"id": "T5", "situacao": "aberta", "assunto": "Nova"})
        a2 = analisar(self.cfg, pedidos, painel, {}, estado, self.agora)
        por_id = {o.dados["id"]: o for o in a2.ocorrencias}
        self.assertTrue(por_id["T1"].nova_resposta)
        self.assertTrue(por_id["T4"].encerrada_agora)
        self.assertTrue(por_id["T5"].nova)
        self.assertFalse(por_id["T2"].encerrada_agora)  # já reportada ontem
        self.assertFalse(por_id["T3"].nova)

    def test_relatorio_escapa_html(self):
        for p in self.a.pedidos:
            if p.marcar_enviado:
                p.resultado_atualizacao = "ok"
        texto = montar(self.a)
        self.assertIn("&amp; complemento &lt;apto&gt;", texto)
        self.assertIn("🚨 <b>Precisa de atenção</b>", texto)
        self.assertIn("#1002 Maria S.: MDE1002", texto)
        self.assertIn("Aguardando pagamento: 1", texto)
        self.assertIn("#1006", texto)

    def test_situacao_desconhecida_vira_aberta(self):
        import tempfile as _t
        from rotina import painel as P
        with _t.TemporaryDirectory() as d:
            arq = Path(d) / "p.json"
            arq.write_text(json.dumps({"pedidos": [], "ocorrencias": [
                {"id": "1", "situacao": "Aguardando resposta"},
                {"id": "2", "situacao": "Concluída"},
                {"id": "3", "situacao": "Em aberto"}]}), encoding="utf-8")
            sit = [o["situacao"] for o in P.carregar(arq)["ocorrencias"]]
        self.assertEqual(sit, ["aberta", "encerrada", "aberta"])

    def test_validacao_painel(self):
        self.assertEqual(validar({"pedidos": [{}], "ocorrencias": [{"id": "1"}]}),
                         ["pedidos[0] sem o campo 'pedido'", "ocorrencias[0] (id 1) sem 'situacao'"])


# ----------------------------------------------------------------- ponta a ponta
class _Falso(BaseHTTPRequestHandler):
    pedidos: dict[int, dict] = {}
    fulfill: list[tuple[int, dict]] = []
    telegram: list[dict] = []

    def log_message(self, *a):
        pass

    def _json(self, status, corpo):
        dados = json.dumps(corpo).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(dados)))
        self.end_headers()
        self.wfile.write(dados)

    def do_GET(self):
        url = urlparse(self.path)
        q = parse_qs(url.query)
        if url.path.startswith("/ns/"):
            assert self.headers["Authentication"] == "bearer TOKEN-NS", self.headers
            assert self.headers["User-Agent"] == "Destra Lab (teste@exemplo.com)"
        if url.path == "/ns/123/orders":
            if q["page"] != ["1"]:
                return self._json(404, {"description": "Last page is 1"})
            st = q["shipping_status"][0]
            return self._json(200, [p for p in self.pedidos.values() if p["shipping_status"] == st])
        if url.path.startswith("/ns/123/orders/"):
            return self._json(200, self.pedidos[int(url.path.rsplit("/", 1)[1])])
        if url.path == "/ns/123/store":
            return self._json(200, {"name": {"pt": "Destra Lab"}})
        if url.path == "/tg/botTG/getMe":
            return self._json(200, {"ok": True, "result": {"username": "destra_bot"}})
        self._json(404, {})

    def do_POST(self):
        corpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        url = urlparse(self.path)
        if url.path.endswith("/fulfill"):
            pid = int(url.path.split("/")[-2])
            self.fulfill.append((pid, corpo))
            self.pedidos[pid]["shipping_status"] = "fulfilled"
            return self._json(200, self.pedidos[pid])
        if url.path == "/tg/botTG/sendMessage":
            self.telegram.append(corpo)
            return self._json(200, {"ok": True})
        self._json(404, {})


class TestPontaAPonta(unittest.TestCase):
    def test_fluxo_completo(self):
        agora_ = agora()
        pedidos, painel = _cenario(agora_)
        _Falso.pedidos = {p["id"]: p for p in pedidos}
        _Falso.fulfill, _Falso.telegram = [], []
        srv = ThreadingHTTPServer(("127.0.0.1", 0), _Falso)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_address[1]}"

        with tempfile.TemporaryDirectory() as tmp:
            env = {
                **os.environ,
                "ROTINA_PASTA_DADOS": tmp,
                "NUVEMSHOP_API_BASE": f"{base}/ns", "NUVEMSHOP_STORE_ID": "123",
                "NUVEMSHOP_ACCESS_TOKEN": "TOKEN-NS", "NUVEMSHOP_USER_AGENT": "Destra Lab (teste@exemplo.com)",
                "TELEGRAM_API_BASE": f"{base}/tg", "TELEGRAM_BOT_TOKEN": "TG", "TELEGRAM_CHAT_ID": "-100",
                "MANDAE_API_TOKEN": "", "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1",
            }

            def rodar(*args):
                r = subprocess.run([sys.executable, "-m", "rotina", *args], cwd=RAIZ, env=env,
                                   capture_output=True, text=True, encoding="utf-8")
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                return r.stdout

            self.assertIn("conectado à loja 'Destra Lab'", rodar("testar"))
            saida = rodar("coletar")
            self.assertIn("Pedidos abertos não enviados: 7 (pagos: 6)", saida)
            pasta = Path(tmp) / agora_.date().isoformat()
            self.assertIn("| 1001 | Maria S. |", (pasta / "conferencia_mandae.md").read_text(encoding="utf-8"))

            # Simulação sem painel: não altera nada e avisa
            saida = rodar("finalizar")
            self.assertIn("SIMULAÇÃO", saida)
            self.assertIn("não foi gerado hoje", saida)
            self.assertEqual(_Falso.fulfill, [])

            # Com painel, aplicando e enviando
            painel_arquivo = {k: v for k, v in painel.items()}
            for p in painel_arquivo["pedidos"]:
                p.pop("categoria", None)
            (pasta / "mandae_painel.json").write_text(json.dumps(painel_arquivo, ensure_ascii=False), encoding="utf-8")
            saida = rodar("finalizar", "--aplicar", "--enviar")
            self.assertEqual(sorted(pid for pid, _ in _Falso.fulfill), [10002, 10004])
            corpo = dict(_Falso.fulfill)[10002]
            self.assertEqual(corpo, {"shipping_tracking_number": "MDE1002",
                                     "shipping_tracking_url": "https://rastreae.com.br/busca/MDE1002",
                                     "notify_customer": True})
            self.assertTrue(_Falso.telegram)
            self.assertEqual(_Falso.telegram[0]["parse_mode"], "HTML")
            self.assertEqual(_Falso.telegram[0]["chat_id"], "-100")
            self.assertIn("Relatório diário de pedidos", _Falso.telegram[0]["text"])
            self.assertTrue((Path(tmp) / "estado.json").exists())

            rodar("alerta", "Painel pediu login <2FA>")
            self.assertEqual(_Falso.telegram[-1]["text"], "⚠️ <b>Rotina de pedidos</b>\nPainel pediu login &lt;2FA&gt;")

            # Rodar de novo no mesmo dia não reenvia a atualização para pedidos já enviados
            _Falso.fulfill.clear()
            rodar("finalizar", "--aplicar")
            self.assertEqual(_Falso.fulfill, [])
        srv.shutdown()


if __name__ == "__main__":
    unittest.main()
