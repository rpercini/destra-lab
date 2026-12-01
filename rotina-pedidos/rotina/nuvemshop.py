"""Cliente da API da Nuvemshop (pedidos).

Referência: https://tiendanube.github.io/api-documentation/resources/order
- Autenticação: cabeçalho "Authentication: bearer <token>" + User-Agent com contato.
- shipping_status do pedido: "unpacked" (não embalado), "unfulfilled" (embalado, não enviado),
  "fulfilled" (enviado).
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from .config import Config
from .http import ErroHTTP, requisitar

STATUS_PENDENTES = ("unpacked", "unfulfilled")
CAMPOS = ",".join([
    "id", "number", "status", "payment_status", "shipping_status", "created_at", "paid_at",
    "shipped_at", "cancelled_at", "updated_at", "shipping_tracking_number", "shipping_tracking_url",
    "shipping_option", "shipping_option_code", "shipping_pickup_type", "shipping",
    "customer", "contact_name", "shipping_address", "total", "products", "owner_note", "note",
])


class Nuvemshop:
    def __init__(self, cfg: Config):
        self.base = f"{cfg.nuvemshop_api_base}/{cfg.nuvemshop_store_id}"
        self.cab = {
            "Authentication": f"bearer {cfg.nuvemshop_token}",
            "User-Agent": cfg.nuvemshop_user_agent,
        }
        self.cfg = cfg

    def _get(self, caminho: str, params: dict[str, Any] | None = None):
        from urllib.parse import urlencode
        url = f"{self.base}{caminho}"
        if params:
            url += "?" + urlencode(params)
        return requisitar("GET", url, self.cab)

    def loja(self) -> dict:
        return self._get("/store").corpo

    def pedidos(self, shipping_status: str, desde: datetime) -> list[dict]:
        """Todos os pedidos abertos com o shipping_status informado, criados desde `desde`."""
        resultado: list[dict] = []
        pagina = 1
        while True:
            try:
                r = self._get("/orders", {
                    "status": "open",
                    "shipping_status": shipping_status,
                    "created_at_min": desde.isoformat(),
                    "per_page": 200,
                    "page": pagina,
                    "fields": CAMPOS,
                })
            except ErroHTTP as e:
                # A Nuvemshop responde 404 quando a página não existe (fim da lista)
                if e.status == 404:
                    break
                raise
            lote = r.corpo or []
            resultado.extend(lote)
            if len(lote) < 200:
                break
            pagina += 1
        return resultado

    def pedidos_pendentes(self, dias_historico: int, agora: datetime) -> list[dict]:
        desde = agora - timedelta(days=dias_historico)
        vistos: dict[int, dict] = {}
        for st in STATUS_PENDENTES:
            for p in self.pedidos(st, desde):
                vistos[p["id"]] = p
        # Filtro de segurança no cliente, caso a API ignore algum parâmetro
        return [
            p for p in vistos.values()
            if p.get("status") == "open" and p.get("shipping_status") in STATUS_PENDENTES
        ]

    def pedido(self, pedido_id: int) -> dict:
        return self._get(f"/orders/{pedido_id}").corpo

    def marcar_enviado(self, pedido_id: int, codigo: str, url: str) -> dict:
        """Marca o pedido como enviado, com código e link de rastreio, e confere o resultado."""
        corpo = {
            "shipping_tracking_number": codigo,
            "shipping_tracking_url": url,
            "notify_customer": self.cfg.notificar_cliente,
        }
        requisitar("POST", f"{self.base}/orders/{pedido_id}/fulfill", self.cab, corpo)
        confirmado = self.pedido(pedido_id)
        if confirmado.get("shipping_status") != "fulfilled":
            raise RuntimeError(
                "a Nuvemshop aceitou o pedido de envio, mas o pedido continua como "
                f"'{confirmado.get('shipping_status')}'"
            )
        return confirmado


def nome_cliente(p: dict) -> str:
    nome = (p.get("customer") or {}).get("name") or p.get("contact_name") \
        or (p.get("shipping_address") or {}).get("name") or "?"
    partes = nome.split()
    if len(partes) >= 2:
        return f"{partes[0]} {partes[-1][0]}."
    return nome


def forma_envio(p: dict) -> str:
    opcao = p.get("shipping_option")
    if isinstance(opcao, dict):
        return opcao.get("name") or opcao.get("code") or ""
    return opcao or p.get("shipping_option_code") or p.get("shipping") or ""


def retirada_na_loja(p: dict) -> bool:
    return (p.get("shipping_pickup_type") or "").lower() == "pickup"
