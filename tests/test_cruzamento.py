from dataclasses import replace

from rol.cruzamento import Rol, cruzar
from rol.diretrizes import Diretriz
from rol.normas import Norma
from rol.planilhas import LinhaAnexo, LinhaTuss

ANEXO = LinhaAnexo(
    6, "EXÉRESE DE CISTO", "", "", "", ("AMB", "HCO"), "FACE", "CABEÇA", "CIRURGIA"
)
TUSS = LinhaTuss(
    9, "30101010", "Cisto", True, "EXÉRESE DE CISTO", "", "", ("AMB", "HCO"), "",
    "FACE", "CABEÇA", "CIRURGIA",
)  # fmt: skip
RN = Norma(604, 2024, "2024-05-06", "2024-05-07", "vigente", "", "", "")


def rodar(
    anexo: list[LinhaAnexo], tuss: list[LinhaTuss], dut: list[Diretriz] | None = None
) -> tuple[Rol, set[str]]:
    rol = cruzar(anexo, tuss, dut or [], [RN], {})
    return rol, {d.tipo for d in rol.divergencias}


def test_iguais_nao_divergem() -> None:
    rol, tipos = rodar([ANEXO], [TUSS])
    assert rol.codigos[0].situacao == "rol"
    assert rol.codigos[0].ligacoes == [(6, ("AMB", "HCO"))]
    assert not tipos


def test_nome_repetido_usa_o_subgrupo() -> None:
    outro = replace(ANEXO, linha=7, subgrupo="EPIDÍDIMO")
    rol, tipos = rodar([ANEXO, outro], [replace(TUSS, subgrupo="EPIDÍDIMO")])
    assert [i for i, _ in rol.codigos[0].ligacoes] == [7]
    assert tipos == {"Procedimento sem código TUSS"}


def test_regra_geral_e_sem_correlacao() -> None:
    regra = replace(TUSS, procedimento="RN nº 465/2021, Art. 8º")
    sem = replace(TUSS, codigo="99999999", procedimento="", correlacao=False)
    rol, _ = rodar([ANEXO], [regra, sem])
    assert [c.situacao for c in rol.codigos] == ["regra", "sem"]
    assert rol.codigos[0].base == "RN nº 465/2021, Art. 8º"


def test_sufixo_de_diretriz_nao_impede_a_ligacao() -> None:
    com = replace(
        ANEXO, nome="EXÉRESE DE CISTO (COM DIRETRIZ DE UTILIZAÇÃO)", dut="1\n(RN1)"
    )
    rol, tipos = rodar([com], [replace(TUSS, dut="1")], [Diretriz(1, "X", "", False)])
    assert rol.procedimentos[0].dut == 1
    assert tipos == {"Nome diferente nas duas planilhas"}


def test_divergencias() -> None:
    ruim = replace(ANEXO, rn="604/2023", vigencia="07/052024", dut="9")
    tuss = replace(TUSS, segmentos=("AMB", "HCO", "PAC"), correlacao=False)
    _, tipos = rodar([ruim], [tuss])
    assert tipos >= {
        "Ano da RN diferente",
        "Código marcado NÃO, mas com procedimento",
        "DUT diferente",
        "DUT inexistente ou excluída",
        "DUT sem menção no nome",
        "RN diferente",
        "Segmentação diferente",
        "Vigência mal escrita",
    }
