# Resultados

Passo 5 do pipeline: `src/5_gerar_graficos.py`, de responsabilidade da Mariana. As explicações detalhadas de cada gráfico, com as figuras e as tabelas, estão no notebook `notebooks/resultados.ipynb`, que reutiliza as funções do script.

## Como rodar

```bash
.venv/bin/python src/5_gerar_graficos.py
```

O script lê `data/processed/energia_clima_cidade_mensal.csv`, a saída do passo 4, e grava as 12 figuras em `reports/figuras/`. Cada gráfico é uma função `grafico_*` que devolve a figura sem salvar, o que permite ao notebook exibi-las sem gravar nada.

## Métrica e método

- **Consumo por casa (`kwh_residencial_por_uc`)**, e não o consumo total: o total depende do tamanho da cidade, e o consumo por casa permite comparar cidades e anos.
- **Correlação dentro de cada cidade:** para cada cidade, a correlação de Pearson entre a temperatura média do mês e o consumo por casa, ao longo dos meses disponíveis (`correlacao_por_cidade`). Misturar as cidades confundiria diferenças de nível (renda, tarifa, tamanho das casas) com o efeito do clima: misturadas, a correlação cai para cerca de 0,30.
- **Médias por região:** primeiro a média de cada cidade e depois a média das cidades da região (`media_por_regiao`), para que cada cidade pese igual.

## Figuras

| Arquivo | O que mostra | Como é calculado |
| --- | --- | --- |
| `01_boxplot_regioes.png` | distribuição do consumo por casa e da temperatura, por região | todas as cidades-mês, agrupadas por região |
| `02_evolucao_anual_regioes.png` | consumo por casa ao longo dos anos, por região | média por cidade e ano e, depois, por região |
| `03_dispersao_correlacao_paineis.png` | temperatura × consumo por casa, um painel por região | curva de 2º grau (`np.polyfit`) sobre todas as cidades-mês da região |
| `04_dispersao_padronizada_cidades.png` | desvio da temperatura × desvio do consumo | cada valor menos a média da própria cidade |
| `05a_sazonalidade_natal_caxias.png` | média de cada mês do ano numa cidade quente (Natal) e numa fria (Caxias do Sul) | média de todos os janeiros, fevereiros etc. de 2017 a 2025 |
| `05b_serie_natal.png` | temperatura e consumo de Natal mês a mês | série da cidade; meses sem dado ficam como lacuna |
| `06_sazonalidade_por_regiao_normalizada.png` | formato da sazonalidade de cada região | consumo do mês ÷ média anual da região × 100 |
| `07_correlacao_por_regiao.png` | distribuição das correlações das cidades, por região | boxplot das correlações de cada cidade |
| `08_correlacao_por_temperatura.png` | correlação de cada cidade × temperatura média dela | correlação da cidade cruzada com o seu clima típico |
| `A1_dispersao_temperatura_consumo.png` | todas as cidades-mês, cor e marcador por região | dados sem transformação |
| `A2_correlacao_cidades.png` | as 10 maiores e as 10 menores correlações | ranking das correlações |
| `A3_sazonalidade_por_regiao.png` | consumo por casa de cada mês do ano, por região, em kWh | média por cidade e mês e, depois, por região |

As figuras de `01` a `08` contam a análise em sequência, e as `A1`–`A3` são apêndices.

## Principais resultados

| Região | Cidades | Correlação (mediana) | kWh a mais por casa a cada +1 °C (mediana) |
| --- | --- | --- | --- |
| Norte | 14 | 0,62 | 18,7 |
| Nordeste | 18 | 0,64 | 9,3 |
| Centro-Oeste | 7 | 0,67 | 8,2 |
| Sudeste | 8 | 0,72 | 6,1 |
| Sul | 6 | 0,53 | 4,4 |

- Em **51 das 53 cidades**, o consumo por casa é maior nos meses mais quentes.
- O **efeito por grau** é maior no Norte: cerca de 32 kWh por casa por grau em Manaus e Macapá.
- **Retirando a diferença entre cidades** (figura 04), a correlação entre os desvios de temperatura e de consumo é de ~0,52, contra ~0,30 com os dados brutos misturados.
- **Cidades frias:** em Caxias do Sul a correlação é negativa (−0,70), com pico de consumo em junho e julho; em Curitiba ela é nula (−0,01). As três cidades com média abaixo de 20 °C (essas duas e São Paulo, 0,26) têm as menores correlações. Acima de 20 °C não há uma tendência clara (figura 08).
- **Sazonalidade** (figura 06): pico em outubro no Norte e no Centro-Oeste, em dezembro no Nordeste e em março no Sudeste e no Sul. No Centro-Oeste, o consumo do mês de pico é cerca de 1/3 maior que o do mês de vale.
- **Tendência** (figura 02): o consumo por casa subiu em todas as regiões em 2023–2025, período que inclui as ondas de calor do El Niño de 2023–24.

## Cuidados de interpretação

- **Correlação não prova causa.** Renda, tarifa, equipamentos e a pandemia de 2020 também influenciam o consumo.
- A explicação do pico de inverno no Sul (aquecimento e chuveiro elétrico) é **hipótese**: o dataset não mede o uso de aparelhos.
- A curva da figura 03 mistura cidades de níveis diferentes; a figura 04 é a leitura mais fiel do efeito do clima.
- Algumas cidades não têm todos os anos: há BDGD não publicada e anos anulados por erro na fonte (ver `coleta_energia_bdgd.md`). Por isso, as médias regionais de anos diferentes podem reunir conjuntos de cidades diferentes.
- O mês do consumo segue o ciclo de leitura da conta de luz, e o clima é de reanálise (modelo), não de uma estação meteorológica na cidade.
