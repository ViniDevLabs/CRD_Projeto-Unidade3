# Pré-processamento e integração

Passos 3 (`src/3_preprocessar.py`) e 4 (`src/4_integrar.py`), de responsabilidade do Vinícius. O notebook `notebooks/preprocessamento_integracao.ipynb` mostra cada etapa com tabelas e um gráfico de distribuição; os gráficos de resultados ficam no passo 5 (`resultados.md`). Todas as contagens ficam em `reports/qualidade_dados.csv`.

**Período de análise:** 2017-01 a 2025-12 (`config.PERIODO_ANALISE`). É a interseção entre o clima (2016-01 a 2026-11) e a BDGD usada (2017 a 2025; 2016 ficou de fora, ver `coleta_energia_bdgd.md`).

## Passo 3 — Energia

1. **Duplicatas.**
   - Linhas idênticas são removidas.
   - A chave (ano, distribuidora, cidade, tensão, subclasse) precisa ser única.
   - Uma cidade atendida por **duas distribuidoras** no mesmo ano é legítima, e os consumos são somados. Na prática, com a vigência de `config.VIGENCIA`, isso não acontece nas cidades do projeto.
2. **Formato longo.** O `melt` transforma as colunas `kwh_01..kwh_12` em uma linha por mês, com `ano_mes = AAAA-MM`. As classes viram 4 grupos: **residencial**, **comercial**, **industrial** e **outros** (rural, poder público, serviço público, iluminação pública, consumo próprio e não informado). O resultado é uma linha por cidade × mês.
3. **UCs residenciais.** É o número de UCs residenciais com consumo no ano, repetido em cada mês, e serve para calcular **`kwh_residencial_por_uc`**. Esse indicador neutraliza o crescimento da base de clientes e o tamanho da cidade.
4. **Anos incompletos na fonte.** Para cada cidade e ano, o consumo anual e as UCs residenciais são comparados com a **mediana dos anos da própria cidade**. Se algum dos dois ficar fora de **50%–200%** (`FAIXA_ANO_VALIDO`), os 12 meses daquele ano viram ausentes: o arquivo da BDGD daquele ano veio incompleto ou com códigos errados. Nos dados de 28/11/2026, foram 7 cidade-anos: Manaus 2019, Natal e Mossoró 2022, São Paulo 2020, Teresina 2017 e 2018, e Parnaíba 2018 (causas em `coleta_energia_bdgd.md`).
5. **Grade completa.** Toda cidade recebe todos os meses do período, então os anos sem arquivo da BDGD (ou invalidados) aparecem como lacunas explícitas.
6. **Nulos mascarados.** Na extração, energia ausente virou 0. Por isso, consumo **≤ 0** no total de uma cidade (ou num grupo) é tratado como ausente.
7. **Outliers.** O consumo cresce ao longo dos anos. Um IQR sobre os valores brutos marcaria os primeiros anos como "baixos" só por causa da tendência. Por isso:
   - calcula-se a **razão entre cada mês e a mediana móvel centrada de 13 meses** da própria série;
   - aplica-se o **IQR (1,5 × IQR)** sobre essa razão, por cidade e grupo;
   - uma **queda** só é tratada como erro de medição ou faturamento se, além de ficar abaixo do limite do IQR, deixar o mês **abaixo de 50% do normal da época** (`QUEDA_MINIMA_ERRO`); nesse caso vira ausente e pode ser interpolada. Sem essa segunda condição, o IQR (que fica estreito em séries suaves) anulava variação real, como o inverno e a queda do comércio na pandemia de 2020;
   - **valores acima do limite** são **mantidos** e marcados em `energia_outlier_alto` (residencial e comercial), porque podem ser picos reais, como uma onda de calor.
8. **Imputação.** Interpolação linear **só em lacunas internas de até 2 meses** seguidos, marcada em `energia_imputada`. Lacunas maiores, como um ano inteiro sem arquivo, continuam vazias.
9. `kwh_total` é a soma dos 4 grupos, e fica vazio se algum grupo estiver vazio.

## Passo 3 — Clima

1. **Duplicatas.** A chave (uf, cidade, mês) precisa ser única.
2. **Meses incompletos.** Meses com `n_dias` menor que o número de dias do mês são removidos. Só 2026-11 cai nessa regra (23 dias).
3. **Período.** Ficam só os meses de 2017-01 a 2025-12.
4. **Limites físicos.** Valores fora de faixas plausíveis viram ausentes; até agora não houve nenhum. As faixas são:
   - temperatura média de −10 a 45 °C, máxima de −10 a 50 °C e mínima de −15 a 40 °C;
   - umidade de 0 a 100 %;
   - precipitação de 0 a 2.000 mm/mês.
5. **Imputação.** Lacunas de 1 mês são interpoladas e marcadas em `clima_imputado`.
6. **Extremos.** O IQR da temperatura média é calculado por cidade **e por mês do calendário**, para comparar janeiro com janeiro e respeitar a sazonalidade. Os extremos são **marcados** em `clima_outlier`, **não removidos**, porque ondas de calor e anos de El Niño são justamente o fenômeno estudado.

## Passo 4 — Integração

1. **Planaltina (DF)** é retirada antes da junção. É região administrativa, sem código IBGE próprio, então não há consumo municipal para cruzar (ver `coleta_energia_bdgd.md`).
2. **Validação das chaves** dos dois lados:
   - `cod_ibge` com 7 dígitos;
   - `ano_mes` no formato `AAAA-MM`;
   - nenhuma chave (`cod_ibge`, `ano_mes`) vazia ou repetida.
3. **Diagnóstico.** Um `merge(how="outer", indicator=True)` conta o que existe nas duas bases, só na energia e só no clima.
4. **Junção final.** `merge(how="inner", validate="one_to_one")`. O pandas interrompe se houver chave repetida, e o número de linhas é conferido contra o diagnóstico. O *inner* foi escolhido porque um mês sem um dos lados não responde à pergunta (temperatura × consumo); a perda fica registrada no relatório.
5. Linhas sem `kwh_total` ou sem `temp_media_c` são removidas e contadas.
6. **Enriquecimento** com `ano`, `mes`, `estacao` (hemisfério sul: verão = dez–fev), `regiao` e `capital`.

Saída: `data/processed/energia_clima_cidade_mensal.csv`. As colunas estão descritas em `dicionario_dados.md`.
