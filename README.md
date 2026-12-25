# Rol de procedimentos da ANS

Gera uma página única, que abre sem internet, para pesquisar o Rol de Procedimentos
e Eventos em Saúde: cobertura por segmentação, diretrizes de utilização (DUT),
códigos TUSS e normas. Segue o molde do `mapa_acervo`.

## Uso

```powershell
uv sync
uv run rol
start docs\rol_procedimentos.html
```

Requer Python 3.14, [uv](https://docs.astral.sh/uv/) e o projeto `mapa_acervo` na
pasta ao lado (ou em outro lugar, com `--acervo`).

### Atualização

1. Em `mapa_acervo`, rode `uv run ans atualizar`.
2. Troque nesta pasta as duas planilhas pelas novas. Deixe só uma de cada:
   `Anexo_I_Rol*.xlsx` e `Correla*TUSS*.xlsx`.
3. Rode `uv run rol`.

Se a ANS mudar as colunas, o comando para e diz qual. Se houver RN mais nova que as
planilhas, ele avisa, e a página também.

## De onde vem cada dado

| Dado | Fonte |
|---|---|
| Procedimentos, segmentações, PAC, número da DUT, RN e vigência | Anexo I (`.xlsx`) |
| Códigos e termos TUSS | Correlação TUSS (`.xlsx`) |
| Texto das diretrizes | Anexo II da RN 465/2021, no `mapa_acervo` |
| Ementa, data e vigência das RNs | Catálogo do `mapa_acervo` |

## Estrutura

| Entidade | Identificação | Ligações |
|---|---|---|
| Procedimento | Linha na planilha do Anexo I | Uma DUT, várias RNs, vários códigos |
| Código TUSS | Código de 8 dígitos | Vários procedimentos |
| Ligação | Código e procedimento | Segmentações daquele par |
| Diretriz | Número da DUT | Vários procedimentos |
| Norma | Número da RN | Procedimentos e diretrizes que a citam |
| Divergência | Tipo e item | O procedimento, quando há |

- As planilhas não têm chave comum: a ligação é pelo nome, sem acento nem pontuação,
  e ignora “(COM DIRETRIZ DE UTILIZAÇÃO)” quando só isso difere. Nomes repetidos,
  como “Exérese de cisto”, são separados pelo subgrupo.
- O código TUSS tem três situações: ligado a procedimento, por regra geral (a planilha
  diz SIM e cita só a base legal) ou sem correlação.
- Quando as planilhas discordam, a página usa o Anexo I e lista o caso em
  “Conferência”. Nenhum valor é corrigido.

## Ao alterar o programa

```powershell
uv run ruff format --check .
uv run ruff check .
uv run mypy
uv run pytest -q
```

- Só `planilhas.py` conhece o formato das planilhas; `diretrizes.py`, o do Anexo II;
  `normas.py`, o do `mapa_acervo`.
- `cruzamento.py` liga tudo e anota as divergências; `pagina.py` preenche
  `pagina_modelo.html`.
- `docs/rol_procedimentos.html` é gerado: mude o modelo, não a página.
