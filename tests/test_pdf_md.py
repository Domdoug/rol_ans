"""Do PDF ao Markdown."""

import re
from pathlib import Path

import pytest

from fabrica_pdf import Folha
from rol.pdf import ler_pdf
from rol.pdf_md import Conversao, montar_corpo


def _converter(folha: Folha, pasta: Path) -> Conversao:
    return montar_corpo(ler_pdf(folha.salvar(pasta / "x.pdf")))


def _riscado(md: str) -> str:
    return " ".join(re.findall(r"~~(.+?)~~", md))


def test_paragrafo_justificado_e_reunido(tmp_path: Path) -> None:
    folha = Folha()
    folha.linhas(100, "Estabelece normas da Superintendência Nacional de")
    for x, palavra in ((60, "Previdência"), (150, "Complementar,"), (260, "bem")):
        folha.texto(x, 114, palavra)
    folha.linhas(128, "como normas complementares.")
    assert _converter(folha, tmp_path).markdown == (
        "Estabelece normas da Superintendência Nacional de Previdência "
        "Complementar, bem como normas complementares.\n"
    )


def test_dispositivos_iniciam_paragrafo(tmp_path: Path) -> None:
    folha = Folha()
    folha.linhas(
        100,
        "TÍTULO I",
        "CAPÍTULO II",
        "DAS REGRAS GERAIS",
        "Seção III",
        "Dos limites",
        "Art. 1º Esta norma trata do disposto no",
        "§ 2º do art. 5º e dá outras providências:",
        "I - primeiro item; e",
        "II - segundo item:",
        "a) alínea.",
        "§ 1º Outra regra.",
        "Parágrafo único. Mais uma.",
        "Art. 2º-A Fim.",
        "ANEXO I",
    )
    assert _converter(folha, tmp_path).markdown.split("\n\n") == [
        "## TÍTULO I",
        "## CAPÍTULO II – DAS REGRAS GERAIS",
        "### Seção III – Dos limites",
        (
            "**Art. 1º** Esta norma trata do disposto no § 2º do art. 5º e dá "
            "outras providências:"
        ),
        "I - primeiro item; e",
        "II - segundo item:",
        "a) alínea.",
        "§ 1º Outra regra.",
        "Parágrafo único. Mais uma.",
        "**Art. 2º-A** Fim.",
        "## ANEXO I\n",
    ]


def test_sumario_nao_vira_titulo(tmp_path: Path) -> None:
    folha = Folha()
    folha.linhas(100, "CAPÍTULO I............................ 3", "Regras........ 4")
    md = _converter(folha, tmp_path).markdown
    assert md == "CAPÍTULO I … 3\n\nRegras … 4\n"


def test_espaco_maior_separa_paragrafos(tmp_path: Path) -> None:
    folha = Folha()
    y = folha.linhas(100, "O DIRETOR, no uso de suas", "atribuições, resolve")
    folha.linhas(y + 8, "FULANO DE TAL", "Diretor")
    assert _converter(folha, tmp_path).markdown.split("\n\n")[0] == (
        "O DIRETOR, no uso de suas atribuições, resolve"
    )


def test_paragrafo_continua_na_pagina_seguinte(tmp_path: Path) -> None:
    folha = Folha()
    folha.linhas(760, "Art. 1º O valor da")
    folha.texto(300, 820, "1")
    folha.nova()
    folha.linhas(100, "penalidade é atualizado.")
    folha.texto(300, 820, "2")
    assert _converter(folha, tmp_path).markdown == (
        "**Art. 1º** O valor da penalidade é atualizado.\n"
    )


def test_hifen_no_fim_da_linha(tmp_path: Path) -> None:
    folha = Folha()
    folha.linhas(100, "Os benefícios têm natureza econômico-", "financeira e os bene-")
    folha.linhas(128, "fícios são pagos.")
    md = _converter(folha, tmp_path).markdown
    assert "econômico-financeira" in md
    assert "os benefícios são pagos" in md


def test_redacao_antiga_sai_riscada_e_a_nova_nao(tmp_path: Path) -> None:
    folha = Folha()
    folha.riscado(60, 100, "Art. 4º A Previc divulgará a lista até o dia")
    folha.riscado(60, 114, "30 de junho de cada ano.")
    folha.linhas(128, "Art. 4º A Previc divulgará a lista até o dia")
    folha.linhas(142, "31 de agosto de cada ano.")
    md = _converter(folha, tmp_path).markdown
    antiga, nova = md.strip().split("\n\n")
    assert antiga == (
        "~~Art. 4º A Previc divulgará a lista até o dia 30 de junho de cada ano.~~"
    )
    assert nova.startswith("**Art. 4º** A Previc")
    assert "31 de agosto" not in _riscado(md)


def test_risco_no_meio_da_frase(tmp_path: Path) -> None:
    folha = Folha()
    fim = folha.texto(60, 100, "Prazo de ")
    fim = folha.riscado(fim, 100, "doze meses.")
    folha.texto(fim, 100, "seis meses.")
    md = _converter(folha, tmp_path).markdown
    # O espaço é necessário para o risco funcionar após pontuação.
    assert md == "Prazo de ~~doze meses.~~ seis meses.\n"


def test_cabecalho_do_dou_vai_para_metadados(tmp_path: Path) -> None:
    folha = Folha()
    folha.texto(60, 12, "28/12/25, 08:48")
    folha.texto(200, 12, "Resolução 26 - DOU - Imprensa Nacional")
    folha.texto(200, 50, "DIÁRIO OFICIAL DA UNIÃO")
    folha.texto(
        60, 70, "Publicado em: 18/12/2025 | Edição: 241 | Seção: 1 | Página: 138"
    )
    folha.texto(60, 90, "Órgão: Ministério da Previdência Social/Superintendência")
    folha.texto(60, 104, "Nacional de Previdência Complementar")
    folha.texto(60, 140, "Art. 1º Texto.")
    folha.texto(
        60, 700, "Este conteúdo não substitui o publicado na versão certificada."
    )
    folha.texto(60, 835, "https://www.in.gov.br/web/dou/-/resolucao-26")
    folha.texto(560, 835, "1/1")
    c = _converter(folha, tmp_path)
    assert c.publicacao == "DOU de 18/12/2025, edição 241, seção 1, p. 138"
    assert c.markdown == "**Art. 1º** Texto.\n"
    assert c.aproveitamento == pytest.approx(1)


def test_rodape_repetido_sai_do_texto(tmp_path: Path) -> None:
    folha = Folha()
    for i in range(1, 5):
        folha.texto(60, 100, f"Art. {i}º Regra {i}.")
        folha.texto(
            60, 830, f"Resolução 25 (0727134) SEI 44011.002724/2023-39 / pg. {i}"
        )
        if i < 4:
            folha.nova()
    c = _converter(folha, tmp_path)
    assert "SEI" not in c.markdown
    assert c.markdown.count("**Art.") == 4


def test_tabela_vira_markdown_e_mantem_risco_na_celula(tmp_path: Path) -> None:
    folha = Folha()
    folha.grade(60, 100, [["Prazo", "Taxa a|b"], ["1", "6,58"], ["2", ""]])
    folha.riscado(210, 154, "6,23")
    assert _converter(folha, tmp_path).markdown == (
        "| Prazo | Taxa a\\|b |\n| --- | --- |\n| 1 | 6,58 |\n| 2 | ~~6,23~~ |\n"
    )


def test_tabela_dividida_entre_paginas_e_unida(tmp_path: Path) -> None:
    folha = Folha()
    folha.grade(60, 700, [["Prazo", "Taxa"], ["1", "6,58"]])
    folha.texto(300, 830, "1")
    folha.nova()
    folha.grade(60, 60, [["2", "6,23"], ["3", "6,10"], ["4", "6"]])
    md = _converter(folha, tmp_path).markdown
    assert md.count("---") == 2
    assert md.endswith("| 1 | 6,58 |\n| 2 | 6,23 |\n| 3 | 6,10 |\n| 4 | 6 |\n")


def test_caracteres_especiais_nao_quebram_markdown(tmp_path: Path) -> None:
    folha = Folha()
    folha.linhas(100, "# a*b_c~d <e> `f`")
    folha.linhas(140, "1. Item numerado")
    folha.linhas(180, "- traço")
    assert _converter(folha, tmp_path).markdown.split("\n\n") == [
        "\\# a\\*b\\_c\\~d \\<e> \\`f\\`",
        "1\\. Item numerado",
        "\\- traço\n",
    ]


def test_artigo_com_reticencias_e_dispositivo_entre_aspas(tmp_path: Path) -> None:
    folha = Folha()
    folha.linhas(100, "Passa a vigorar:", '"Art. 24. ...', '"§ 1º Nova regra."')
    folha.linhas(200, "Art. 25. ....", "Art. 1.024. Fim.")
    assert _converter(folha, tmp_path).markdown.split("\n\n") == [
        "Passa a vigorar:",
        '"Art. 24. ...',
        '"§ 1º Nova regra."',
        "**Art. 25.** ....",
        "**Art. 1.024.** Fim.\n",
    ]


def test_marca_interna_do_dou_antigo_sai_do_texto(tmp_path: Path) -> None:
    folha = Folha()
    folha.linhas(100, "<!ID61868-0> PORTARIA Nº 1, DE 23 DE ABRIL DE 2004")
    c = _converter(folha, tmp_path)
    assert c.markdown == "PORTARIA Nº 1, DE 23 DE ABRIL DE 2004\n"
    assert c.aproveitamento == pytest.approx(1)


def test_orgao_do_dou_nao_engole_o_ato(tmp_path: Path) -> None:
    folha = Folha()
    folha.texto(60, 70, "Publicado em: 18/12/2025 | Edição: 241 | Seção: 1 | Página: 1")
    folha.linhas(
        90,
        "Órgão: Ministério da Previdência Social",
        "PORTARIA Nº 1, DE 2 DE JANEIRO DE 2026",
        "Aprova o regulamento.",
        "Art. 1º Texto.",
    )
    md = _converter(folha, tmp_path).markdown
    assert "PORTARIA Nº 1" in md
    assert "Aprova o regulamento." in md
    assert "Ministério" not in md


def test_itens_numerados_e_fim_de_frase_separam_paragrafos(tmp_path: Path) -> None:
    folha = Folha()
    folha.linhas(
        100,
        "1.1.1 O órgão referido na alínea será considerado também a instância",
        "de deliberação.",
        "1.1.2 O órgão referido deverá avaliar os demais órgãos no ano seguinte.",
        "a. primeiro item da lista, com texto que chega até perto da margem;",
        "ii. segundo item.",
    )
    texto = _converter(folha, tmp_path).markdown
    assert [p[:6].strip() for p in texto.split("\n\n")] == [
        "1.1.1",
        "1.1.2",
        "a. pri",
        "ii. se",
    ]


def test_tabela_continua_sem_repetir_cabecalho_nem_partir_celula(
    tmp_path: Path,
) -> None:
    folha = Folha()
    folha.grade(60, 100, [["Uso", "Regra"], ["Mama", "tratamento de"]])
    folha.nova()
    folha.grade(60, 100, [["Uso", "Regra"], ["", "pacientes"], ["Rim", "outro"]])
    conversao = _converter(folha, tmp_path)
    assert conversao.markdown == (
        "| Uso | Regra |\n| --- | --- |\n"
        "| Mama | tratamento de pacientes |\n| Rim | outro |\n"
    )
    assert conversao.aproveitamento == 1.0


def test_legenda_do_rodape_fica_uma_vez(tmp_path: Path) -> None:
    folha = Folha()
    for i in range(4):
        if i:
            folha.nova()
        folha.texto(60, 300, f"Artigo de texto {'abcd'[i]}.")
        folha.texto(60, 800, "OD: segmento odontológico")
    texto = _converter(folha, tmp_path).markdown
    assert texto.count("OD: segmento") == 1


def test_cada_procedimento_fica_em_seu_paragrafo(tmp_path: Path) -> None:
    folha = Folha()
    folha.linhas(100, "01 01 001 ACUPUNTURA", "01 01 002 CONSULTAS", "01 01 003 VISITA")
    assert _converter(folha, tmp_path).markdown.split("\n\n") == [
        "01 01 001 ACUPUNTURA",
        "01 01 002 CONSULTAS",
        "01 01 003 VISITA\n",
    ]


def test_xml_vira_bloco_de_codigo(tmp_path: Path) -> None:
    folha = Folha()
    folha.linhas(
        100,
        "O esquema tem o texto a seguir:",
        "<schema>",
        '<simpleType name="st_banco"> ',
        "<!-- Comentario partido ",
        "pela margem -->",
        '<length value="1"/>',
        "</simpleType>",
        "</schema>",
    )
    feito = _converter(folha, tmp_path)
    assert feito.aproveitamento == 1.0
    assert feito.markdown == (
        "O esquema tem o texto a seguir:\n\n```xml\n<schema>\n"
        '<simpleType name="st_banco">\n<!-- Comentario partido pela margem -->\n'
        '<length value="1"/>\n</simpleType>\n</schema>\n```\n'
    )


def test_linhas_curtas_de_endereco_nao_se_juntam(tmp_path: Path) -> None:
    folha = Folha()
    folha.linhas(
        100,
        "À ANS",
        "DIRETORIA DE NORMAS",
        "SOLICITAÇÃO DE REAJUSTE",
        "A operadora vem solicitar a autorização para aplicação de reajuste, nos",
        "moldes da norma.",
    )
    assert _converter(folha, tmp_path).markdown.split("\n\n") == [
        "À ANS",
        "DIRETORIA DE NORMAS",
        "SOLICITAÇÃO DE REAJUSTE",
        (
            "A operadora vem solicitar a autorização para aplicação de reajuste, nos "
            "moldes da norma.\n"
        ),
    ]


def test_lacuna_a_preencher_nao_e_pontilhado(tmp_path: Path) -> None:
    folha = Folha()
    folha.linhas(100, "Guia de recolhimento nº", "_________, nos moldes do art. 5º.")
    markdown = _converter(folha, tmp_path).markdown
    assert "…" not in markdown
    assert markdown.startswith("Guia de recolhimento nº \\_")
