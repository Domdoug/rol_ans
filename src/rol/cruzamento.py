"""Liga o Rol, os códigos TUSS, as diretrizes e as normas, e anota divergências."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from rol.diretrizes import Diretriz
from rol.normas import Norma
from rol.planilhas import LinhaAnexo, LinhaTuss
from rol.texto import chave, data_iso, rns, sem_sufixo_dut


@dataclass(frozen=True)
class Procedimento:
    id: int
    """Linha na planilha do Anexo I."""
    nome: str
    segmentos: tuple[str, ...]
    subgrupo: str
    grupo: str
    capitulo: str
    dut: int
    dut_nota: str
    rns: tuple[str, ...]
    vigencias: tuple[tuple[str, str], ...]
    """Texto da planilha e data ISO, vazia se o texto não for uma data."""


@dataclass
class Codigo:
    codigo: str
    termo: str
    situacao: str
    """ "rol", "regra" (SIM sem procedimento, só a base legal) ou "sem"."""
    base: str = ""
    ligacoes: list[tuple[int, tuple[str, ...]]] = field(default_factory=list)
    """Procedimento e segmentações daquela linha da correlação."""


@dataclass(frozen=True)
class Divergencia:
    tipo: str
    item: str
    detalhe: str
    procedimento: int = 0


@dataclass
class Rol:
    procedimentos: list[Procedimento]
    codigos: list[Codigo]
    diretrizes: list[Diretriz]
    normas: list[Norma]
    divergencias: list[Divergencia]


def _procedimento(x: LinhaAnexo) -> Procedimento:
    numero, _, nota = x.dut.partition("\n")
    achado = re.match(r"\d+", numero)
    return Procedimento(
        id=x.linha,
        nome=x.nome,
        segmentos=x.segmentos,
        subgrupo=x.subgrupo,
        grupo=x.grupo,
        capitulo=x.capitulo,
        dut=int(achado[0]) if achado else 0,
        dut_nota=" ".join(nota.replace("\n", " ").strip("()").split()),
        rns=tuple(rns(x.rn)),
        vigencias=tuple((v, data_iso(v)) for v in x.vigencia.splitlines()),
    )


class _Nomes:
    """Acha procedimentos pelo nome escrito na correlação TUSS."""

    def __init__(self, procedimentos: Sequence[Procedimento]) -> None:
        self.exatos: dict[str, list[Procedimento]] = defaultdict(list)
        self.sem_sufixo: dict[str, list[Procedimento]] = defaultdict(list)
        for p in procedimentos:
            self.exatos[chave(p.nome)].append(p)
            self.sem_sufixo[sem_sufixo_dut(chave(p.nome))].append(p)

    def achar(self, x: LinhaTuss) -> tuple[list[Procedimento], bool]:
        """Procedimentos e se o nome é idêntico."""
        nome = chave(x.procedimento)
        exato = nome in self.exatos
        achados = (
            self.exatos[nome]
            if exato
            else self.sem_sufixo.get(sem_sufixo_dut(nome), [])
        )
        # O mesmo nome existe em mais de um subgrupo: "Exérese de cisto".
        for campos in (("subgrupo", "grupo"), ("subgrupo",), ("grupo",)):
            if len(achados) < 2:
                break
            mesmos = [
                p
                for p in achados
                if all(chave(getattr(p, c)) == chave(getattr(x, c)) for c in campos)
            ]
            achados = mesmos or achados
        return achados, exato


def _ligar(
    linhas: Sequence[LinhaTuss], nomes: _Nomes, divergencias: list[Divergencia]
) -> tuple[list[Codigo], list[tuple[LinhaTuss, Procedimento]]]:
    codigos: dict[str, Codigo] = {}
    pares = []
    for x in linhas:
        c = codigos.setdefault(x.codigo, Codigo(x.codigo, x.termo, "sem"))
        achados, exato = nomes.achar(x) if x.procedimento else ([], True)
        for p in achados:
            if (p.id, x.segmentos) not in c.ligacoes:
                c.ligacoes.append((p.id, x.segmentos))
            pares.append((x, p))
        onde = f"TUSS {x.codigo} – {x.termo}"
        if achados and not exato:
            divergencias.append(
                Divergencia(
                    "Nome diferente nas duas planilhas",
                    achados[0].nome,
                    f"{onde}: na correlação, “{x.procedimento}”",
                    achados[0].id,
                )
            )
        if len(achados) > 1:
            divergencias.append(
                Divergencia(
                    "Ligação ambígua",
                    x.procedimento,
                    f"{onde}: serve a {len(achados)} procedimentos de mesmo nome",
                    achados[0].id,
                )
            )
        if achados and not x.correlacao:
            divergencias.append(
                Divergencia(
                    "Código marcado NÃO, mas com procedimento",
                    achados[0].nome,
                    f"{onde}: a correlação diz NÃO e, na mesma linha, traz o "
                    "procedimento. Aqui, o código aparece ligado a ele",
                    achados[0].id,
                )
            )
        if achados:
            c.situacao = "rol"
        elif x.correlacao and c.situacao == "sem":
            c.situacao = "regra"
            c.base = x.procedimento
    return sorted(codigos.values(), key=lambda c: c.codigo), pares


def _comparar(
    pares: Sequence[tuple[LinhaTuss, Procedimento]],
    originais: Mapping[int, LinhaAnexo],
    divergencias: list[Divergencia],
) -> None:
    vistas = set()

    def anotar(tipo: str, x: LinhaTuss, p: Procedimento, a: str, b: str) -> None:
        if (tipo, x.codigo, p.id) not in vistas:
            vistas.add((tipo, x.codigo, p.id))
            texto = f"TUSS {x.codigo}: Anexo I, {a or 'vazio'}; TUSS, {b or 'vazio'}"
            divergencias.append(Divergencia(tipo, p.nome, texto, p.id))

    for x, p in pares:
        numero = re.match(r"\d+", x.dut)
        if (int(numero[0]) if numero else 0) != p.dut:
            anotar("DUT diferente", x, p, str(p.dut or ""), x.dut)
        rol = [s for s in p.segmentos if s != "REF"]
        extras = [s for s in x.segmentos if s not in rol]
        faltam = [s for s in rol if s not in x.segmentos]
        # Um código pode valer só para parte das segmentações; o contrário, não.
        if extras or "PAC" in faltam:
            a, b = "/".join(rol), "/".join(x.segmentos)
            anotar("Segmentação diferente", x, p, a, b)
        ultimas = (p.rns[-1:], tuple(rns(x.rn)[-1:]))
        if ultimas[0] != ultimas[1]:
            anotar("RN diferente", x, p, " e ".join(p.rns), " e ".join(rns(x.rn)))
        if chave(originais[p.id].vigencia) != chave(x.vigencia):
            a = originais[p.id].vigencia.replace("\n", " e ")
            anotar("Vigência diferente", x, p, a, x.vigencia.replace("\n", " e "))
        for campo in ("capitulo", "grupo", "subgrupo"):
            a, b = getattr(p, campo), getattr(x, campo)
            if chave(a) != chave(b):
                anotar("Classificação diferente", x, p, a, b)
                break


def _conferir_anexo(
    linhas: Sequence[LinhaAnexo],
    procedimentos: Sequence[Procedimento],
    por_numero: Mapping[int, Norma],
    diretrizes: Mapping[int, Diretriz],
    divergencias: list[Divergencia],
) -> None:
    for x, p in zip(linhas, procedimentos, strict=True):

        def anotar(tipo: str, detalhe: str, p: Procedimento = p) -> None:
            divergencias.append(Divergencia(tipo, p.nome, detalhe, p.id))

        # Só o começo: a planilha também escreve "UTILZAÇÃO".
        fala = "com diretriz de util" in chave(p.nome)
        if fala and not p.dut:
            anotar("DUT no nome, sem número", "O nome cita diretriz; a coluna, não")
        if p.dut and not fala:
            anotar("DUT sem menção no nome", f"A coluna traz a DUT {p.dut}")
        if p.dut and (p.dut not in diretrizes or diretrizes[p.dut].excluida):
            anotar("DUT inexistente ou excluída", f"DUT {p.dut}")
        if x.trocas:
            anotar("Sigla na coluna errada", f"Anexo I: {x.trocas}")
        for rn in p.rns:
            norma = por_numero.get(int(rn[:3]))
            if norma and norma.rotulo != rn:
                anotar("Ano da RN diferente", f"{rn}; no portal, {norma.rotulo}")
        if p.rns and not p.vigencias:
            anotar("RN sem vigência", f"RN {' e '.join(p.rns)}")
        for texto, iso in p.vigencias:
            if not iso:
                anotar("Vigência mal escrita", f"“{texto}”")
        # Uma data só, com várias RNs, é a da mais recente.
        citadas = p.rns if len(p.rns) == len(p.vigencias) else p.rns[-1:]
        if len(citadas) == len(p.vigencias):
            for rn, (texto, iso) in zip(citadas, p.vigencias, strict=True):
                norma = por_numero.get(int(rn[:3]))
                if norma and iso and norma.vigencia and iso != norma.vigencia:
                    anotar(
                        "Vigência diferente da norma",
                        f"RN {rn}: planilha, {texto}; portal, {_br(norma.vigencia)}",
                    )


def _br(iso: str) -> str:
    return "/".join(reversed(iso.split("-")))


def _conferir_sumario(
    sumario: Mapping[str, str],
    por_numero: Mapping[int, Norma],
    divergencias: list[Divergencia],
) -> None:
    for rn, vigencia in sumario.items():
        norma = por_numero.get(int(rn[:3]))
        if norma is None:
            continue
        if norma.rotulo != rn:
            divergencias.append(
                Divergencia(
                    "Ano da RN diferente",
                    f"RN {rn}",
                    f"Sumário do Anexo I; no portal, {norma.rotulo}",
                )
            )
        if vigencia and norma.vigencia and vigencia != norma.vigencia:
            divergencias.append(
                Divergencia(
                    "Vigência diferente da norma",
                    f"RN {rn}",
                    f"Sumário do Anexo I, {_br(vigencia)}; "
                    f"portal, {_br(norma.vigencia)}",
                )
            )


def cruzar(
    anexo: Sequence[LinhaAnexo],
    tuss: Sequence[LinhaTuss],
    diretrizes: list[Diretriz],
    normas: list[Norma],
    sumario: Mapping[str, str],
) -> Rol:
    divergencias: list[Divergencia] = []
    procedimentos = [_procedimento(x) for x in anexo]
    por_numero = {n.numero: n for n in normas}
    por_dut = {d.numero: d for d in diretrizes}
    codigos, pares = _ligar(tuss, _Nomes(procedimentos), divergencias)
    _comparar(pares, {x.linha: x for x in anexo}, divergencias)
    _conferir_anexo(anexo, procedimentos, por_numero, por_dut, divergencias)
    _conferir_sumario(sumario, por_numero, divergencias)
    for x in tuss:
        if x.trocas:
            divergencias.append(
                Divergencia(
                    "Sigla na coluna errada",
                    x.procedimento,
                    f"TUSS {x.codigo}: {x.trocas}",
                )
            )
    ligados = {p.id for _, p in pares}
    usadas = {p.dut for p in procedimentos}
    for p in procedimentos:
        if p.id not in ligados:
            divergencias.append(
                Divergencia(
                    "Procedimento sem código TUSS",
                    p.nome,
                    "Nenhuma linha da correlação traz este nome neste subgrupo",
                    p.id,
                )
            )
    for d in diretrizes:
        if not d.excluida and d.numero not in usadas:
            divergencias.append(
                Divergencia(
                    "Diretriz sem procedimento",
                    f"DUT {d.numero} – {d.titulo}",
                    "Nenhum procedimento do Anexo I cita este número",
                )
            )
    divergencias.sort(key=lambda d: (d.tipo, d.item, d.detalhe))
    return Rol(procedimentos, codigos, diretrizes, normas, divergencias)
