# Coleta de energia — BDGD (ANEEL)

Passo 1 do pipeline (`src/1_coletar_bdgd.py` e a biblioteca `src/bdgd.py`). A coleta foi feita originalmente pelo Yago e depois reorganizada para seguir as cidades da coleta de clima.

## Fonte

A **BDGD (Base de Dados Geográfica da Distribuidora)** é enviada todo ano por cada distribuidora à ANEEL, conforme o PRODIST, Módulo 10. Ela traz a rede elétrica e **cada unidade consumidora (UC)**, com o município, a classe de consumo e a energia de cada mês do ano.

Os arquivos são publicados no portal de dados abertos da ANEEL, <https://dadosabertos-aneel.opendata.arcgis.com>, como *File Geodatabase* (`.gdb`) compactado em zip. O tamanho vai de 0,1 a 4,2 GB por arquivo.

**Métodos de coleta:** consulta a uma **API REST** (catálogo do ArcGIS, respostas em JSON) e **download de arquivos estruturados**, lidos com GDAL/pyogrio.

## Como o passo 1 funciona

1. **Catálogo.** `GET https://www.arcgis.com/sharing/rest/search` com `q=orgid:J5unWNi0P2dwjI3y AND type:"File Geodatabase"`.
   - A resposta vem em páginas de 100 itens; `nextStart` indica a próxima e vale −1 na última. Há uma pausa de 0,5 s entre páginas.
   - Se o código da organização mudar, o script o descobre em `https://hub.arcgis.com/api/v3/domains/<portal>`.
   - O catálogo é salvo em `data/raw/bdgd/catalogo_bdgd_aneel.csv`.
2. **Nome dos arquivos.** O padrão é `<sigla>_<código da distribuidora>_<data de referência>_<versão>_<envio>`, por exemplo `Enel_SP_390_2025-12-31_V10_20260130-1530`. O código da distribuidora é o mesmo usado em `config.CIDADES`.
3. **Escolha.** Para cada distribuidora e ano, vale o arquivo **anual** (data de referência 31/12) com o **envio mais recente**.
4. **Ordem.** Os anos vão do mais recente para o mais antigo. Se a coleta for interrompida, os anos recentes já estarão prontos.
5. **Tamanho.** A busca devolve `size = -1`. O tamanho real vem de `/content/items/{id}?f=json`.
6. **Download.** `/content/items/{id}/data`, em blocos de 1 MB, para `<nome>.part`.
   - Se a conexão cair, a próxima tentativa (ou execução) pede só o que falta com o cabeçalho HTTP `Range` (resposta 206).
   - São até 6 tentativas, com espera crescente de 15 s, 30 s, 45 s e assim por diante.
   - Antes de baixar, o script confere se há espaço livre para o arquivo mais 2 GB de folga.
7. **Extração.**
   - O `.gdb` é lido **direto de dentro do zip** pelo caminho virtual `/vsizip/` do GDAL, sem descompactar.
   - Se isso falhar, o zip é extraído numa pasta temporária (conferindo o espaço antes), e a pasta é apagada no final.
   - As tabelas são lidas em blocos de 500 mil linhas, e só ficam as linhas dos municípios do projeto.
8. **Limpeza do disco.** O zip é apagado logo depois da extração, então o pico de uso do disco é o tamanho de um único arquivo (~4,2 GB). O resultado de cada arquivo fica em `data/interim/bdgd_parciais/<arquivo>.csv`; esse cache faz com que arquivos já processados sejam pulados.
9. **Unificação.**
   - Os parciais viram `data/interim/consumo_bdgd_cidades.csv`, e as versões usadas ficam registradas no manifesto `bdgd_arquivos_usados.csv`.
   - Se houver duas versões da mesma distribuidora no mesmo ano, só a mais recente entra, para não somar duas vezes.
   - O consumo de cada cidade só é aceito das distribuidoras que a atendem (`config.CIDADES`). Às vezes, o arquivo de uma distribuidora traz algumas UCs cadastradas com o código de uma cidade de outro estado: por exemplo, o arquivo da Amazonas Energia de 2025 tem 11.298 kWh no código de Cruzeiro do Sul (AC). Essas linhas são descartadas, com aviso, para não inflar o consumo nem a contagem de UCs da cidade.
   - No final aparece a **cobertura** de cada cidade (anos com dado) e dois tipos de alerta: cidade ausente num arquivo processado e cidade com mais de uma distribuidora no mesmo ano.

## Tabelas e colunas lidas

| Tabela no `.gdb` | Conteúdo | `nivel_tensao` |
| --- | --- | --- |
| `UCBT_tab` | UCs de baixa tensão (residências, pequeno comércio) | `BT` |
| `UCMT_tab` | UCs de média tensão | `MT` |
| `UCAT_tab` | UCs de alta tensão (grandes indústrias) | `AT` |
| `PIP` | pontos de iluminação pública | `IP` |

- `MUN`: código IBGE do município.
- `CLAS_SUB`: subclasse de consumo. A tabela `PIP` não tem essa coluna e recebe `IP`.
- `ENE_01` … `ENE_12`: energia (kWh) dos meses 1 a 12 do ano de referência. Na média e na alta tensão, a energia vem separada em **ponta** (`ENE_P_xx`) e **fora de ponta** (`ENE_F_xx`), e as duas são somadas.

### Classe de consumo (prefixo de `CLAS_SUB`)

| Prefixo | Classe |
| --- | --- |
| `RE` | Residencial |
| `CO` | Comercial |
| `IN` | Industrial |
| `RU` | Rural |
| `PP` | Poder Público |
| `IP` | Iluminação Pública |
| `SP` | Serviço Público |
| `CP`, `CS` | Consumo Próprio |
| outros ou vazio | Não informado |

O "Leia-me" da versão original citava "CPR"; os prefixos realmente usados são `CP` e `CS`.

## Cidades e distribuidoras

As cidades são **as mesmas da coleta de clima** (`config.CIDADES`): a capital e uma cidade do interior em cada UF. Cada cidade é atendida pela distribuidora estadual, com estas exceções:

| Cidade | Distribuidora (código ANEEL) |
| --- | --- |
| Campinas (SP) | CPFL Paulista (63) |
| Campos dos Goytacazes (RJ) | Enel RJ (383) |
| Caxias do Sul (RS) | RGE (396) |
| Campina Grande (PB) | Energisa Borborema (6611) até 2022; Energisa Paraíba (6600) depois |
| Planaltina (DF) | **sem dado próprio** |

Planaltina é uma região administrativa do DF, não um município. O DF inteiro tem um só código IBGE (5300108), então, na BDGD, o consumo de Planaltina está dentro do de **Brasília**, que representa todo o DF. Ficam 53 cidades com energia.

## Anos disponíveis

Consulta ao catálogo em 28/11/2026, para as distribuidoras do projeto:

- quase todas têm de **2016 a 2025**;
- Energisa Acre, Amazonas Energia, Energisa Rondônia e Roraima Energia começam em **2019**;
- CEA Equatorial (AP) começa em **2022**;
- a Cemig (MG) não tem **2019**;
- a Equatorial Alagoas não tem **2017–2018**;
- a Energisa Borborema vai **até 2022**.

**Volume:** 286 arquivos, cerca de **224 GB** de download. O maior arquivo tem 4,2 GB (Cemig), e esse é o pico de uso do disco.

## Saídas

**`data/interim/consumo_bdgd_cidades.csv`:** uma linha por ano × distribuidora × cidade × nível de tensão × subclasse.

| Coluna | Descrição |
| --- | --- |
| `ano`, `data_referencia` | ano e data de referência do arquivo |
| `cod_distribuidora`, `distribuidora`, `arquivo_bdgd` | origem do dado |
| `cod_ibge`, `cidade`, `uf` | município |
| `nivel_tensao` | `BT`, `MT`, `AT` ou `IP` |
| `classe`, `clas_sub` | classe derivada e subclasse original |
| `n_registros` | nº de UCs (ou de pontos de iluminação) no arquivo do ano |
| `n_com_consumo` | nº de UCs com consumo > 0 no ano |
| `kwh_ano`, `kwh_01` … `kwh_12` | consumo no ano e em cada mês (kWh) |

**`data/interim/bdgd_arquivos_usados.csv`:** um registro por arquivo usado, com título, envio, `item_id` e link no portal. É o que permite saber exatamente qual versão da BDGD gerou o dataset.

## Cuidados para o pré-processamento

- **Nulos mascarados:** valores de energia ausentes ou inválidos viram **0** na extração (`fillna(0)`). Um mês com consumo 0 no total de uma cidade é ausência de dado, não consumo nulo.
- **Valores negativos** podem aparecer por refaturamento.
- O mês de `ENE_xx` segue o **ciclo de leitura e faturamento** da distribuidora, então não coincide exatamente com o mês civil.
- A energia gerada e consumida no próprio local (por exemplo, painéis solares) **não aparece** como consumo da rede.
- A base de clientes cresce com o tempo. Para comparar anos, prefira **kWh por UC**.
