"""Texto das diretrizes de utilização, no PDF do Anexo II da RN 465/2021."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from rol import pdf, pdf_md
from rol.texto import data_iso

_FIM_DO_SUMARIO = "ANEXO II - DIRETRIZES DE UTILIZAÇÃO PARA COBERTURA DE"
_APENDICE = "APÊNDICE DE NORMATIVOS"


class ErroDiretrizes(Exception):
    """O Anexo II não tem a estrutura esperada."""


@dataclass(frozen=True)
class Diretriz:
    numero: int
    titulo: str
    texto: str
    excluida: bool


def converter(caminho: Path) -> str:
    """Markdown do PDF, com `~~` na redação antiga."""
    conversao = pdf_md.montar_corpo(pdf.ler_pdf(caminho))
    if conversao.paginas_sem_texto:
        paginas = ", ".join(map(str, conversao.paginas_sem_texto))
        raise ErroDiretrizes(f"{caminho.name}: páginas sem texto: {paginas}")
    if conversao.aproveitamento < pdf_md.APROVEITAMENTO_MINIMO:
        raise ErroDiretrizes(f"{caminho.name}: parte do texto não foi lida")
    return conversao.markdown


def alteracoes(markdown: str) -> dict[str, str]:
    """RNs e datas do "Apêndice de normativos", no fim do Anexo II."""
    apendice = markdown[markdown.rfind(_APENDICE) :]
    datas = re.findall(
        r"RN\s*nº\s*(\d{3})\s*[,.]?\s*de\s*(\d{2}/\d{2}/\d{4})", apendice
    )
    return {f"{numero}/{data[-4:]}": data_iso(data) for numero, data in datas}


def _titulo(linha: str, numero: int) -> bool:
    achado = re.match(rf"[*~\s]*{numero}\\?\.\s*[*~]*\s*(.*)", linha)
    if not achado:
        return False
    # Títulos começam em maiúsculas; critérios, por "Cobertura obrigatória...".
    # "sFlt" e afins ficam no meio do título, nunca no começo.
    inicio = re.sub(r"[^A-Za-zÀ-ÿ]", "", achado[1])[:4]
    return len(inicio) > 2 and inicio.isupper()


def _cortar(linhas: list[str]) -> dict[int, list[str]]:
    """Separa por número, em sequência: a 5 só começa depois da 4."""
    partes: dict[int, list[str]] = {}
    for linha in linhas:
        if _titulo(linha, len(partes) + 1):
            partes[len(partes) + 1] = []
        if partes:
            partes[len(partes)].append(linha)
    return partes


def _cortar_sumario(linhas: list[str]) -> dict[int, str]:
    """Como o anterior, em texto corrido: o PDF às vezes junta duas entradas."""
    texto = " ".join(x for x in linhas if x)
    inicios: list[int] = []
    while achado := re.compile(
        rf"(?<![^\s*])(?:~~)?{len(inicios) + 1}\\?\.\s*[*~]*\s*[A-ZÀ-Ý][A-ZÀ-Ý-]"
    ).search(texto, inicios[-1] if inicios else 0):
        inicios.append(achado.start())
    fins = [*inicios[1:], len(texto)]
    return {
        n: texto[a:b] for n, (a, b) in enumerate(zip(inicios, fins, strict=True), 1)
    }


def _limpar_titulo(bruto: str) -> tuple[str, bool]:
    # Tira o número da página: "TÍTULO … 11" ou, sem as reticências, "TÍTULO 11".
    bruto = re.split(r"\s*…\s*\d+", bruto)[0].replace("**", "").replace("\\", "")
    bruto = re.sub(r"\s\d{2,3}\s*$", "", bruto)
    bruto = re.sub(r"^(~~)?\d+\.\s*", r"\1", bruto)
    notas = r"\((?:inclu|alterad|atualizad|exclu)[^)]*\)?"
    atual = re.sub(notas, "", re.sub(r"~~.*?~~", "", bruto), flags=re.IGNORECASE)
    if re.search(r"[A-Za-z]{3}", atual):
        return " ".join(atual.split()).strip(" ;-–"), False
    antigo = re.sub(notas, "", bruto.replace("~~", ""), flags=re.IGNORECASE)
    return " ".join(antigo.split()).strip(" ;-–"), True


def ler(markdown: str) -> list[Diretriz]:
    linhas = markdown.replace("\r\n", "\n").split("\n")
    marcos = [i for i, x in enumerate(linhas) if x.startswith(f"## {_FIM_DO_SUMARIO}")]
    fins = [i for i, x in enumerate(linhas) if _APENDICE in x and "…" not in x]
    if len(marcos) != 1 or not fins or fins[-1] < marcos[0]:
        raise ErroDiretrizes("Não achei o início ou o fim das diretrizes no Anexo II")
    sumario = _cortar_sumario(linhas[: marcos[0]])
    corpo = _cortar(linhas[marcos[0] : fins[-1]])
    if not corpo or sumario.keys() != corpo.keys():
        raise ErroDiretrizes(
            f"O sumário tem {len(sumario)} diretrizes e o texto, {len(corpo)}"
        )
    diretrizes = []
    for numero, trecho in corpo.items():
        titulo, excluida = _limpar_titulo(sumario[numero])
        diretrizes.append(Diretriz(numero, titulo, "\n".join(trecho).strip(), excluida))
    return diretrizes
