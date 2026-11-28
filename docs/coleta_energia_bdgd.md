# Coleta de energia — BDGD (ANEEL)

Passo 1 do pipeline (`src/1_coletar_bdgd.py` e a biblioteca `src/bdgd.py`). A coleta foi feita originalmente pelo Yago e depois reorganizada para seguir as cidades da coleta de clima.

## Fonte

A **BDGD (Base de Dados Geográfica da Distribuidora)** é enviada todo ano por cada distribuidora à ANEEL, conforme o PRODIST, Módulo 10. Ela traz a rede elétrica e **cada unidade consumidora (UC)**, com o município, a classe de consumo e a energia de cada mês do ano.

Os arquivos são publicados no portal de dados abertos da ANEEL, <https://dadosabertos-aneel.opendata.arcgis.com>, como *File Geodatabase* (`.gdb`) compactado em zip. O tamanho vai de ~0,05 a 4,2 GB por arquivo.

**Métodos de coleta:** consulta a uma **API REST** (catálogo do ArcGIS, respostas em JSON) e **download de arquivos estruturados**, lidos com GDAL/pyogrio.

**robots.txt** (verificado em 28/11/2026): `www.arcgis.com`, onde ficam o catálogo e os downloads, permite acesso a todos. O portal `dadosabertos-aneel.opendata.arcgis.com` pede `Crawl-delay: 60` e bloqueia áreas administrativas, mas o script não rastreia as páginas do portal: usa só a API e os links de download.

## Como o passo 1 funciona

1. **Catálogo.** `GET https://www.arcgis.com/sharing/rest/search` com `q=orgid:J5unWNi0P2dwjI3y AND type:"File Geodatabase"`.
   - A resposta vem em páginas de 100 itens; `nextStart` indica a próxima e vale −1 na última. Há uma pausa de 0,5 s entre páginas.
   - Se o código da organização mudar, o script o descobre em `https://hub.arcgis.com/api/v3/domains/<portal>`.
   - O catálogo é salvo em `data/raw/bdgd/catalogo_bdgd_aneel.csv`.
2. **Nome dos arquivos.** O padrão é `<sigla>_<código da distribuidora>_<data de referência>_<versão>_<envio>`, por exemplo `Neoenergia_Cosern_40_2024-12-31_V11_20250923-1647`. O código da distribuidora é o mesmo usado em `config.CIDADES`.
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
   - Cada arquivo é extraído **num processo Python separado**, com até 2 tentativas. Na coleta completa, a biblioteca nativa que lê o `.gdb` (GDAL/pyogrio) corrompeu a memória do processo 3 vezes e derrubou a coleta; isolada, uma falha dessas atinge só o arquivo da vez, que vai para a lista de erros.
8. **Limpeza do disco.** O zip é apagado logo depois da extração, então o pico de uso do disco é o tamanho de um único arquivo (~4,2 GB). O resultado de cada arquivo fica em `data/interim/bdgd_parciais/<arquivo>.csv`; esse cache faz com que arquivos já processados sejam pulados.
9. **Unificação.**
   - Os parciais viram `data/interim/consumo_bdgd_cidades.csv`, e as versões usadas ficam registradas no manifesto `bdgd_arquivos_usados.csv`.
   - Se houver duas versões da mesma distribuidora no mesmo ano, só a mais recente entra, para não somar duas vezes.
   - O consumo de cada cidade só é aceito das distribuidoras que a atendem naquele ano (`config.CIDADES` e, quando a distribuidora mudou, `config.VIGENCIA`). Às vezes, o arquivo de uma distribuidora traz algumas UCs cadastradas com o código de uma cidade de outro estado: por exemplo, o arquivo da Amazonas Energia de 2025 tem 11.298 kWh no código de Cruzeiro do Sul (AC). Essas linhas são descartadas, com aviso, para não inflar o consumo nem a contagem de UCs da cidade.
   - No final aparece a **cobertura** de cada cidade (anos com dado) e dois tipos de alerta: cidade ausente num arquivo processado e cidade com mais de uma distribuidora no mesmo ano.

## Tabelas e colunas lidas

| Tabela no `.gdb` | Conteúdo | `nivel_tensao` |
| --- | --- | --- |
| `UCBT_tab` | UCs de baixa tensão (residências, pequeno comércio) | `BT` |
| `UCMT_tab` | UCs de média tensão | `MT` |
| `UCAT_tab` | UCs de alta tensão (grandes indústrias) | `AT` |
| `PIP` | pontos de iluminação pública | `IP` |

- `MUN`: código IBGE do município. A maioria dos arquivos usa os 7 dígitos (`4205407`), mas alguns usam os **6 primeiros, com zero à esquerda** (`0420540`, Celesc 2023). Os dois formatos são aceitos (`bdgd.normalizar_mun`): os 6 primeiros dígitos do IBGE já identificam o município.
- `CLAS_SUB`: subclasse de consumo. A tabela `PIP` não tem essa coluna e recebe `IP`.
- `ENE_01` … `ENE_12`: energia (kWh) dos meses 1 a 12 do ano de referência. Quando a energia vem separada em **ponta** (`ENE_P_xx`) e **fora de ponta** (`ENE_F_xx`), como na alta tensão, as duas são somadas.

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
| Caxias do Sul (RS) | RGE original (397) até 2018; RGE (396) depois da fusão de 2019 |
| Campina Grande (PB) | Energisa Borborema (6611) até 2022; Energisa Paraíba (6600) depois |
| Planaltina (DF) | **sem dado próprio** |

Planaltina é uma região administrativa do DF, não um município. O DF inteiro tem um só código IBGE (5300108), então, na BDGD, o consumo de Planaltina está dentro do de **Brasília**, que representa todo o DF. Ficam 53 cidades com energia.

## Anos disponíveis

Consulta ao catálogo em 28/11/2026, para as distribuidoras do projeto:

- quase todas têm de **2016 a 2025**, mas **2016 não é usado** (ver abaixo);
- Energisa Acre, Amazonas Energia, Energisa Rondônia e Roraima Energia começam em **2019**;
- CEA Equatorial (AP) começa em **2022**;
- a Cemig (MG) não tem **2019**;
- a Equatorial Alagoas não tem **2017–2018**;
- a Energisa Borborema vai **até 2022**.

**Volume (2017–2025):** 260 arquivos, cerca de **214 GB** de download. O maior arquivo tem 4,2 GB (Cemig), e esse é o pico de uso do disco.

### Por que 2016 ficou de fora

Os arquivos de 2016 usam o modelo antigo da BDGD (versão **M6**). Nele, as tabelas de unidades consumidoras se chamam `UC_BT_tab`, `UC_MT_tab` e `UC_AT_tab` e **não têm a coluna `MUN`**. O município só pode ser descoberto pela localização: a UC aponta para um ramal (`RAM_LIG`), que aponta para um ponto da rede (`PON_NOT`), que só tem coordenadas. Seria preciso cruzar milhões de pontos com os polígonos dos municípios. Além disso, 2016 não tem a tabela de iluminação pública (`PIP`). Por isso, `config.ANOS_BDGD` começa em 2017.

### Vigência das distribuidoras

Quando a distribuidora de uma cidade mudou no período, `config.VIGENCIA` diz em que anos cada uma vale. Fora desses anos, o arquivo nem é baixado para a cidade, e qualquer consumo com o código da cidade nele é descartado:

- **Caxias do Sul:** RGE original (397) até 2018; RGE (396) a partir de 2019. Antes da fusão, o arquivo do código 396 (a RGE Sul) não incluía Caxias, que aparece no da RGE original (397).
- **Campina Grande:** Energisa Borborema (6611) até 2022; Energisa Paraíba (6600) a partir de 2023. Antes disso, o arquivo da Energisa Paraíba trazia **1 UC** cadastrada com o código de Campina Grande, que agora é descartada.

### Arquivos com problema na fonte

Depois da coleta, uma varredura comparou o consumo anual e o número de UCs de cada cidade com a mediana dos seus anos. Sete arquivos ficaram muito fora do padrão e foram baixados de novo para investigação (28/11/2026). Em todos, o catálogo da ANEEL só tem essa versão anual.

| Arquivo | O que havia | Tratamento |
| --- | --- | --- |
| Celesc 2023 (Florianópolis, Joinville) | `MUN` no formato de 6 dígitos com zero à esquerda | **recuperado**, com o filtro ajustado |
| Neoenergia Cosern 2022 (Natal, Mossoró) | consumo do estado normal, mas códigos de município trocados (Natal não aparece; só 81 códigos para os 167 municípios do RN) | ano invalidado |
| Enel SP 2020 (São Paulo) | 7,7 milhões de UCs com o mesmo código de preenchimento (`0000035`) | ano invalidado |
| Amazonas Energia 2019 (Manaus) | nº de UCs normal, mas o consumo de Manaus no ano é cerca de 1/4 do dos outros anos | ano invalidado |
| Equatorial PI 2017 (Teresina, Parnaíba) | `MUN` vazio em todas as UCs e energia só em 4 meses | ano invalidado |
| Equatorial PI 2018 (Teresina, Parnaíba) | só ~129 mil UCs no estado (cerca de 1/10 do normal) | ano invalidado |
| Roraima Energia 2019 (Boa Vista, Rorainópolis) | janeiro, novembro e dezembro quase zerados | meses tratados pelas regras mensais |

Os anos invalidados são anulados pela regra de **ano incompleto** do pré-processamento (ver `preprocessamento_integracao.md`), que também protege contra casos parecidos no futuro.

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
