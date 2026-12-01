# Consumo de energia elétrica relacionado com dados meteorológicos

UFRN - BTI - IMD1152 Coleta e Raspagem de Dados - Projeto da 3ª unidade.

## Problema

Como a variação da temperatura se relaciona com o consumo de energia elétrica, especialmente o residencial, puxado pela refrigeração e climatização nos meses quentes?

O projeto monta um pipeline que **coleta, trata e integra** o consumo mensal de energia por classe e o clima mensal das mesmas cidades (a capital e uma cidade do interior de cada UF), de 2017 a 2025. O resultado é uma base pronta para a análise exploratória.

Primeira vez aqui? Comece pelo guia [docs/visao_geral.md](docs/visao_geral.md), que explica todo o processo sem exigir conhecimento prévio.

## Equipe e divisão de tarefas

| Integrante | Responsabilidade                 | Onde está                                                  |
| ---------- | -------------------------------- | ---------------------------------------------------------- |
| Yago       | coleta de energia (BDGD/ANEEL)   | `src/1_coletar_bdgd.py`, `src/bdgd.py`                     |
| Felipe     | coleta de clima (API Open-Meteo) | `src/2_coletar_clima.py`                                   |
| Vinícius   | pré-processamento e integração   | `src/3_preprocessar.py`, `src/4_integrar.py`, `notebooks/` |
| Mariana    | resultados e slides              | `src/5_gerar_graficos.py`, `notebooks/resultados.ipynb`    |
| Lucas      | validação e documentação         | `src/6_validar_dados.py`, `reports/relatorio_validacao.md` |

## Fontes e métodos de coleta

O projeto usa **dois métodos distintos de coleta**, um para cada fonte:

| Método                                                 | Fonte                                                                         | Como o dado chega                                                                                                                         | Formato de origem                                                                                    | Documentação                                               |
| ------------------------------------------------------ | ----------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------- | ---------------------------------------------------------- |
| **1. Download e leitura de arquivos de dados abertos** | ANEEL: BDGD (Base de Dados Geográfica da Distribuidora), dados de 2017 a 2025 | o arquivo de cada distribuidora e ano é baixado do portal de dados abertos e lido com GDAL/pyogrio, só nas colunas e cidades de interesse | `.gdb` (_File Geodatabase_, binário geoespacial) compactado em `.zip`, de ~0,05 a 4,2 GB por arquivo | [docs/coleta_energia_bdgd.md](docs/coleta_energia_bdgd.md) |
| **2. Consumo de API REST**                             | Open-Meteo: Historical Weather API, dados de 2016 a 2026                      | requisição HTTP `GET` com parâmetros (coordenadas, período, variáveis)                                                                    | JSON                                                                                                 | [docs/coleta_clima.md](docs/coleta_clima.md)               |

No método 1, o script também consulta a API de busca do portal (catálogo ArcGIS, em JSON), mas **só para localizar** os arquivos e escolher a versão mais recente. O dado de consumo vem do **arquivo baixado**, não da API.

As 54 cidades (com coordenadas, código IBGE e distribuidora de energia) estão definidas num só lugar, `src/config.py` (`CIDADES`), e as duas coletas usam essa mesma lista.

### Formatos dos arquivos salvos

Todos os CSVs usam `,` como separador e `.` como decimal, com codificação UTF-8 com BOM (`utf-8-sig`).

| Etapa                         | Arquivo                                                                | Formato                                | No git?                                   |
| ----------------------------- | ---------------------------------------------------------------------- | -------------------------------------- | ----------------------------------------- |
| Energia: download             | `data/raw/bdgd/<arquivo>.gdb.zip` (e `.part` durante o download)       | zip com File Geodatabase               | não (temporário, apagado após a extração) |
| Energia: catálogo             | `data/raw/bdgd/catalogo_bdgd_aneel.csv`                                | CSV (convertido do JSON da API)        | não                                       |
| Energia: log da coleta        | `data/raw/bdgd/coleta.log`                                             | texto                                  | não                                       |
| Energia: extração por arquivo | `data/interim/bdgd_parciais/<arquivo>.csv`                             | CSV (cache para retomar a coleta)      | não                                       |
| Energia: extração unificada   | `data/interim/consumo_bdgd_cidades.csv` e `bdgd_arquivos_usados.csv`   | CSV                                    | sim                                       |
| Clima: coleta                 | `data/raw/clima/clima_<UF>.csv`                                        | CSV diário (convertido do JSON da API) | sim                                       |
| Clima: agregação mensal       | `data/interim/clima_mensal.csv`                                        | CSV                                    | sim                                       |
| Pré-processamento             | `data/interim/energia_mensal_tratada.csv` e `clima_mensal_tratado.csv` | CSV                                    | sim                                       |
| Integração                    | `data/processed/energia_clima_cidade_mensal.csv`                       | CSV                                    | sim                                       |
| Relatórios                    | `reports/qualidade_dados.csv` e `reports/figuras/*.png`                | CSV e PNG                              | sim                                       |

## Estrutura

```text
├── src/
│   ├── config.py            # caminhos, períodos, cidades, formato dos CSV, utilitários
│   ├── bdgd.py              # biblioteca da BDGD (catálogo, download, extração)
│   ├── 1_coletar_bdgd.py    # passo 1: energia
│   ├── 2_coletar_clima.py   # passo 2: clima
│   ├── 3_preprocessar.py    # passo 3: limpeza
│   ├── 4_integrar.py        # passo 4: integração
│   ├── 5_gerar_graficos.py  # passo 5: gráficos de resultados
│   └── 6_validar_dados.py   # passo 6: validação e auditoria de qualidade
├── data/
│   ├── raw/bdgd/            # zips temporários e catálogo (fora do git)
│   ├── raw/clima/           # clima diário por UF
│   ├── interim/             # saídas dos passos 1–3 (bdgd_parciais/ é cache, fora do git)
│   └── processed/           # dataset final
├── notebooks/
│   ├── preprocessamento_integracao.ipynb   # demonstração dos passos 3–4
│   └── resultados.ipynb                    # resultados: cada gráfico explicado
├── reports/                 # relatórios de qualidade e de validação e as 12 figuras de resultados
└── docs/                    # documentação de cada etapa e dicionário de dados
```

## Ambiente

O projeto usa Python **3.14** (`.python-version`) e um ambiente virtual local criado com [uv](https://docs.astral.sh/uv/):

```bash
uv venv                              # cria .venv com a versão do .python-version
uv pip sync requirements.txt         # instala exatamente as versões travadas
```

As dependências diretas ficam em `requirements.in`. Depois de alterá-las, gere o lock de novo com `uv pip compile requirements.in -o requirements.txt`. Sem uv: `python -m venv .venv` e `.venv/bin/pip install -r requirements.txt` (no Windows, `.venv\Scripts\pip`).

## Como executar

Na raiz do repositório:

```bash
.venv/bin/python src/1_coletar_bdgd.py --listar   # mostra o plano e o volume, sem baixar nada
.venv/bin/python src/1_coletar_bdgd.py            # passo 1: energia (demorado, ver abaixo)
.venv/bin/python src/2_coletar_clima.py           # passo 2: clima
.venv/bin/python src/3_preprocessar.py            # passo 3: limpeza
.venv/bin/python src/4_integrar.py                # passo 4: integração
.venv/bin/python src/5_gerar_graficos.py          # passo 5: gráficos de resultados
.venv/bin/python src/6_validar_dados.py           # passo 6: validação e auditoria de qualidade
```

### Sobre o passo 1

- São **260 arquivos e ~214 GB de download** (32 distribuidoras × 2017–2025). Cada arquivo é baixado, tem o consumo das cidades extraído e é **apagado em seguida**, então o disco nunca guarda mais que um arquivo (pico de ~4,2 GB). Na coleta de 28/11/2026, a ~4 MB/s, levou cerca de 10 horas.
- Cada arquivo é extraído **num processo Python separado**, com até 2 tentativas: numa coleta longa, a biblioteca que lê o `.gdb` (GDAL) chegou a corromper a memória e derrubar o processo. Agora uma falha dessas atinge só o arquivo da vez, que vai para a lista de erros no fim.
- Os anos vão do **mais recente para o mais antigo**. Se a coleta for interrompida, basta rodar de novo: o download continua de onde parou e os arquivos já processados são pulados (cache em `data/interim/bdgd_parciais/`).
- Opções:
  - `--ano 2024` ou `--ano 2022-2025`;
  - `--ufs "RN, PB"`;
  - `--so-unificar`: junta o que já foi processado, sem internet;
  - `--reprocessar` e `--manter-zips`.
- Os dados de energia já processados (`data/interim/consumo_bdgd_cidades.csv`) estão versionados, então quem só precisa dos passos 3–4 não precisa baixar nada.

### Coleta longa e como rodar de novo

Para a coleta completa (horas), rode dentro de uma sessão do `tmux`, que continua viva mesmo fechando o terminal, e impeça a suspensão do computador:

```bash
tmux new -s coleta
systemd-inhibit --what=sleep:idle --why="Coleta da BDGD" .venv/bin/python src/1_coletar_bdgd.py 2>&1 | tee -a data/raw/bdgd/coleta.log
```

Para sair sem parar a coleta, use **Ctrl+B** e depois **D**; para voltar, `tmux attach -t coleta`. Ela terminou de verdade quando `src/1_coletar_bdgd.py --listar` mostra `A baixar: 0 arquivos`. No fim, a saída lista a **cobertura por cidade** e os arquivos com erro.

Para refazer só uma parte, combine `--ufs`, `--ano` e `--reprocessar`. Por exemplo, para extrair de novo Santa Catarina em 2023 depois de uma correção no código:

```bash
.venv/bin/python src/1_coletar_bdgd.py --ufs SC --ano 2023 --reprocessar
```

Depois de qualquer mudança nos dados de energia, gere de novo as etapas seguintes: `src/3_preprocessar.py`, `src/4_integrar.py`, `src/5_gerar_graficos.py`, `src/6_validar_dados.py` e os notebooks.

### Sobre o passo 2

O clima diário já está em `data/raw/clima/`, e o passo 2 só consulta a API para UFs que ainda não têm arquivo. Use `--recoletar` para forçar a coleta.

## Saídas

| Arquivo                                                               | Conteúdo                                                                                                                  |
| --------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------- |
| `data/interim/consumo_bdgd_cidades.csv`                               | energia por ano × cidade × tensão × subclasse, com os meses em colunas                                                    |
| `data/interim/bdgd_arquivos_usados.csv`                               | versão, id e link de cada arquivo da BDGD usado (rastreabilidade)                                                         |
| `data/interim/clima_mensal.csv`                                       | clima por cidade × mês (com `n_dias`)                                                                                     |
| `data/interim/energia_mensal_tratada.csv`, `clima_mensal_tratado.csv` | bases limpas (passo 3)                                                                                                    |
| `data/processed/energia_clima_cidade_mensal.csv`                      | **dataset final integrado**, ver [docs/dicionario_dados.md](docs/dicionario_dados.md)                                     |
| `reports/qualidade_dados.csv`                                         | contagens de cada etapa de limpeza e integração                                                                           |
| `reports/figuras/`                                                    | 12 figuras de resultados, geradas pelo passo 5 ([docs/resultados.md](docs/resultados.md))                                 |
| `reports/relatorio_validacao.md`                                      | auditoria de qualidade do dataset final, gerada pelo passo 6 ([docs/validacao_qualidade.md](docs/validacao_qualidade.md)) |

As decisões de limpeza estão em [docs/preprocessamento_integracao.md](docs/preprocessamento_integracao.md), e os resultados em [docs/resultados.md](docs/resultados.md) e `notebooks/resultados.ipynb`.

## Decisões do projeto

- **Por cidade, não por estado.** O clima é medido por coordenada, então a energia também é municipal. A EPE (consumo mensal por UF) foi avaliada e **descartada**: só existe por estado e não casaria com o clima das cidades.
- **Planaltina (DF)** tem clima, mas não tem consumo próprio: é uma região administrativa, e todo o DF tem um único código IBGE (o de Brasília). Ela fica fora do dataset final.
- **Período 2017–2025:** a BDGD de 2016 usa um modelo antigo (M6), em que as unidades consumidoras **não informam o município**; recuperar 2016 exigiria um cruzamento geográfico de milhões de pontos, por isso o ano ficou de fora. A BDGD termina em 2025. Alguns estados começam mais tarde e alguns arquivos anuais vieram incompletos da fonte (ver `docs/coleta_energia_bdgd.md`).
- **Reprodutibilidade:**
  - anos e período fixos em `config.py`;
  - manifesto das versões da BDGD;
  - dependências travadas (`requirements.txt`);
  - caminhos relativos ao repositório.

## Ética e boas práticas de coleta

- Só **dados abertos** e públicos: ANEEL (portal de dados abertos) e Open-Meteo (CC BY 4.0).
- **Sem dados pessoais (LGPD):** a BDGD é lida em memória e somada por município e classe, e nenhuma unidade consumidora individual é gravada.
- **Respeito aos serviços:**
  - identificação por User-Agent;
  - pausas entre requisições (0,5 s na ANEEL, 1,5 s no Open-Meteo);
  - tratamento do limite de requisições (HTTP 429) e novas tentativas com espera crescente;
  - downloads retomáveis, para não baixar de novo o que já veio;
  - não há raspagem de páginas HTML, só APIs e arquivos publicados para download;
  - **robots.txt** verificado em 28/11/2026: `www.arcgis.com` (catálogo e downloads da BDGD) permite acesso a todos; o portal `dadosabertos-aneel.opendata.arcgis.com` pede `Crawl-delay: 60`, mas o script não rastreia as páginas do portal, só usa a API e os links de download; em `archive-api.open-meteo.com` há `Disallow: /`, regra voltada a robôs de busca, enquanto o projeto faz o uso documentado da API, permitido pelos termos do Open-Meteo para fins não comerciais (inclusive educacionais), com 54 requisições, bem abaixo do limite de 10.000 por dia.
