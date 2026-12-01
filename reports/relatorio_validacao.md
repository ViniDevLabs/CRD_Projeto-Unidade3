# Relatório de Validação e Auditoria de Qualidade

Gerado automaticamente por `src/6_validar_dados.py` sobre `data/processed/energia_clima_cidade_mensal.csv`.

- **Total de registros auditados:** 5.236
- **Período coberto:** `2017-01` a `2025-12`
- **Municípios cobertos:** 53 cidades (27 UFs)
- **Resultado geral:** 11/11 verificações aprovadas

## Resumo das Verificações

| Dimensão | Verificação | Status | Detalhes |
| --- | --- | --- | --- |
| Validade | Esquema de colunas esperado | **APROVADO** | 25 colunas presentes; faltando=[] |
| Completude | Ausência de valores nulos/vazios/mascarados no dataset final | **APROVADO** | Total de células nulas=0 |
| Unicidade | Chave primária composta (cod_ibge, ano_mes) | **APROVADO** | 5236 registros únicos; duplicatas=0 |
| Consistência | Cobertura municipal (53 municípios, sem Planaltina/DF) | **APROVADO** | 53 municípios distintos (27 UFs); Planaltina presente=False |
| Validade | Formatação de chaves (IBGE 7 dígitos e ano_mes AAAA-MM) | **APROVADO** | IBGE válido=True; ano_mes válido=True |
| Precisão | Limites e ordenação térmica (T_min <= T_media <= T_max) | **APROVADO** | Min=-3.40°C, Max=42.50°C, ordem=True |
| Precisão | Domínio físico de umidade (0–100%) e precipitação (>= 0 mm) | **APROVADO** | Umidade [26.7%, 94.3%]; Chuva máx=739.4 mm |
| Consistência | Positividade e soma das classes igual a kwh_total | **APROVADO** | Todos > 0=True; diferença máxima da soma=0.0010 kWh |
| Consistência | Cálculo de kwh_residencial_por_uc = kwh_residencial / ucs_residenciais | **APROVADO** | Diferença máxima de arredondamento=0.0050 kWh/UC |
| Reconciliação | Cruzamento Origem x Destino (interseção de chaves e soma de kWh) | **APROVADO** | Linhas esperadas=5236, obtidas=5236; divergência kWh=0.00000000% |
| Rastreabilidade | Sinalização de imputações e outliers preservados no dataset final | **APROVADO** | energia_imputada=22, energia_outlier_alto=97, clima_imputado=0, clima_outlier=248 |

## Cobertura por Região

| Região | Cidades | Registros (cidade-mês) | Consumo Residencial Médio (kWh/UC) | Temperatura Média (°C) |
| --- | --- | --- | --- | --- |
| Centro-Oeste | 7 | 756 | 204.29 | 24.04 |
| Nordeste | 18 | 1818 | 157.24 | 25.82 |
| Norte | 14 | 1186 | 231.60 | 26.66 |
| Sudeste | 8 | 828 | 179.52 | 22.70 |
| Sul | 6 | 648 | 201.71 | 19.69 |

## Inspeção de Valores Extremos (Sanity Check)

### Top 5 maiores consumos residenciais por UC (kWh/UC)

| Cidade | UF | Mês | Temp. Média (°C) | kWh/UC | Outlier Alto? |
| --- | --- | --- | --- | --- | --- |
| Boa Vista | RR | 2024-11 | 30.09 | 495.58 | True |
| Boa Vista | RR | 2024-04 | 28.93 | 481.68 | False |
| Boa Vista | RR | 2024-12 | 29.35 | 475.48 | False |
| Boa Vista | RR | 2024-10 | 30.23 | 472.66 | False |
| Boa Vista | RR | 2023-10 | 30.17 | 466.62 | False |

### Top 5 maiores temperaturas máximas mensais (°C)

| Cidade | UF | Mês | Temp. Máx (°C) | Temp. Média (°C) | kWh/UC |
| --- | --- | --- | --- | --- | --- |
| Cuiabá | MT | 2020-09 | 42.50 | 30.99 | 276.30 |
| Cachoeiro de Itapemirim | ES | 2023-11 | 42.20 | 27.38 | 192.00 |
| Cachoeiro de Itapemirim | ES | 2019-11 | 42.10 | 25.28 | 168.37 |
| Cuiabá | MT | 2020-10 | 41.90 | 31.27 | 331.92 |
| Cuiabá | MT | 2024-09 | 41.70 | 31.63 | 287.05 |
