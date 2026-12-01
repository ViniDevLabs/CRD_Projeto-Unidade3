# Visão geral do projeto (para quem está chegando)

Este guia explica, do zero, como o projeto coleta, limpa e junta os dados. Não precisa conhecer o código: os detalhes técnicos estão nos outros documentos de `docs/`, indicados ao longo do texto.

## A pergunta

Quando faz mais calor, as pessoas gastam mais energia, por exemplo com ar-condicionado e ventilador? Para responder, precisamos de duas informações, **mês a mês e para as mesmas cidades**:

- quanta energia cada cidade consumiu;
- qual foi a temperatura nessa cidade.

O projeto **constrói a base de dados** que permite responder a essa pergunta. O trabalho é coletar, limpar e juntar os dados, para depois partir para a análise.

## Visão geral

São 6 passos, cada um num script da pasta `src/`:

```text
 Passo 1 (Yago)            Passo 2 (Felipe)
 Energia: ANEEL            Clima: Open-Meteo
 download de arquivos      API REST (JSON)
        │                         │
        ▼                         ▼
 consumo por cidade         clima por cidade
 e ano (meses em colunas)   e mês
        │                         │
        └──────────┬──────────────┘
                   ▼
        Passo 3 (Vinícius): pré-processamento
        limpa e padroniza cada base
                   ▼
        Passo 4 (Vinícius): integração
        junta as duas por (cidade, mês)
                   ▼
        dataset final: 1 linha = 1 cidade em 1 mês
                   ▼
        Passo 5 (Mariana): gráficos e resultados
                   ▼
        Passo 6 (Lucas): validação
        audita o dataset final (11 verificações)
```

O arquivo `src/config.py` guarda o que é comum a todos os passos: a lista das **54 cidades**, as pastas e os períodos.

## Alguns termos antes de começar

| Termo | O que é |
| --- | --- |
| **API** | Um "balcão de atendimento" de um site para programas. Você faz um pedido por um endereço web com parâmetros e recebe os dados prontos, geralmente em JSON. |
| **JSON** | Formato de texto para dados estruturados, como `{"temperatura": [26.8, 27.0]}`. |
| **CSV** | Uma tabela em texto: cada linha é um registro e as colunas são separadas por vírgula. Abre no Excel e no pandas. |
| **Distribuidora** | A empresa que entrega energia na sua casa, como a Neoenergia Cosern no RN. |
| **UC (unidade consumidora)** | Cada "relógio de luz": uma casa, uma loja, uma fábrica. |
| **kWh** | A unidade de consumo de energia que aparece na conta de luz. 1 GWh = 1 milhão de kWh. |
| **Código IBGE** | Número de 7 dígitos que identifica cada município (Natal = 2408102). É a "chave" que permite cruzar bases diferentes. |

## As cidades

O Felipe escolheu **a capital e uma cidade importante do interior de cada estado**: 27 × 2 = 54 cidades (Natal e Mossoró, Recife e Caruaru…). Essa escolha manda em tudo: a energia é coletada **só para essas cidades**.

## Passo 1: energia (método 1, download de arquivos)

**De onde vem:** da **BDGD** (Base de Dados Geográfica da Distribuidora). Por regra da ANEEL, a agência que regula o setor elétrico, toda distribuidora entrega uma vez por ano um arquivo com **cada unidade consumidora** que atende: o município, o tipo de cliente e quantos kWh consumiu em cada mês. A ANEEL publica esses arquivos no seu portal de dados abertos.

**Formato:** um *File Geodatabase* (`.gdb`), formato de banco de dados geográfico usado em mapas, compactado em `.zip`. Cada arquivo tem de ~0,05 a 4,2 GB, porque guarda milhões de UCs e toda a rede elétrica. Dentro dele há várias tabelas; usamos 4:

- **UCBT:** baixa tensão (casas e comércio pequeno);
- **UCMT:** média tensão;
- **UCAT:** alta tensão (indústrias grandes);
- **PIP:** iluminação pública.

Em cada uma, usamos só 3 colunas:

- `MUN`: código IBGE do município;
- `CLAS_SUB`: tipo de cliente; o prefixo `RE` indica residencial, `CO` comercial, `IN` industrial;
- `ENE_01` a `ENE_12`: kWh de janeiro a dezembro.

**Como o script coleta:**

1. **Pergunta ao portal quais arquivos existem.** Ele consulta a API de busca do portal, que responde em JSON com cerca de 1.000 arquivos. O nome de cada arquivo diz a distribuidora e o ano, por exemplo `Neoenergia_Cosern_40_2024-12-31_...`. A API serve só para **localizar** os arquivos.
2. **Escolhe** o arquivo de cada distribuidora e ano. Quando há mais de uma versão, fica a última enviada.
3. **Baixa** o zip. Se a internet cair, a próxima tentativa continua do ponto em que parou, sem recomeçar do zero.
4. **Lê** o `.gdb` direto de dentro do zip, só as 3 colunas, em blocos de 500 mil linhas para não estourar a memória, e **guarda só as linhas das nossas cidades**.
5. **Soma** o consumo por cidade, tipo de cliente e mês. Nenhum cliente individual é gravado, o que atende à LGPD.
6. **Apaga o zip** e passa ao próximo. Por isso o disco nunca guarda mais que um arquivo, mesmo com cerca de 214 GB de download no total.

São 260 arquivos: 32 distribuidoras × 9 anos (2017 a 2025), menos os anos que não existem. O ano de 2016 ficou de fora porque, no modelo antigo da BDGD usado naquele ano, as unidades consumidoras não informam o município.

**Resultado:** `data/interim/consumo_bdgd_cidades.csv`, uma tabela com uma linha por ano × cidade × nível de tensão × subclasse de cliente e uma coluna para cada mês:

```text
ano  cidade  nivel_tensao  classe       clas_sub  kwh_01      kwh_02      ...  kwh_12
2024 Macapá  BT            Residencial  RE1       27.432.326  27.059.200  ...  31.228.337
```

Também sai um **manifesto** (`bdgd_arquivos_usados.csv`) com qual versão de cada arquivo foi usada, para alguém refazer exatamente o mesmo trabalho.

Detalhes: [coleta_energia_bdgd.md](coleta_energia_bdgd.md).

## Passo 2: clima (método 2, API REST)

**De onde vem:** do **Open-Meteo**, um serviço gratuito de dados meteorológicos. O histórico vem de "reanálise": modelos que reconstroem o clima do passado a partir de observações reais.

**Como o script coleta:** para cada cidade, faz um pedido (`GET`) a um endereço web com os parâmetros na própria URL:

```text
https://archive-api.open-meteo.com/v1/archive
   ?latitude=-5.79&longitude=-35.21          ← onde (Natal)
   &start_date=2016-01-01&end_date=2026-11-23 ← quando
   &daily=temperature_2m_mean,...             ← o quê
```

A API responde em JSON, um dia por posição da lista:

```json
{"daily": {"time": ["2016-01-01", "2016-01-02"], "temperature_2m_mean": [26.8, 26.8]}}
```

O script transforma essa resposta numa tabela e salva um CSV por estado (`data/raw/clima/clima_RN.csv`). Ele espera 1,5 segundo entre os pedidos, para não sobrecarregar o serviço. Se a API disser "calma, muitos pedidos" (erro 429), espera e tenta de novo.

**Variáveis coletadas:**

- temperatura média, máxima e mínima (°C);
- umidade (%);
- chuva (mm).

**De diário para mensal**, regra por variável:

- temperatura média do mês = **média** dos dias;
- máxima do mês = o **maior** valor;
- mínima do mês = o **menor** valor;
- chuva do mês = a **soma** dos dias.

O script também conta quantos dias o mês teve (`n_dias`). O resultado fica em `data/interim/clima_mensal.csv`.

Detalhes: [coleta_clima.md](coleta_clima.md).

## Passo 3: pré-processamento (limpeza)

Dados reais vêm com problemas. Cada um recebe um tratamento:

| Problema | Exemplo | Tratamento |
| --- | --- | --- |
| **Formato ruim para cruzar** | energia com os 12 meses em colunas | girar a tabela (`melt`) para 1 linha por cidade × mês |
| **Detalhe demais** | dezenas de subtipos de cliente | agrupar em residencial, comercial, industrial e outros |
| **Cidades de tamanhos diferentes** | São Paulo consome cerca de 260 vezes mais que Parintins | criar **kWh por UC residencial**, o consumo médio de cada casa, comparável entre cidades e anos |
| **Lacunas escondidas** | na extração, falta de dado virou **0**; um mês com 0 kWh numa cidade inteira é impossível | trocar 0 por "vazio" (nulo mascarado) |
| **Meses inteiros faltando** | Manaus não tem BDGD antes de 2019 | completar a grade cidade × mês, para a lacuna ficar visível, e não inventar dado |
| **Arquivo do ano incompleto na fonte** | São Paulo 2020: quase todas as UCs vieram com um código de município de preenchimento | se o consumo ou o nº de UCs do ano ficar fora de 50%–200% da mediana da cidade, o ano inteiro é anulado (7 casos) |
| **Valores estranhos (outliers)** | um mês com metade do consumo normal | ver abaixo |
| **Buracos curtos** | 1 ou 2 meses vazios no meio da série | interpolar (ligar os vizinhos por uma reta) e **marcar** que foi estimado |
| **Mês incompleto no clima** | novembro de 2026 tem só 23 dias | descartar |

**Sobre os outliers, porque é o ponto mais sutil:** a técnica clássica é o **IQR**, que marca o que fica muito longe do "miolo" dos dados (abaixo de Q1 − 1,5·IQR ou acima de Q3 + 1,5·IQR). Só que o consumo **cresce** com os anos. Aplicado direto, o IQR acharia que os primeiros anos são "baixos demais". A solução é comparar cada mês com a **mediana dos 13 meses em volta**, uma espécie de "normal da época", e aplicar o IQR sobre essa razão. Assim:

- **queda drástica** (abaixo do IQR **e** de menos da metade do normal; provável erro de leitura) → vira vazio e pode ser interpolada. Quedas menores, como o inverno ou o comércio na pandemia de 2020, são variação real e ficam;
- **pico fora do padrão** → é **mantido** e só marcado, porque pode ser uma onda de calor de verdade, exatamente o que queremos estudar.

No clima, as temperaturas extremas também são **só marcadas**. Elas são comparadas com o mesmo mês dos outros anos (janeiro com janeiro), porque o calor de janeiro é normal.

Tudo que foi removido, trocado ou estimado é **contado** em `reports/qualidade_dados.csv`. Assim dá para mostrar quantos problemas foram encontrados e tratados.

Detalhes: [preprocessamento_integracao.md](preprocessamento_integracao.md).

## Passo 4: integração (juntar as bases)

As duas tabelas têm agora o mesmo formato: **1 linha = 1 cidade em 1 mês**. Para juntá-las, usamos uma **chave**: o par (código IBGE, mês), como `(2408102, 2024-01)` para Natal em janeiro de 2024. É como fazer `PROCV` no Excel, só que nas duas direções.

Os cuidados são:

1. **Conferir as chaves antes:** o código tem 7 dígitos, o mês está no formato `AAAA-MM` e nenhuma combinação se repete.
2. **Diagnóstico:** quantas linhas existem nas duas bases, só na energia ou só no clima.
3. **Junção 1 para 1** (`merge` com `validate="one_to_one"`): se alguma chave estivesse repetida, o programa pararia com erro, em vez de duplicar linhas em silêncio.
4. Ficam só as linhas com **as duas informações**, porque um mês sem temperatura ou sem consumo não ajuda a responder à pergunta.
5. **Colunas de apoio:** região, estação do ano (verão = dezembro a fevereiro) e se a cidade é capital.

**Caso especial, Planaltina (DF):** ela não é um município, e sim uma região administrativa de Brasília. O DF inteiro tem um só código IBGE, então não existe consumo separado para ela. Planaltina tem clima, mas fica fora do resultado final.

**Resultado:** `data/processed/energia_clima_cidade_mensal.csv`, com até 53 cidades × 108 meses (2017 a 2025); nos dados de 28/11/2026, são 5.236 linhas. Uma linha fica assim:

```text
cidade=Macapá  mes=2024-01  estacao=Verão  temp_media_c=26.19  kwh_residencial_por_uc=332.81  ...
```

O significado de cada coluna está em [dicionario_dados.md](dicionario_dados.md).

## Passo 5: resultados (gráficos)

Com o dataset final pronto, o script `src/5_gerar_graficos.py` gera 12 gráficos em `reports/figuras/`, e o notebook `notebooks/resultados.ipynb` explica cada um. A ideia central é olhar a relação **dentro de cada cidade**: comparar os meses quentes e frios de uma mesma cidade, em vez de comparar cidades diferentes entre si.

O que eles mostram:

- Em **51 das 53 cidades**, as casas consomem mais nos meses mais quentes.
- O efeito é maior no Norte: cerca de 32 kWh a mais por casa no mês, para cada grau, em Manaus e Macapá.
- Nas cidades frias do Sul, a relação muda: em **Caxias do Sul**, o consumo sobe no **inverno**, e em Curitiba não há relação.
- Correlação não prova causa: renda, tarifa e outros fatores também influenciam o consumo.

Detalhes: [resultados.md](resultados.md).

## Passo 6: validação (auditoria da base final)

Por último, o script `src/6_validar_dados.py` confere o dataset final de forma independente: ele usa só a biblioteca padrão do Python, sem reaproveitar o código dos outros passos. São 11 verificações em seis dimensões:

- **validade:** as 25 colunas, o código IBGE com 7 dígitos e o mês no formato `AAAA-MM`;
- **completude:** nenhuma célula vazia ou nulo mascarado;
- **unicidade:** nenhuma chave (cidade, mês) repetida;
- **precisão:** temperaturas, umidade e chuva dentro de limites físicos, e mínima ≤ média ≤ máxima;
- **consistência:** as 53 cidades, sem Planaltina; consumo positivo; a soma das classes igual ao total; o consumo por UC recalculado;
- **reconciliação:** as linhas e o kWh do dataset final batem com as bases tratadas do passo 3.

O script também conta as marcações de imputação e de outliers que ficaram no dataset. A saída vai para o terminal e para `reports/relatorio_validacao.md`, e o script termina com erro se alguma verificação falhar. Detalhes: [validacao_qualidade.md](validacao_qualidade.md).

## Ética e reprodutibilidade

- **Ética:** só dados públicos e abertos; nenhum dado pessoal (tudo somado por cidade); pausas entre os pedidos; o script se identifica para os servidores.
- **Reprodutibilidade:** qualquer pessoa pode refazer tudo e chegar ao mesmo resultado:
  - versões das bibliotecas travadas (`requirements.txt`);
  - períodos fixos no código;
  - manifesto das versões da BDGD;
  - caminhos relativos;
  - dados intermediários versionados, para que ninguém precise baixar 214 GB.

## Onde olhar cada coisa

| Quero entender… | Abra |
| --- | --- |
| como instalar e rodar tudo | [README.md](../README.md) |
| a coleta de energia em detalhe | [coleta_energia_bdgd.md](coleta_energia_bdgd.md) |
| a coleta de clima | [coleta_clima.md](coleta_clima.md) |
| as regras de limpeza e integração | [preprocessamento_integracao.md](preprocessamento_integracao.md) |
| as colunas do resultado | [dicionario_dados.md](dicionario_dados.md) |
| a limpeza e a integração funcionando | [notebooks/preprocessamento_integracao.ipynb](../notebooks/preprocessamento_integracao.ipynb) |
| os resultados e o que cada gráfico mostra | [resultados.md](resultados.md) e [notebooks/resultados.ipynb](../notebooks/resultados.ipynb) |
| a auditoria de qualidade da base final | [validacao_qualidade.md](validacao_qualidade.md) e [reports/relatorio_validacao.md](../reports/relatorio_validacao.md) |

## Limitações

- O "mês" da conta de luz segue a data de leitura do relógio, e não exatamente o mês do calendário.
- Energia gerada em casa, por exemplo com painéis solares, não aparece como consumo.
- Algumas cidades começam mais tarde: o Norte em 2019, o Amapá em 2022. E 7 cidade-anos foram anulados porque o arquivo da fonte veio incompleto (ex.: São Paulo 2020, Natal 2022).
- O clima é de reanálise (modelo), não de uma estação meteorológica na cidade.
