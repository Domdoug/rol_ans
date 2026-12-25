"""Leitura de PDF: linhas visuais, texto riscado e tabelas."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pymupdf

type Traco = tuple[float, float, float]
type Caixa = tuple[float, float, float, float]

_OPCOES = (
    pymupdf.TEXTFLAGS_RAWDICT
    & ~pymupdf.TEXT_PRESERVE_LIGATURES
    & ~pymupdf.TEXT_PRESERVE_IMAGES
)
_MESMA_LINHA = 2.0
_HIFENS = frozenset("-–—\u2010\u2011")
_NEGRITO = 16
_SOBRESCRITO = 1
_ANTES_DA_BARRA = frozenset("=+-–\u2212x×*")
_NO_ALTO = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
_LIGADURAS = {"Ɵ": "ti", "ơ": "tí", "Ʃ": "tt"}
_SUBSTITUIR = {
    **dict.fromkeys("\xa0\t\u2002\u2003\u2007\u2009\u202f", " "),
    "\xad": "",
    "\u200b": "",
}
# A fonte Symbol grava os sinais em códigos próprios, a partir de U+F020.
_SYMBOL = dict(
    zip(
        "ABCDEFGHIKLMNOPQRSTUWXYZabcdefghijklmnopqrstuwxyz"
        "\xa3\xb3\xb1\xb4\xb8\xb9\xbb\xa5\xd7\xe5\xd5\xd6\xb7\xb0\xce\xae\xde\xa2\x2d\xf2\xb6",
        "ΑΒΧΔΕΦΓΗΙΚΛΜΝΟΠΘΡΣΤΥΩΞΨΖαβχδεφγηιϕκλμνοπθρστυωξψζ≤≥±×÷≠≈∞⋅∑∏√•°∈→⇒′−∫∂",  # noqa: RUF001
        strict=True,
    )
)
# Marcadores de lista das fontes de desenhos.
_WINGDINGS = {"\xa7": "•", "\xd8": "•", "\x83": "•", "\x6f": "□", "\xa8": "□"}
_SO_EM_FORMULA = frozenset("∑∏√∫")


@dataclass(frozen=True)
class Trecho:
    """Texto contínuo com ou sem risco."""

    texto: str
    riscado: bool


type Celula = tuple[Trecho, ...]


@dataclass(frozen=True)
class Linha:
    """Linha visual, ou uma tabela inteira quando `tabela` tem conteúdo."""

    trechos: tuple[Trecho, ...]
    x: float
    y: float
    pagina: int
    x1: float
    negrito: bool = False
    tabela: tuple[tuple[Celula, ...], ...] = ()


@dataclass(frozen=True)
class Pagina:
    """Página lida; `letras` é a contagem de controle feita pelo PyMuPDF."""

    numero: int
    linhas: tuple[Linha, ...]
    sem_texto: bool
    letras: int = 0
    altura: float = 842.0
    formula: bool = False


@dataclass(frozen=True)
class _Caractere:
    texto: str
    caixa: Caixa
    base: float
    riscado: bool
    negrito: bool
    ganho: int = 0
    de_pe: int = 0
    """Número da linha, quando o texto não é horizontal."""
    formula: bool = False


def contar_letras(texto: str) -> int:
    """Quantidade de letras e dígitos."""
    return sum(c.isalnum() for c in texto)


def traduzir(texto: str, fonte: str) -> str:
    """Troca códigos próprios da fonte pelo sinal que aparece na página."""
    codigo = ord(texto[0]) if texto else 0
    if 0x1D400 <= codigo <= 0x1D7FF or texto == "\u210e":
        # Letra de fórmula: igual na página, mas a busca não a encontraria.
        return unicodedata.normalize("NFKC", texto)
    if "Wingdings" in fonte:
        comum = chr(codigo - 0xF000) if 0xF020 <= codigo <= 0xF0FF else texto
        return _WINGDINGS.get(comum, " " if comum == " " else "")
    if 0xF020 <= codigo <= 0xF0FF:
        comum = chr(codigo - 0xF000)
        # O marcador de lista vem deste jeito também em outras fontes.
        if "Symbol" in fonte or comum == "\xb7":
            return _SYMBOL.get(comum, comum)
        return comum
    return _SUBSTITUIR.get(texto, texto)


def _de_formula(texto: str, fonte: str) -> bool:
    """O caractere só aparece em fórmula montada, com partes acima e abaixo?"""
    if 0x1D400 <= ord(texto[0]) <= 0x1D7FF or traduzir(texto, fonte) in _SO_EM_FORMULA:
        return True
    return texto == "\uf03d" and "Symbol" in fonte


def corrigir_ligadura(texto: str, fonte: str, largura: float) -> str:
    """Desfaz as ligaduras que alguns PDFs em Calibri gravam trocadas.

    "últimos benefícios" vem como "úl/mos beneRcios". A largura, relativa ao
    corpo da letra, denuncia a troca: na Calibri, a barra tem 0,39 e "ti" tem
    0,55; "R" tem 0,54, "#" tem 0,50 e "fi" tem 0,53. Em
    negrito e na versão Light, as larguras de "R" são outras. Há ainda as que
    vêm com letra própria, como em "NormaƟva".
    """
    if texto in _LIGADURAS:
        return _LIGADURAS[texto]
    if "Calibri" not in fonte:
        return texto
    if texto == "/" and 0.5 < largura < 0.6:
        return "ti"
    if fonte.endswith("Calibri") and texto in ("R", "#"):
        if 0.515 < largura < 0.535:
            return "fi"
        if 0.548 < largura < 0.558:
            return "tí" if texto == "R" else "ti"
    return texto


def _segmentos(pagina: Any) -> tuple[list[Traco], list[Traco], list[Traco]]:
    """Traços horizontais `(x0, x1, y)`, verticais `(y0, y1, x)` e bordas.

    As bordas são os lados horizontais das molduras: servem às tabelas, mas não
    riscam texto.
    """
    horizontais, verticais, bordas = [], [], []
    for desenho in pagina.get_drawings():
        for item in desenho["items"]:
            if item[0] == "l":
                (xa, ya), (xb, yb) = item[1], item[2]
            elif item[0] == "re":
                xa, ya, xb, yb = item[1]
            else:
                continue
            x0, x1 = sorted((xa, xb))
            y0, y1 = sorted((ya, yb))
            largura, altura = x1 - x0, y1 - y0
            fino = 2.5 if item[0] == "re" else 1.0
            if altura < fino and largura > altura:
                horizontais.append((x0, x1, (y0 + y1) / 2))
            elif largura < fino and altura > largura:
                verticais.append((y0, y1, (x0 + x1) / 2))
            elif item[0] == "re":
                # Moldura de célula: vale pelos quatro lados.
                bordas += [(x0, x1, y0), (x0, x1, y1)]
                verticais += [(y0, y1, x0), (y0, y1, x1)]
    return horizontais, verticais, bordas


def _riscos(caixa: Caixa, tracos: Sequence[Traco]) -> list[Traco]:
    """Traços que cortam o caractere à meia altura e em quase toda a largura.

    Nos atos conferidos, o risco fica entre 47% e 64% da altura. Sublinhado,
    molduras e o traço do ordinal vizinho ficam fora desses limites.
    """
    x0, y0, x1, y1 = caixa
    altura, minimo = y1 - y0, 0.7 * (x1 - x0)
    topo, fundo = y0 + 0.40 * altura, y0 + 0.66 * altura
    return [
        (a, b, y)
        for a, b, y in tracos
        if topo < y < fundo and min(b, x1) - max(a, x0) >= minimo
    ]


class _Visiveis:
    """Confere na imagem da página se um traço aparece de fato.

    Alguns PDFs trazem traços cobertos, recortados ou da cor do fundo. A página
    é desenhada uma vez, e só quando há traço a conferir.
    """

    _AMPLIACAO = 3

    def __init__(self, pagina: Any) -> None:
        self._pagina = pagina
        self._imagem: Any = None
        self._vistos: dict[Traco, bool] = {}

    def __call__(self, traco: Traco) -> bool:
        if traco not in self._vistos:
            self._vistos[traco] = self._conferir(traco)
        return self._vistos[traco]

    def _conferir(self, traco: Traco) -> bool:
        if self._imagem is None:
            escala = pymupdf.Matrix(self._AMPLIACAO, self._AMPLIACAO)
            self._imagem = self._pagina.get_pixmap(
                matrix=escala, colorspace=pymupdf.csGRAY, alpha=False
            )
        imagem = self._imagem
        x0, x1 = (round(x * self._AMPLIACAO) for x in traco[:2])
        x0, x1 = max(0, x0), min(imagem.width, x1)
        meio = round(traco[2] * self._AMPLIACAO)
        if x1 <= x0 or meio < 4 or meio + 12 >= imagem.height:
            return False
        pontos = imagem.samples_mv
        linhas = [
            bytes(pontos[y * imagem.stride + x0 : y * imagem.stride + x1])
            for y in range(meio - 4, meio + 13)
        ]
        limite = max(map(max, linhas)) - 25
        tinta = [sum(p < limite for p in x) / len(x) for x in linhas]
        # O texto sozinho deixa claros entre as letras; o risco, não. E a letra
        # riscada continua abaixo do traço, o que não ocorre no sublinhado.
        return max(tinta[:9]) >= 0.93 and max(tinta[7:]) >= 0.08


def _linhas_brutas(
    pagina: Any, tracos: Sequence[Traco]
) -> Iterable[tuple[bool, list[_Caractere]]]:
    """Linhas na ordem do arquivo, com a indicação de texto horizontal."""
    visivel = _Visiveis(pagina)
    numero = 0
    for bloco in pagina.get_text("rawdict", flags=_OPCOES)["blocks"]:
        for linha in bloco.get("lines", ()):
            horizontal = linha["dir"][0] > 0.99
            numero += 1
            y0, y1 = linha["bbox"][1], linha["bbox"][3]
            proximos = [t for t in tracos if y0 <= t[2] <= y1]
            caracteres = []
            corpo = max(t["size"] for t in linha["spans"])
            for trecho in linha["spans"]:
                no_alto = trecho["flags"] & _SOBRESCRITO and trecho["size"] < corpo - 1
                negrito = bool(trecho["flags"] & _NEGRITO)
                for c in trecho["chars"]:
                    texto = traduzir(c["c"], trecho["font"])
                    if not texto or not texto.isprintable():
                        continue
                    largura = (c["bbox"][2] - c["bbox"][0]) / (trecho["size"] or 1)
                    certo = corrigir_ligadura(texto, trecho["font"], largura)
                    if no_alto:
                        certo = certo.translate(_NO_ALTO)
                    risco = any(visivel(t) for t in _riscos(c["bbox"], proximos))
                    caracteres.append(
                        _Caractere(
                            texto=certo,
                            caixa=c["bbox"],
                            base=c["origin"][1],
                            riscado=risco,
                            negrito=negrito,
                            ganho=contar_letras(certo) - contar_letras(c["c"]),
                            de_pe=0 if horizontal else numero,
                            formula=_de_formula(c["c"], trecho["font"]),
                        )
                    )
            if caracteres:
                yield horizontal, caracteres


def _reunir(
    brutas: Iterable[tuple[bool, list[_Caractere]]],
) -> list[list[_Caractere]]:
    """Junta pedaços vizinhos da mesma linha visual.

    O DOU justifica o texto separando as palavras. A ordem do arquivo é
    mantida, para não misturar colunas.
    """
    linhas: list[list[_Caractere]] = []
    anterior_horizontal = False
    for horizontal, caracteres in brutas:
        if linhas and horizontal and anterior_horizontal:
            ultimo, primeiro = linhas[-1][-1], caracteres[0]
            mesma_base = abs(ultimo.base - primeiro.base) < _MESMA_LINHA
            if mesma_base and primeiro.caixa[0] >= ultimo.caixa[2] - _MESMA_LINHA:
                linhas[-1].extend(caracteres)
                continue
        linhas.append(list(caracteres))
        anterior_horizontal = horizontal
    return linhas


def _meio(c: _Caractere) -> tuple[float, float]:
    return (c.caixa[0] + c.caixa[2]) / 2, (c.caixa[1] + c.caixa[3]) / 2


def _sinal_da_fracao(
    linhas: Sequence[Sequence[_Caractere]], traco: Traco
) -> _Caractere | None:
    """O sinal de conta que vem antes da barra, ao lado ou no fim da linha de cima."""
    x0, _, y = traco
    ao_lado = [
        c
        for linha in linhas
        for c in linha
        if abs(_meio(c)[1] - y) < 7
        and -3 < x0 - c.caixa[2] < 12
        and not c.texto.isspace()
    ]
    if ao_lado:
        ultimo = max(ao_lado, key=lambda c: c.caixa[2])
        return ultimo if ultimo.texto in _ANTES_DA_BARRA else None
    for linha in linhas:
        fim = next((c for c in reversed(linha) if not c.texto.isspace()), None)
        if fim and fim.texto == "=" and 14 < y - fim.base < 32:
            return fim
    return None


def _com_fracoes(
    linhas: list[list[_Caractere]], tracos: Sequence[Traco]
) -> list[list[_Caractere]]:
    """Escreve `A = (B) / (C)` onde a página tem B sobre C com uma barra.

    Só vale para barra depois de um sinal de conta: as outras podem ser
    sublinhado.
    """
    for traco in tracos:
        x0, x1, y = traco
        if x1 - x0 < 15 or not (sinal := _sinal_da_fracao(linhas, traco)):
            continue
        partes: list[list[_Caractere]] = [[], []]
        for linha in linhas:
            for c in linha:
                if x0 - 3 < _meio(c)[0] < x1 + 6:
                    if y - 12 < c.base < y + 1:
                        partes[0].append(c)
                    elif y + 5.5 < c.base < y + 14:
                        partes[1].append(c)
        if not all(any(c.texto.isalnum() for c in p) for p in partes):
            continue
        na_barra = {id(c) for parte in partes for c in parte}
        if id(sinal) in na_barra:
            continue
        for parte in partes:
            while parte[0].texto.isspace():
                del parte[0]
            while parte[-1].texto.isspace():
                del parte[-1]
        acima, abaixo = partes
        formula = [
            replace(acima[0], texto=" (", riscado=False),
            *acima,
            replace(abaixo[0], texto=") / (", riscado=False),
            *abaixo,
            replace(abaixo[-1], texto=") ", riscado=False),
        ]
        novas = []
        # O que segue a fração na mesma altura, como em "X 360", vem com ela.
        depois = [
            c
            for linha in linhas
            for c in linha
            if id(c) not in na_barra
            and c.caixa[0] > x1
            and abs(c.base - sinal.base) < 2
        ]
        if abs(_meio(sinal)[1] - y) < 7:
            formula += depois
            na_barra |= {id(c) for c in depois}
        for linha in linhas:
            resto = [c for c in linha if id(c) not in na_barra]
            onde = next((i for i, c in enumerate(resto) if c is sinal), None)
            if onde is not None:
                resto[onde + 1 :] = [*formula, *resto[onde + 1 :]]
            novas.append(resto)
        linhas = [x for x in novas if x]
    return linhas


def _trechos(caracteres: Sequence[_Caractere]) -> tuple[Trecho, ...]:
    """Agrupa por risco; põe espaço onde há afastamento entre letras."""
    partes: list[tuple[str, bool]] = []
    anterior: _Caractere | None = None
    for c in caracteres:
        if anterior is not None and not anterior.texto.isspace():
            afastado = c.caixa[0] - anterior.caixa[2]
            altura = c.caixa[3] - c.caixa[1]
            if not c.texto.isspace() and afastado > 0.18 * altura:
                partes.append((" ", partes[-1][1]))
        # O espaço acompanha o texto anterior, para não partir o trecho. O
        # ordinal também: seu sublinhado cai à meia altura e parece risco.
        neutro = c.texto.isspace() or c.texto in "ºª°"
        risco = partes[-1][1] if neutro and partes else c.riscado
        partes.append((c.texto, risco))
        anterior = c
    # O hífen tem a altura do risco e se confunde com ele: segue os vizinhos.
    riscos = [risco for texto, risco in partes if texto not in _HIFENS]
    vistos = 0
    trechos: list[Trecho] = []
    for texto, risco in partes:
        if texto not in _HIFENS:
            vistos += 1
        elif riscos and all(riscos[max(0, vistos - 1) : vistos + 1]):
            risco = True
        if trechos and trechos[-1].riscado == risco:
            trechos[-1] = Trecho(trechos[-1].texto + texto, risco)
        else:
            trechos.append(Trecho(texto, risco))
    return tuple(trechos)


def _linha(caracteres: Sequence[_Caractere], numero: int) -> Linha:
    visiveis = [c for c in caracteres if not c.texto.isspace()]
    return Linha(
        trechos=_trechos(caracteres),
        x=visiveis[0].caixa[0],
        y=visiveis[0].base,
        pagina=numero,
        x1=visiveis[-1].caixa[2],
        negrito=all(c.negrito for c in visiveis),
    )


def _grade(pagina: Any) -> list[dict[str, Any]]:
    """Linhas que formam as tabelas, no formato que `find_tables` recebe.

    Ficam fora os fundos coloridos e os sublinhados: contados como bordas, eles
    partem as células. Sem linhas verticais desenhadas, devolve vazio.
    """
    em_pe: set[Traco] = set()
    deitadas: set[Traco] = set()
    for desenho in pagina.get_drawings():
        contorno = desenho["type"] != "f" and desenho["color"] != desenho["fill"]
        for item in desenho["items"]:
            if item[0] == "l":
                (xa, ya), (xb, yb) = item[1], item[2]
            elif item[0] == "re":
                xa, ya, xb, yb = item[1]
            else:
                continue
            x0, x1 = sorted((xa, xb))
            y0, y1 = sorted((ya, yb))
            if y1 - y0 < 2.5 and x1 - x0 > y1 - y0:
                deitadas.add((x0, x1, (y0 + y1) / 2))
            elif x1 - x0 < 2.5:
                em_pe.add((y0, y1, (x0 + x1) / 2))
            elif item[0] == "re" and contorno:
                deitadas |= {(x0, x1, y0), (x0, x1, y1)}
                em_pe |= {(y0, y1, x0), (y0, y1, x1)}
    if len({round(x) for _, _, x in em_pe}) < 3:
        return []
    bordas = [
        (x0, x1, y)
        for x0, x1, y in deitadas
        if any(x0 - 2.5 < x < x1 + 2.5 and a - 3 < y < b + 3 for a, b, x in em_pe)
    ]
    pontas = [((x0, y), (x1, y)) for x0, x1, y in bordas]
    pontas += [((x, y0), (x, y1)) for y0, y1, x in em_pe]
    return [
        {
            "type": "s",
            "rect": pymupdf.Rect(*a, *b),
            "items": [("l", pymupdf.Point(a), pymupdf.Point(b))],
            "closePath": False,
            "width": 1.0,
            "color": (0.0, 0.0, 0.0),
            "fill": None,
        }
        for a, b in sorted(pontas)
    ]


def _dentro(c: _Caractere, caixa: Caixa) -> bool:
    x, y = (c.caixa[0] + c.caixa[2]) / 2, (c.caixa[1] + c.caixa[3]) / 2
    return caixa[0] <= x <= caixa[2] and caixa[1] <= y <= caixa[3]


def _celula(caracteres: Sequence[_Caractere]) -> Celula:
    trechos: list[Trecho] = []
    brutas: list[tuple[bool, list[_Caractere]]] = []
    for c in caracteres:
        if c.de_pe and brutas and brutas[-1][1][-1].de_pe == c.de_pe:
            brutas[-1][1].append(c)
        else:
            brutas.append((not c.de_pe, [c]))
    for linha in _reunir(brutas):
        antes = "".join(t.texto for t in trechos).rstrip()
        partida = re.search(r"\w-$", antes) and linha[0].texto.islower()
        if partida:
            trechos[-1] = replace(trechos[-1], texto=trechos[-1].texto.rstrip())
        elif trechos:
            trechos.append(Trecho(" ", trechos[-1].riscado))
        trechos.extend(_trechos(linha))
    return tuple(trechos)


def _simples(celula: Celula) -> str:
    return "".join(t.texto for t in celula).strip()


def _acomodar(
    tabela: Any,
    ocupantes: list[list[list[_Caractere]]],
    sobras: Sequence[_Caractere],
) -> bool:
    """Põe na grade o texto de célula sem borda embaixo, no fim da página."""
    if not sobras:
        return True
    inteira = next((x.cells for x in tabela.rows if all(x.cells)), None)
    if inteira is None:
        return False
    destino: dict[int, int] = {}
    for c in sobras:
        x, y = _meio(c)
        coluna = next((j for j, a in enumerate(inteira) if a[0] <= x <= a[2]), None)
        if coluna is None:
            return False
        if coluna not in destino:
            faixas = [[a for a in linha.cells if a] for linha in tabela.rows]
            linha = next(
                (
                    i
                    for i, celulas in enumerate(faixas)
                    if min(a[1] for a in celulas) <= y <= max(a[3] for a in celulas)
                ),
                None,
            )
            if linha is None or ocupantes[linha][coluna]:
                return False
            destino[coluna] = linha
        ocupantes[destino[coluna]][coluna].append(c)
    return True


def _montar_tabela(
    tabela: Any, caracteres: Sequence[_Caractere], numero: int
) -> Linha | None:
    """Tabela com os mesmos caracteres do texto; None se não for segura."""
    ocupantes: list[list[list[_Caractere]]] = []
    sobras = [c for c in caracteres if not c.texto.isspace()]
    for linha in tabela.rows:
        dentro = [
            [c for c in caracteres if caixa and _dentro(c, caixa)]
            for caixa in linha.cells
        ]
        ocupantes.append(dentro)
        vistos = {id(c) for celula in dentro for c in celula}
        sobras = [c for c in sobras if id(c) not in vistos]
    if not _acomodar(tabela, ocupantes, sobras):
        return None
    visiveis = sum(not c.texto.isspace() for c in caracteres)
    usados = sum(
        not c.texto.isspace() for linha in ocupantes for celula in linha for c in celula
    )
    todas = [tuple(map(_celula, linha)) for linha in ocupantes]
    colunas = [
        j for j in range(tabela.col_count) if any(_simples(linha[j]) for linha in todas)
    ]
    linhas = [linha for linha in todas if any(map(_simples, linha))]
    # Listagem de XML não é tabela, mesmo com as cores de fundo do editor.
    primeiras = [_simples(linha[colunas[0]]) for linha in linhas] if colunas else []
    if sum(x.startswith("<") for x in primeiras) > len(primeiras) / 2:
        return None
    if len(linhas) < 2 or len(colunas) < 2 or usados != visiveis:
        return None
    x, y = tabela.bbox[0], tabela.bbox[1]
    return Linha((), x, y, numero, tabela.bbox[2], tabela=tuple(linhas))


def _pode_ter_tabela(horizontais: Sequence[Traco], verticais: Sequence[Traco]) -> bool:
    """Evita a busca de tabelas, que é lenta, em página sem grade."""
    return (
        len({round(t[2]) for t in horizontais}) >= 3
        and len({round(t[2]) for t in verticais}) >= 3
    )


def _endireitar(pagina: Any) -> None:
    """Deixa na horizontal a página deitada, para ler as linhas e as tabelas."""
    if pagina.rotation:
        pagina.remove_rotation()
    sentidos: Counter[tuple[int, int]] = Counter()
    for bloco in pagina.get_text("dict", flags=_OPCOES)["blocks"]:
        for linha in bloco.get("lines", ()):
            x, y = linha["dir"]
            letras = sum(contar_letras(t["text"]) for t in linha["spans"])
            sentidos[round(x), round(y)] += letras
    if not sentidos:
        return
    [(sentido, letras)] = sentidos.most_common(1)
    giro = {(0, -1): 90, (-1, 0): 180, (0, 1): 270}.get(sentido)
    if giro and letras > 0.8 * sentidos.total():
        pagina.set_rotation(giro)
        pagina.remove_rotation()


def _ler_pagina(pagina: Any, numero: int) -> Pagina:
    _endireitar(pagina)
    horizontais, verticais, bordas = _segmentos(pagina)
    linhas = _reunir(_linhas_brutas(pagina, horizontais))
    linhas = _com_fracoes(linhas, horizontais)
    linhas = [x for x in linhas if any(not c.texto.isspace() for c in x)]
    tabelas: list[tuple[Caixa, Linha]] = []
    if linhas and _pode_ter_tabela([*horizontais, *bordas], verticais):
        # Sem o modelo de leiaute, que é lento e varia com a posição na página.
        grade = _grade(pagina) or None
        for tabela in pagina.find_tables(use_layout=False, paths=grade).tables:
            caixa: Caixa = tuple(tabela.bbox)
            dentro = [c for linha in linhas for c in linha if _dentro(c, caixa)]
            montada = _montar_tabela(tabela, dentro, numero)
            if montada:
                tabelas.append((caixa, montada))

    saida: list[Linha] = []
    colocadas: set[int] = set()
    for caracteres in linhas:
        restantes = caracteres
        for i, (caixa, tabela) in enumerate(tabelas):
            fora = [c for c in restantes if not _dentro(c, caixa)]
            if len(fora) < len(restantes) and i not in colocadas:
                colocadas.add(i)
                saida.append(tabela)
            restantes = fora
        if any(not c.texto.isspace() for c in restantes):
            saida.append(_linha(restantes, numero))

    letras = contar_letras(pagina.get_text("text", flags=_OPCOES))
    # As ligaduras corrigidas mudam a conta: "/" não era letra e "ti" são duas.
    letras += sum(c.ganho for linha in linhas for c in linha)
    return Pagina(
        numero=numero,
        linhas=tuple(saida),
        sem_texto=_precisa_ocr(pagina, letras),
        letras=letras,
        altura=float(pagina.rect.height),
        formula=any(c.formula for linha in linhas for c in linha),
    )


def _precisa_ocr(pagina: Any, letras: int) -> bool:
    """Página com pouco texto e coberta por imagem, ou desenhada em traços."""
    if letras >= 200:
        return False
    area = abs(pagina.rect.get_area()) or 1.0
    coberta = sum(
        abs((pymupdf.Rect(i["bbox"]) & pagina.rect).get_area())
        for i in pagina.get_image_info()
    )
    if coberta / area > 0.4:
        return not letras or _escrita_na_imagem(pagina)
    return letras < 30 and (coberta / area > 0.02 or len(pagina.get_drawings()) > 100)


def _escrita_na_imagem(pagina: Any) -> bool:
    """Há tinta fora do texto? Distingue página digitalizada de capa colorida."""
    imagem = pagina.get_pixmap(colorspace=pymupdf.csGRAY, alpha=False)
    pontos = bytearray(imagem.samples)
    for x0, y0, x1, y1, *_ in pagina.get_text("words"):
        a, b = max(0, int(x0) - 1), min(imagem.width, int(x1) + 2)
        for y in range(max(0, int(y0) - 1), min(imagem.height, int(y1) + 2)):
            inicio = y * imagem.stride
            pontos[inicio + a : inicio + b] = b"\xff" * max(0, b - a)
    escuros = sum(p < 128 for p in pontos)
    return escuros / (len(pontos) or 1) > 0.012


def ler_pdf(caminho: Path) -> tuple[Pagina, ...]:
    """Lê todas as páginas do arquivo."""
    pymupdf.TOOLS.mupdf_display_errors(False)
    with pymupdf.open(caminho) as documento:
        return tuple(_ler_pagina(p, i) for i, p in enumerate(documento, start=1))
