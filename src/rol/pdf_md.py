"""Conversão do Anexo II, em PDF, para Markdown."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from itertools import pairwise
from statistics import median

from rol.pdf import Celula, Linha, Pagina, Trecho, contar_letras

type Fileira = tuple[Celula, ...]

APROVEITAMENTO_MINIMO = 0.98

_ROMANO = r"[IVXLC]+(?:-[A-Z])?"
ARTIGO = re.compile(r"Art\.?\s*\d+(?:\.\d{3})*(?:\s?[ºo°]\b|°)?(?:\s?-\s?[A-Z]\b)?\.?")
TITULO = re.compile(
    rf"(?:TÍTULO|CAPÍTULO|LIVRO|ANEXO)(?:\s+(?:{_ROMANO}|ÚNICO|ÚNICA))?"
)
SECAO = re.compile(rf"(?:Subseção|SUBSEÇÃO|Seção|SEÇÃO)\s+(?:{_ROMANO}|Única|ÚNICA)")
# Só iniciam parágrafo quando a linha anterior termina uma frase ou item.
_ITEM = re.compile(
    rf"(?:§\s*\d|Parágrafo único|{_ROMANO}\s*[-–—]|[a-z]{{1,2}}\)|\d{{1,3}}(?:\.\d+)*[.)]\s"
    r"|\d{1,2}(?:\.\d{1,2})+\s+[A-ZÀ-Ú(]|(?:[a-z]|[ivx]{2,4})\.\s|[A-Z]\w*:\s)"
)
# Item de tabela de procedimentos, como "01 01 001 ACUPUNTURA".
_CODIGO = re.compile(r"\d(?:[ .-]?\d){6,9}\s+[A-ZÀ-Ú(]")
_MARCACAO = re.compile(r"</?[A-Za-z][\w:.-]*(?=[\s/>]|$)|<\?xml|<!--")
_FIM = re.compile(r"(?:[.;:!?)\]”\"]|;\s*(?:e|ou|e/ou))\s*$")
# Pontilhado de sumário. O traço de lacuna a preencher só conta antes do número.
_SUMARIO = re.compile(r"\s*(?:(?:\.\s?){6,}|\.{5,}|_{6,}(?=\s*\d+$))\s*")
_NO_SUMARIO = re.compile(r"(?:(?:\.\s?){6,}|_{6,})\s*(?:\d+|[ivxl]+)$")
_LIGA = re.compile(r"(?:,|\b(?:[dn][aeo]s?|e|ou|a|o|as|os|em|por|para|com|que))$")
_DOU = re.compile(
    r"Publicado em:\s*(?P<data>[\d/]+)\s*\|\s*Edição:\s*(?P<edicao>[^|]+?)\s*"
    r"\|\s*Seção:\s*(?P<secao>[^|]+?)\s*\|\s*Página:\s*(?P<pagina>\S+)"
)
_LINHAS_DO_ORGAO = 2
_INICIO_DO_ATO = re.compile(
    r"(?:PORTARIA|RESOLUÇÃO|INSTRUÇÃO|DECRETO|LEI|DELIBERAÇÃO|RECOMENDAÇÃO|DESPACHO"
    r"|EDITAL|ATO|RETIFICAÇÃO|ANEXO)\b|Art\."
)
_MARCA_DOU = re.compile(r"<!ID\d+-\d+>\s*")
_SEMPRE_FORA = re.compile(
    r"DIÁRIO OFICIAL DA UNIÃO$|BAIXAR$"
    r"|Este conteúdo não substitui o publicado na versão certificada\.?$"
)
_FORA_NA_MARGEM = re.compile(
    r"\d{1,4}$|\d+\s*/\s*\d+$|(?:Página|Pág\.?)\s*\d+(?:\s*(?:de|/)\s*\d+)?$"
    r"|\d\d/\d\d/\d{2,4},? \d\d:\d\d|https?://\S+(?:\s+\d+/\d+)?$"
    r"|.*- DOU - Imprensa Nacional$|.*\bSEI \S+ / pg\. \d+$"
)


@dataclass(frozen=True)
class Conversao:
    """Resultado da leitura de um PDF."""

    markdown: str
    publicacao: str
    aproveitamento: float
    paginas_sem_texto: tuple[int, ...]
    paginas_com_formula: tuple[int, ...] = ()


@dataclass
class _Bloco:
    """Parágrafo em montagem ou tabela."""

    trechos: list[Trecho] = field(default_factory=list)
    negrito: bool = False
    tabela: list[Fileira] = field(default_factory=list)
    literal: str = ""
    codigo: bool = False
    # Letras do cabeçalho que a tabela repete a cada página.
    repetidas: int = 0


def _simples(trechos: Sequence[Trecho]) -> str:
    return " ".join("".join(t.texto for t in trechos).split())


def _sem_marca(linha: Linha) -> Linha:
    """Retira a marca interna do DOU antigo, como `<!ID61868-0>`."""
    if linha.tabela or "<!ID" not in _simples(linha.trechos):
        return linha
    trechos = tuple(
        Trecho(_MARCA_DOU.sub("", t.texto), t.riscado) for t in linha.trechos
    )
    return replace(linha, trechos=trechos)


def _letras(linha: Linha) -> int:
    celulas = [linha.trechos, *(c for r in linha.tabela for c in r)]
    return sum(contar_letras(t.texto) for c in celulas for t in c)


# --- Cabeçalhos e rodapés ---------------------------------------------------


def _na_margem(linha: Linha, pagina: Pagina, faixa: float = 0.08) -> bool:
    return not linha.tabela and not faixa < linha.y / pagina.altura < 1 - faixa


def _chave(linha: Linha, pagina: Pagina) -> str:
    """O que identifica um cabeçalho ou rodapé nas várias páginas.

    Na beira da folha os números variam, como o da página. Um pouco mais para
    dentro só vale texto idêntico, para não levar um dispositivo da norma.
    """
    texto = _simples(linha.trechos)
    if _na_margem(linha, pagina):
        return re.sub(r"\d+", "9", texto)
    return texto if _na_margem(linha, pagina, 0.12) else ""


def _repetidos(paginas: Sequence[Pagina]) -> set[str]:
    """Textos de margem presentes em metade das páginas, sem os números."""
    contagem = Counter(
        chave
        for p in paginas
        for chave in {_chave(x, p) for x in p.linhas}
        if len(chave) > 4
    )
    minimo = max(3, len(paginas) / 2)
    return {chave for chave, n in contagem.items() if n >= minimo}


def _limpar(paginas: Sequence[Pagina]) -> tuple[list[Linha], str, int]:
    """Linhas do ato, dados de publicação e letras retiradas por regra."""
    repetidos = _repetidos(paginas)
    linhas: list[Linha] = []
    legendas: set[str] = set()
    publicacao, retiradas = "", 0
    for pagina in paginas:
        orgao: float | None = None
        extras = 0
        for linha in pagina.linhas:
            limpa = _sem_marca(linha)
            retiradas += _letras(linha) - _letras(limpa)
            linha = limpa
            texto = _simples(linha.trechos)
            if not texto and not linha.tabela:
                continue
            if orgao is not None:
                # O nome do órgão pode ocupar mais de uma linha.
                extras += 1
                continua = (
                    extras <= _LINHAS_DO_ORGAO
                    and not linha.tabela
                    and not linha.negrito
                    and 0 < linha.y - orgao < 22
                    and not _INICIO_DO_ATO.match(texto)
                )
                orgao = linha.y if continua else None
            dou = _DOU.search(texto)
            if dou:
                publicacao = publicacao or (
                    f"DOU de {dou['data']}, edição {dou['edicao']}, "
                    f"seção {dou['secao']}, p. {dou['pagina']}"
                )
            elif publicacao and texto.startswith("Órgão:"):
                orgao = linha.y
            margem = _na_margem(linha, pagina)
            chave = _chave(linha, pagina)
            repetido = chave in repetidos
            if repetido and ":" in texto and chave not in legendas:
                # Legenda de tabela no rodapé: fica a da primeira página.
                legendas.add(chave)
                repetido = False
            if not linha.tabela and (
                dou
                or orgao is not None
                or _SEMPRE_FORA.match(texto)
                or (margem and _FORA_NA_MARGEM.match(texto))
                or repetido
            ):
                retiradas += _letras(linha)
                continue
            linhas.append(linha)
    return linhas, publicacao, retiradas


# --- Parágrafos -------------------------------------------------------------


def _entrelinha(linhas: Sequence[Linha]) -> float:
    """Distância usual entre linhas do mesmo parágrafo."""
    distancias = [
        round(b.y - a.y, 1)
        for a, b in pairwise(linhas)
        if a.pagina == b.pagina and 4 < b.y - a.y < 40
    ]
    return median(distancias) if distancias else 14.0


def e_titulo(texto: str) -> bool:
    achado = TITULO.match(texto) or SECAO.match(texto)
    if not achado or _SUMARIO.search(texto):
        return False
    resto = texto[achado.end() :]
    return not resto.strip() or bool(re.match(r"\s*[-–—:]\s*\S", resto))


def _quebrou_antes(linha: Linha, anterior: Linha, direita: float) -> bool:
    """A palavra seguinte cabia na linha de cima: a quebra é do original.

    Ocorre em endereços e assinaturas, que não terminam em ponto. `direita` é o
    fim das linhas com o mesmo recuo.
    """
    texto, antes = _simples(linha.trechos), _simples(anterior.trechos)
    if not texto[:1].isupper() or _LIGA.search(antes):
        return False
    if linha.pagina != anterior.pagina or abs(linha.x - anterior.x) > 3:
        return False
    palavra = len(texto.split()[0]) / len(texto) * (linha.x1 - linha.x)
    return anterior.x1 + palavra + 25 < direita


def _inicia(linha: Linha, anterior: Linha, entrelinha: float, direita: float) -> bool:
    """A linha começa um novo parágrafo?"""
    texto, antes = _simples(linha.trechos), _simples(anterior.trechos)
    sem_aspas = texto.lstrip("\"“'")
    if ARTIGO.match(sem_aspas) or e_titulo(texto) or e_titulo(antes):
        return True
    if _CODIGO.match(texto):
        return True
    if _NO_SUMARIO.search(texto) or _NO_SUMARIO.search(antes):
        return True
    fim = bool(_FIM.search(antes))
    if fim and _ITEM.match(sem_aspas):
        return True
    if fim and linha.trechos[0].riscado != anterior.trechos[-1].riscado:
        return True
    if fim and anterior.x1 < anterior.x + 0.85 * (direita - anterior.x):
        # A frase acabou antes da margem: era o fim do parágrafo.
        return not texto[:1].islower()
    # Lista em que toda linha começa igual, como "RN nº 473/2021, vigente a partir".
    inicio, inicio_antes = texto.split()[:2], antes.split()[:2]
    if inicio == inicio_antes and len(inicio) == 2 and inicio[0].isupper():
        return True
    comeca = texto[:1].isupper() or bool(_ITEM.match(texto))
    if antes.isupper() and _letras(anterior) > 9 and comeca and not texto.isupper():
        return True
    if anterior.negrito and not linha.negrito and re.match(r"\d", antes):
        return texto[:1].isupper()
    if linha.pagina != anterior.pagina or linha.y < anterior.y:
        return fim and not texto[:1].islower()
    if linha.negrito != anterior.negrito and fim:
        return True
    meio_de_frase = not fim and texto[:1].islower() and not _ITEM.match(texto)
    return linha.y - anterior.y > (2.2 if meio_de_frase else 1.25) * entrelinha


def _em_codigo(linhas: Sequence[Linha]) -> set[int]:
    """Posições das linhas de XML, que ficam como no original.

    Uma etiqueta pode ocupar várias linhas, então valem também as poucas linhas
    entre duas etiquetas.
    """
    marcas = [
        i
        for i, x in enumerate(linhas)
        if not x.tabela
        and not any(t.riscado for t in x.trechos)
        and _MARCACAO.match(_simples(x.trechos))
    ]
    if len(marcas) < 5:
        return set()
    codigo = set(marcas)
    for a, b in pairwise(marcas):
        meio = range(a + 1, b)
        if len(meio) <= 4 and not any(
            linhas[i].tabela or linhas[i].negrito for i in meio
        ):
            codigo.update(meio)
    return codigo


def _bloco_de_codigo(linhas: Sequence[Linha]) -> _Bloco:
    saida: list[str] = []
    for linha in linhas:
        texto = "".join(t.texto for t in linha.trechos)
        if saida and saida[-1].count("<") > saida[-1].count(">"):
            # A linha foi partida pela margem no meio da etiqueta.
            saida[-1] += texto
        else:
            saida.append(texto)
    corpo = "\n".join(x.rstrip() for x in saida)
    return _Bloco(literal=f"```xml\n{corpo}\n```", codigo=True)


def _direita(linhas: Sequence[Linha], x: float) -> float:
    return max((y.x1 for y in linhas if abs(y.x - x) < 3), default=0.0)


def _palavras(linhas: Sequence[Linha]) -> set[str]:
    return {p.lower() for x in linhas for p in re.findall(r"\w+", _simples(x.trechos))}


def _emendar(bloco: _Bloco, linha: Linha, palavras: set[str]) -> None:
    """Acrescenta a linha ao parágrafo, resolvendo o hífen do fim."""
    ultimo = bloco.trechos[-1]
    antes, depois = ultimo.texto.rstrip(), linha.trechos[0].texto.lstrip()
    ligacao = " "
    partida = re.search(r"(\w+)-$", antes)
    seguinte = re.match(r"\w+", depois)
    if partida and seguinte and seguinte[0].islower():
        ligacao = ""
        if (partida[1] + seguinte[0]).lower() in palavras:
            antes = antes[:-1]
    bloco.trechos[-1] = Trecho(antes + ligacao, ultimo.riscado)
    bloco.trechos.append(Trecho(depois, linha.trechos[0].riscado))
    bloco.trechos.extend(linha.trechos[1:])


def _continuar(tabela: list[Fileira], seguinte: Sequence[Fileira]) -> int:
    """Emenda a tabela com a da página seguinte, sem repetir o cabeçalho.

    Devolve quantas letras o cabeçalho repetido tinha.
    """

    def textos(fileira: Fileira) -> list[str]:
        return [_simples(c) for c in fileira]

    repetidas = 0
    if textos(tabela[0]) == textos(seguinte[0]):
        repetidas = sum(map(contar_letras, textos(seguinte[0])))
        seguinte = seguinte[1:]
    if seguinte:
        cheias = [j for j, x in enumerate(textos(seguinte[0])) if x]
        # Célula partida pela quebra de página.
        if len(cheias) == 1 and textos(seguinte[0])[cheias[0]][0].islower():
            j, ultima = cheias[0], tabela[-1]
            emendada = (*ultima[j], Trecho(" ", False), *seguinte[0][j])
            tabela[-1] = (*ultima[:j], emendada, *ultima[j + 1 :])
            seguinte = seguinte[1:]
    tabela.extend(seguinte)
    return repetidas


def _blocos(linhas: Sequence[Linha], avisos: dict[int, _Bloco]) -> list[_Bloco]:
    blocos: list[_Bloco] = []
    palavras = _palavras(linhas)
    por_pagina: dict[int, list[Linha]] = {}
    for linha in linhas:
        por_pagina.setdefault(linha.pagina, []).append(linha)
    margens = {
        n: max((x.x1 for x in grupo if not x.tabela), default=0.0)
        for n, grupo in por_pagina.items()
    }
    codigo = {id(linhas[i]) for i in _em_codigo(linhas)}
    xml: list[Linha] = []
    anterior: Linha | None = None
    for numero in sorted({*por_pagina, *avisos}):
        da_pagina = por_pagina.get(numero, [])
        if numero in avisos:
            blocos.append(avisos[numero])
            anterior = None
        corridas = [x for x in da_pagina if not x.tabela]
        entrelinha = _entrelinha(corridas)
        for linha in da_pagina:
            if id(linha) in codigo:
                xml.append(linha)
                anterior = None
                continue
            if xml:
                blocos.append(_bloco_de_codigo(xml))
                xml = []
            if linha.tabela:
                anterior_tabela = blocos[-1].tabela if blocos else []
                if anterior_tabela and len(anterior_tabela[0]) == len(linha.tabela[0]):
                    blocos[-1].repetidas += _continuar(anterior_tabela, linha.tabela)
                else:
                    blocos.append(_Bloco(tabela=list(linha.tabela)))
                anterior = None
            elif (
                anterior is None
                or _inicia(linha, anterior, entrelinha, margens[anterior.pagina])
                or _quebrou_antes(linha, anterior, _direita(corridas, linha.x))
            ):
                blocos.append(_Bloco(list(linha.trechos), linha.negrito))
                anterior = linha
            else:
                _emendar(blocos[-1], linha, palavras)
                blocos[-1].negrito = blocos[-1].negrito and linha.negrito
                anterior = linha
    if xml:
        blocos.append(_bloco_de_codigo(xml))
    return blocos


# --- Markdown ---------------------------------------------------------------


def escapar(texto: str) -> str:
    """Impede que caracteres do original virem formatação."""
    return re.sub(r"([\\`*_~|<]|\](?=\())", r"\\\1", texto)


def marcar(trechos: Sequence[Trecho]) -> str:
    """Texto com `~~` na redação antiga."""
    unidos: list[Trecho] = []
    for t in trechos:
        if unidos and (unidos[-1].riscado == t.riscado or not t.texto.strip()):
            unidos[-1] = Trecho(unidos[-1].texto + t.texto, unidos[-1].riscado)
        else:
            unidos.append(t)
    saida = ""
    for i, t in enumerate(unidos):
        texto = " ".join(t.texto.split())
        if not texto:
            continue
        encostado = not (
            t.texto[:1].isspace() or (i and unidos[i - 1].texto[-1:].isspace())
        )
        marcado = f"~~{escapar(texto)}~~" if t.riscado else escapar(texto)
        # Depois de pontuação, `~~` só fecha se houver espaço em seguida.
        antes = unidos[i - 1].texto.rstrip()[-1:] if i else ""
        colado = encostado and (antes.isalnum() or not texto[0].isalnum())
        saida += marcado if not saida or colado else f" {marcado}"
    return saida


def _tabela(linhas: Sequence[Sequence[Celula]]) -> str:
    colunas = [
        j for j in range(len(linhas[0])) if any(_simples(linha[j]) for linha in linhas)
    ]
    linhas = [[linha[j] for j in colunas] for linha in linhas]
    prontas = ["| " + " | ".join(marcar(c) for c in r) + " |" for r in linhas]
    prontas.insert(1, "|" + " --- |" * len(linhas[0]))
    return "\n".join(re.sub(r"\|  (?=\|)", "| ", x) for x in prontas)


def _paragrafo(bloco: _Bloco) -> str:
    texto = marcar(bloco.trechos)
    puro = _simples(bloco.trechos)
    if any(t.riscado and t.texto.strip() for t in bloco.trechos):
        return re.sub(r"\s*(?:(?:\.\s?){6,}|\.{5,})\s*", " … ", texto).strip()
    if _SUMARIO.search(puro):
        return escapar(_SUMARIO.sub(" … ", puro).strip())
    if e_titulo(puro):
        return f"{'##' if TITULO.match(puro) else '###'} {texto}"
    artigo = ARTIGO.match(puro)
    if artigo:
        rotulo = artigo[0].strip()
        return f"**{escapar(rotulo)}**{texto[len(escapar(rotulo)) :]}"
    texto = re.sub(r"^(#|[-+>](?=\s))", r"\\\1", texto)
    texto = re.sub(r"^(\d+)([.)])(?=\s)", r"\1\\\2", texto)
    if bloco.negrito and len(puro) <= 200:
        return f"**{texto}**"
    return texto


def _nome_de_titulo(anterior: _Bloco, bloco: _Bloco) -> bool:
    """O parágrafo dá nome ao título da linha de cima?"""
    if anterior.tabela or anterior.literal or bloco.tabela or bloco.literal:
        return False
    puro = _simples(bloco.trechos)
    titulo = _simples(anterior.trechos)
    if any(t.riscado for t in (*anterior.trechos, *bloco.trechos)):
        return False
    so_rotulo = TITULO.fullmatch(titulo) or SECAO.fullmatch(titulo)
    return bool(
        so_rotulo
        and len(puro) <= 200
        and not _FIM.search(puro)
        and not ARTIGO.match(puro)
        and not _ITEM.match(puro)
        and not e_titulo(puro)
        and not _SUMARIO.search(puro)
    )


def montar_corpo(paginas: Sequence[Pagina]) -> Conversao:
    """Texto do documento em Markdown."""
    vazias = tuple(p.numero for p in paginas if p.sem_texto)
    avisos = {n: _Bloco(literal=f"> Página {n} sem texto: é imagem.") for n in vazias}
    linhas, publicacao, conservadas = _limpar(paginas)

    partes: list[str] = []
    blocos = _blocos(linhas, avisos)
    for i, bloco in enumerate(blocos):
        if bloco.literal:
            partes.append(bloco.literal)
            if bloco.codigo:
                conservadas += contar_letras(bloco.literal) - len("xml")
        elif bloco.tabela:
            partes.append(_tabela(bloco.tabela))
            conservadas += contar_letras(partes[-1]) + bloco.repetidas
        else:
            texto = _paragrafo(bloco)
            conservadas += contar_letras(texto)
            if partes and _nome_de_titulo(blocos[i - 1], bloco):
                nome = marcar(bloco.trechos)
                partes[-1] += f" – {nome}"
            else:
                partes.append(texto)
    total = sum(p.letras for p in paginas)
    return Conversao(
        markdown="\n\n".join(p for p in partes if p) + "\n",
        publicacao=publicacao,
        aproveitamento=conservadas / total if total else 1.0,
        paginas_sem_texto=vazias,
        paginas_com_formula=tuple(p.numero for p in paginas if p.formula),
    )
