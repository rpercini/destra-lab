"""Leitura de configuração: arquivo .env (rotina-pedidos/.env) + variáveis de ambiente.

Variáveis de ambiente têm prioridade sobre o .env.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PASTA_DADOS = Path(os.environ.get("ROTINA_PASTA_DADOS") or RAIZ / "dados")


def _ler_env(caminho: Path) -> dict[str, str]:
    valores: dict[str, str] = {}
    if not caminho.exists():
        return valores
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        chave, valor = linha.split("=", 1)
        valor = valor.strip()
        if len(valor) >= 2 and valor[0] == valor[-1] and valor[0] in "\"'":
            valor = valor[1:-1]
        valores[chave.strip()] = valor
    return valores


def _bool(valor: str | None, padrao: bool) -> bool:
    if valor is None or valor == "":
        return padrao
    return valor.strip().lower() in {"1", "true", "sim", "s", "yes", "y"}


@dataclass
class Config:
    nuvemshop_store_id: str = ""
    nuvemshop_token: str = ""
    nuvemshop_user_agent: str = ""
    nuvemshop_api_base: str = "https://api.nuvemshop.com.br/v1"
    notificar_cliente: bool = True

    mandae_token: str = ""
    mandae_api_base: str = "https://api.mandae.com.br/v2"
    # Como montar o código de rastreio Mandaê a partir do pedido Nuvemshop,
    # quando o pedido ainda não tem código de rastreio. Campos: {number}, {id}.
    mandae_modelo_rastreio: str = "{number}"
    mandae_modelo_url_rastreio: str = "https://rastreae.com.br/busca/{codigo}"

    telegram_token: str = ""
    telegram_chat_id: str = ""
    telegram_api_base: str = "https://api.telegram.org"

    dias_uteis_alerta_sem_envio: int = 2
    dias_alerta_sem_movimento: int = 3
    dias_historico: int = 60
    feriados: set[str] = field(default_factory=set)  # AAAA-MM-DD

    def faltando(self, *grupos: str) -> list[str]:
        exigidos = {
            "nuvemshop": [
                ("NUVEMSHOP_STORE_ID", self.nuvemshop_store_id),
                ("NUVEMSHOP_ACCESS_TOKEN", self.nuvemshop_token),
                ("NUVEMSHOP_USER_AGENT", self.nuvemshop_user_agent),
            ],
            "mandae": [("MANDAE_API_TOKEN", self.mandae_token)],
            "telegram": [
                ("TELEGRAM_BOT_TOKEN", self.telegram_token),
                ("TELEGRAM_CHAT_ID", self.telegram_chat_id),
            ],
        }
        return [nome for g in grupos for nome, valor in exigidos[g] if not valor]


def carregar(caminho_env: Path | None = None) -> Config:
    arquivo = _ler_env(caminho_env or RAIZ / ".env")

    def v(chave: str, padrao: str = "") -> str:
        return os.environ.get(chave) or arquivo.get(chave) or padrao

    padrao = Config()
    feriados = {f.strip() for f in v("FERIADOS").split(",") if f.strip()}
    return Config(
        nuvemshop_store_id=v("NUVEMSHOP_STORE_ID"),
        nuvemshop_token=v("NUVEMSHOP_ACCESS_TOKEN"),
        nuvemshop_user_agent=v("NUVEMSHOP_USER_AGENT"),
        nuvemshop_api_base=v("NUVEMSHOP_API_BASE", padrao.nuvemshop_api_base).rstrip("/"),
        notificar_cliente=_bool(v("NOTIFICAR_CLIENTE"), True),
        mandae_token=v("MANDAE_API_TOKEN"),
        mandae_api_base=v("MANDAE_API_BASE", padrao.mandae_api_base).rstrip("/"),
        mandae_modelo_rastreio=v("MANDAE_MODELO_RASTREIO", padrao.mandae_modelo_rastreio),
        mandae_modelo_url_rastreio=v("MANDAE_MODELO_URL_RASTREIO", padrao.mandae_modelo_url_rastreio),
        telegram_token=v("TELEGRAM_BOT_TOKEN"),
        telegram_chat_id=v("TELEGRAM_CHAT_ID"),
        telegram_api_base=v("TELEGRAM_API_BASE", padrao.telegram_api_base).rstrip("/"),
        dias_uteis_alerta_sem_envio=int(v("DIAS_UTEIS_ALERTA_SEM_ENVIO", "2")),
        dias_alerta_sem_movimento=int(v("DIAS_ALERTA_SEM_MOVIMENTO", "3")),
        dias_historico=int(v("DIAS_HISTORICO", "60")),
        feriados=feriados,
    )
