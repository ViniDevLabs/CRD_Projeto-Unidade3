# Validação e Garantia de Qualidade dos Dados

Esta etapa audita de forma independente o dataset final integrado (`data/processed/energia_clima_cidade_mensal.csv`) para garantir que a coleta, o pré-processamento e a integração produziram uma base confiável para análise.

## Como executar

O script `src/6_validar_dados.py` usa apenas a biblioteca padrão do Python (`csv`, `re`, `pathlib`, `collections`), garantindo execução rápida e independente de bibliotecas externas:

```bash
.venv/bin/python src/6_validar_dados.py
```

Como não depende de bibliotecas externas, ele também roda com qualquer Python 3.10 ou mais novo, fora do ambiente virtual.

A execução imprime o checklist de auditoria no terminal, retorna código de saída diferente de zero em caso de falha e gera o relatório detalhado em `reports/relatorio_validacao.md`.

## Dimensões de qualidade auditadas

A validação cobre seis pilares aplicados aos 5.236 registros finais (53 municípios × meses disponíveis entre 2017 e 2025):

| Dimensão | Critério verificado | Resultado da auditoria |
| --- | --- | --- |
| **Validade** | Esquema exato de 25 colunas; códigos IBGE com 7 dígitos (`^\d{7}$`); datas no padrão `AAAA-MM`. | **Aprovado** (25/25 colunas; 100% das chaves válidas) |
| **Completude** | Ausência de valores ausentes (`NaN`), células vazias ou nulos mascarados (`?`, `NA`, `null`) no dataset final. | **Aprovado** (0 células nulas) |
| **Unicidade** | Integridade da chave primária composta `(cod_ibge, ano_mes)`, sem registros duplicados após o `merge`. | **Aprovado** (5.236 chaves únicas; 0 duplicatas) |
| **Precisão** | Limites físicos plausíveis para o Brasil (-10 °C a 48 °C), ordenação T_min ≤ T_média ≤ T_max, umidade entre 0% e 100% e precipitação ≥ 0 mm. | **Aprovado** (T entre -3,40 °C e 42,50 °C; umidade entre 26,7% e 94,3%; chuva máx. 739,4 mm) |
| **Consistência** | Presença exata dos 53 municípios esperados (exclusão confirmada de Planaltina/DF); positividade das variáveis de energia; soma das classes igual a `kwh_total`; validação de `kwh_residencial_por_uc = kwh_residencial / ucs_residenciais`. | **Aprovado** (53 municípios em 27 UFs; diferença máxima de arredondamento de 0,0010 kWh na soma e 0,0050 kWh/UC na razão) |
| **Reconciliação (Origem × Destino)** | Cruzamento entre as bases intermediárias tratadas (`energia_mensal_tratada.csv` e `clima_mensal_tratado.csv`) e o dataset integrado final. | **Aprovado** (5.236 linhas esperadas = 5.236 obtidas; divergência de kWh = 0,00000000%) |

## Rastreabilidade de imputações e outliers

Em vez de ocultar intervenções do pré-processamento, o dataset preserva flags booleanas auditadas no passo 6:

- **Energia imputada (`energia_imputada`):** 22 registros (lacunas curtas de 1 a 2 meses preenchidas por interpolação linear).
- **Outliers altos de energia (`energia_outlier_alto`):** 97 registros preservados e sinalizados (picos reais de consumo, como ondas de calor).
- **Clima imputado (`clima_imputado`):** 0 registros (série meteorológica completa).
- **Outliers climáticos (`clima_outlier`):** 248 registros preservados e sinalizados (anomalias térmicas em relação ao mesmo mês dos demais anos). O `reports/qualidade_dados.csv` conta 272 porque mede a base de clima tratada, com as 54 cidades: saem 3 de Planaltina, que não tem consumo, e 21 de meses sem consumo, removidos na integração.

Os detalhes de cobertura por região e a inspeção dos maiores extremos de consumo e temperatura (*sanity check*) estão consolidados em [reports/relatorio_validacao.md](../reports/relatorio_validacao.md).