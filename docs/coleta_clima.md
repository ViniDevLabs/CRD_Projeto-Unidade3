# Coleta de clima — Open-Meteo

Passo 2 do pipeline (`src/2_coletar_clima.py`). A coleta foi feita originalmente pelo Felipe num notebook do Colab (commit `ef971ac`). Depois virou script, mantendo a mesma API, as mesmas variáveis, as mesmas cidades e as mesmas regras de agregação.

## Fonte

**Open-Meteo, Historical Weather API:** `GET https://archive-api.open-meteo.com/v1/archive`.

- Os dados vêm de reanálise meteorológica (modelos ERA5 do Copernicus/ECMWF).
- O acesso é gratuito para uso não comercial, sem chave, e os dados estão sob licença CC BY 4.0, com atribuição ao Open-Meteo.
- A API tem limites de requisições por minuto, hora e dia. A coleta faz só 54 requisições, uma por cidade cobrindo o período inteiro.

**Método de coleta:** **API REST** com requisições `GET` e resposta em JSON.

## Cidades

São a capital e uma cidade importante do interior em cada UF, escolhidas pelo Felipe: 54 cidades. As coordenadas ficam em `config.CIDADES`, a mesma tabela que define as cidades da coleta de energia.

Planaltina (DF) é uma região administrativa, não um município. Ela tem clima, mas não tem consumo próprio na BDGD (ver `coleta_energia_bdgd.md`).

## Parâmetros da requisição

| Parâmetro | Valor |
| --- | --- |
| `latitude`, `longitude` | coordenadas da cidade |
| `start_date`, `end_date` | `config.PERIODO_CLIMA` = 2016-01-01 a 2026-11-23 |
| `daily` | as 5 variáveis abaixo |
| `timezone` | `auto` (dias no fuso local da cidade) |

O período é **fixo** para a coleta ser reprodutível. A data final é a da coleta do Felipe (o dia da coleta menos 5 dias, porque a API histórica tem alguns dias de atraso).

## Variáveis

| Variável da API | Coluna | Unidade | Agregação mensal |
| --- | --- | --- | --- |
| `temperature_2m_mean` | `temp_media_c` | °C | média dos dias |
| `temperature_2m_max` | `temp_max_c` | °C | máxima do mês |
| `temperature_2m_min` | `temp_min_c` | °C | mínima do mês |
| `relative_humidity_2m_mean` | `umidade_media_pct` | % | média dos dias |
| `precipitation_sum` | `precipitacao_mm` | mm | soma do mês |

## Boas práticas na coleta

- Pausa de 1,5 s entre requisições.
- **robots.txt** (verificado em 28/11/2026): `archive-api.open-meteo.com` tem `Disallow: /`, regra voltada a robôs de busca que rastreiam páginas. O projeto faz o uso documentado da API, que os termos do Open-Meteo permitem de graça para fins não comerciais (citam uso educacional), com limites de 600 requisições por minuto, 5.000 por hora e 10.000 por dia. A coleta fez 54.
- Se a API responder **HTTP 429** (limite atingido), o script espera o tempo indicado em `Retry-After` (ou 65 s) e tenta de novo. Outras falhas levam a novas tentativas, até 4 no total, com espera crescente (5 s, 10 s, 15 s).
- UFs que já têm arquivo em `data/raw/clima/` **não são consultadas de novo**. Como os dados do Felipe estão versionados, rodar o passo 2 não faz nenhuma chamada à API. Para coletar de novo, use `--recoletar`.

## Saídas

- **`data/raw/clima/clima_<UF>.csv`:** diário, com as colunas `uf, cidade, data, temp_media_c, temp_max_c, temp_min_c, umidade_media_pct, precipitacao_mm`.
- **`data/interim/clima_mensal.csv`:** mensal, uma linha por cidade × mês, com as colunas `uf, cidade, cod_ibge, capital, ano_mes, n_dias`, mais as 5 variáveis. `n_dias` é o número de dias com temperatura no mês.

## Qualidade (conferida em 28/11/2026)

- 54 cidades × 3.980 dias, sem nulos e sem datas duplicadas.
- Faixas plausíveis:
  - temperatura média entre 1,0 e 35,0 °C;
  - máxima de até 42,5 °C e mínima de até −3,6 °C;
  - umidade entre 15 e 100 %;
  - precipitação de 0 a 288,5 mm/dia.
- O único mês incompleto é **2026-11** (23 dias), que o pré-processamento descarta.
- **Regressão:** o mensal gerado pelo script é idêntico ao mensal original do Felipe nas 7.074 linhas e 5 variáveis.
