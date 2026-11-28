# Dicionário de dados — `data/processed/energia_clima_cidade_mensal.csv`

Cada linha é uma **cidade × mês** com clima e consumo de energia disponíveis, entre 2017-01 e 2025-12. O CSV usa `,` como separador e `.` como decimal, com codificação UTF-8 (com BOM). A chave única é (`cod_ibge`, `ano_mes`).

| Coluna | Tipo | Unidade | Descrição | Fonte |
| --- | --- | --- | --- | --- |
| `cod_ibge` | texto (7 dígitos) | — | código IBGE do município | IBGE |
| `cidade` | texto | — | nome da cidade | — |
| `uf` | texto | — | sigla do estado | — |
| `regiao` | texto | — | Norte, Nordeste, Centro-Oeste, Sudeste ou Sul | — |
| `capital` | booleano | — | `True` se for a capital da UF | — |
| `ano_mes` | texto `AAAA-MM` | — | mês de referência | — |
| `ano`, `mes` | inteiro | — | ano e mês (1–12) | — |
| `estacao` | texto | — | estação do ano no hemisfério sul (verão = dez–fev) | — |
| `temp_media_c` | número | °C | média das temperaturas médias diárias do mês | Open-Meteo |
| `temp_max_c` | número | °C | maior temperatura máxima diária do mês | Open-Meteo |
| `temp_min_c` | número | °C | menor temperatura mínima diária do mês | Open-Meteo |
| `umidade_media_pct` | número | % | umidade relativa média do mês | Open-Meteo |
| `precipitacao_mm` | número | mm | chuva acumulada no mês | Open-Meteo |
| `kwh_residencial` | número | kWh | consumo da classe residencial no mês | BDGD |
| `kwh_comercial` | número | kWh | consumo da classe comercial | BDGD |
| `kwh_industrial` | número | kWh | consumo da classe industrial | BDGD |
| `kwh_outros` | número | kWh | rural, poder público, serviço público, iluminação pública, consumo próprio e não informado | BDGD |
| `kwh_total` | número | kWh | soma dos quatro grupos | BDGD |
| `ucs_residenciais` | número (contagem; gravado como `25604.0`) | UCs | unidades consumidoras residenciais com consumo no ano (mesmo valor nos 12 meses) | BDGD |
| `kwh_residencial_por_uc` | número | kWh/UC/mês | `kwh_residencial / ucs_residenciais`; indicador recomendado para comparar cidades e anos | derivado |
| `energia_imputada` | booleano | — | algum grupo de consumo do mês foi interpolado (lacuna de até 2 meses) | tratamento |
| `energia_outlier_alto` | booleano | — | pico de consumo residencial ou comercial fora do padrão da série (mantido) | tratamento |
| `clima_imputado` | booleano | — | alguma variável de clima do mês foi interpolada | tratamento |
| `clima_outlier` | booleano | — | temperatura média extrema para aquele mês do calendário na cidade (mantida) | tratamento |

Observações:

- O consumo de **Brasília** representa todo o DF, que é um único município. **Planaltina** não aparece, porque não tem consumo próprio.
- Há cidades sem alguns anos, porque a BDGD não foi publicada (AC, AM, RO e RR antes de 2019, AP antes de 2022, MG em 2019 e AL em 2017–2018) ou porque o arquivo do ano veio incompleto da fonte e foi anulado (Manaus 2019, São Paulo 2020, Natal e Mossoró 2022, Teresina 2017 e 2018, Parnaíba 2018). A lista completa está em `docs/coleta_energia_bdgd.md`.
- O mês de consumo segue o ciclo de faturamento da distribuidora, que não coincide exatamente com o mês civil do clima.
