"""Normalização de textos, números de RN e datas das planilhas."""

from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime

SEGMENTOS = ("OD", "AMB", "HCO", "HSO", "REF", "PAC")
_SUFIXO_DUT = " com diretriz de utilizacao"


def chave(texto: str) -> str:
    """Sem acento, caixa, pontuação nem espaço repetido."""
    decomposto = unicodedata.normalize("NFKD", texto.casefold())
    sem_acento = "".join(c for c in decomposto if not unicodedata.combining(c))
    return re.sub(r"\W+", " ", sem_acento).strip()


def sem_sufixo_dut(chave_do_nome: str) -> str:
    return chave_do_nome.removesuffix(_SUFIXO_DUT)


def rns(texto: str) -> list[str]:
    """RNs citadas, na ordem: "465/2021"."""
    return re.findall(r"\b(\d{3}/\d{4})\b", re.sub(r"RN\s*(?=\d)", " ", texto))


def data_iso(texto: str) -> str:
    """ "01/08/2022" vira "2022-08-01"; vazio se a data for inválida."""
    achado = re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})", texto.strip())
    if not achado:
        return ""
    dia, mes, ano = map(int, achado.groups())
    try:
        return date(ano, mes, dia).isoformat()
    except ValueError:
        return ""


def celula(valor: object) -> str:
    """Valor da célula como texto, com as quebras de linha preservadas."""
    if valor is None:
        return ""
    if isinstance(valor, datetime):
        return valor.strftime("%d/%m/%Y")
    linhas = (re.sub(r"\s+", " ", x).strip() for x in str(valor).splitlines())
    return "\n".join(x for x in linhas if x)
