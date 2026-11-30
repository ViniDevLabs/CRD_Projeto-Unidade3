"""Passo 5 — Gráficos de resultados a partir do dataset final.

Lê data/processed/energia_clima_cidade_mensal.csv e grava em reports/figuras/:
correlacao_cidades.png (maiores e menores correlações) e sazonalidade_natal_caxias.png.

Colunas do dataset: docs/dicionario_dados.md.
"""

from matplotlib.patches import Patch
import matplotlib.pyplot as plt
import pandas as pd
import numpy as np

import config

PASTA_FIGURAS = config.PASTA_REPORTS / "figuras"
CORES_REGIAO = { "Norte": "#257de0", "Nordeste": "#f47230", "Centro-Oeste": "#00b894", "Sudeste": "#f2a600", "Sul": "#ee7fac" }
MESES = [ "jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
REGIOES = ["Norte", "Nordeste", "Centro-Oeste", "Sudeste", "Sul"]
CIDADES_SAZONALIDADE = ["Natal", "Caxias do Sul"]  # uma quente e uma fria
EXTREMOS = 10  # quantas cidades mostrar em cada ponta do ranking


def correlacao_por_cidade(df):
    """Correlação entre temperatura e consumo por casa, calculada dentro de cada cidade."""
    linhas = []
    for (cod_ibge, cidade, uf, regiao), d in df.groupby(
        ["cod_ibge", "cidade", "uf", "regiao"]
    ):
        corr = d["temp_media_c"].corr(d["kwh_residencial_por_uc"])
        linhas.append(
            {
                "cod_ibge": cod_ibge,
                "cidade": f"{cidade} ({uf})",
                "regiao": regiao,
                "corr": corr,
            }
        )
    return pd.DataFrame(linhas).sort_values("corr")

def grafico_evolucao_anual_por_regiao(df):
    medias_cidade_ano = (df.groupby(["regiao", "cidade", "ano"], as_index=False)["kwh_residencial_por_uc"].mean())
    medias_regiao_ano = (medias_cidade_ano.groupby(["regiao", "ano"], as_index=False)["kwh_residencial_por_uc"].mean())

    fig, ax = plt.subplots(figsize=(10, 6))
    for regiao in REGIOES:
        dados_regiao = (medias_regiao_ano[medias_regiao_ano["regiao"] == regiao].sort_values("ano"))
        ax.plot(dados_regiao["ano"], dados_regiao["kwh_residencial_por_uc"], color=CORES_REGIAO[regiao], marker="o", linewidth=2, label=regiao)

    ax.set_xlabel("Ano")
    ax.set_ylabel("Consumo residencial médio (kWh/UC/mês)")
    ax.set_title("Evolução anual do consumo residencial médio por região")
    ax.legend(title="Região")
    ax.grid(axis="y", alpha=0.25)

    return fig

def grafico_dispersao_paineis(df):
    dados = df[["regiao", "cidade", "ano_mes", "temp_media_c", "kwh_residencial_por_uc"]].dropna()
    fig, eixos = plt.subplots(2, 3, figsize=(14, 8), sharex=False, sharey=True)
    eixos = eixos.flatten()
    
    for posicao, regiao in enumerate(REGIOES):
        ax = eixos[posicao]
        dados_regiao = dados[dados["regiao"] == regiao ]
        
        ax.scatter(dados_regiao["temp_media_c"], dados_regiao["kwh_residencial_por_uc"], color=CORES_REGIAO[regiao], s=14, alpha=0.25)

        ax.set_title(regiao)
        ax.grid(alpha=0.25)
    
        coeficientes = np.polyfit(dados_regiao["temp_media_c"], dados_regiao["kwh_residencial_por_uc"], 2)
        x_curva = np.linspace(dados_regiao["temp_media_c"].min(), dados_regiao["temp_media_c"].max(), 100)
        y_curva = np.polyval(coeficientes, x_curva)
        ax.plot(x_curva, y_curva, color="black", linewidth=2)

    fig.supxlabel("Temperatura média mensal (°C)")
    fig.supylabel("Consumo residencial por UC (kWh/UC/mês)")
    fig.suptitle("Temperatura mensal × consumo residencial por região", fontsize=14)
    eixos[-1].set_visible(False)
    fig.tight_layout(rect=[0, 0, 1, 0.94])

    return fig

def grafico_dispersao_padronizada(df):
    dados = df.copy()
    dados["temp_media_cidade"] = (dados.groupby("cod_ibge")["temp_media_c"].transform("mean"))
    dados["consumo_medio_cidade"] = (dados.groupby("cod_ibge")["kwh_residencial_por_uc"].transform("mean"))

    dados["desvio_temp"] = (dados["temp_media_c"] - dados["temp_media_cidade"])
    dados["desvio_consumo"] = (dados["kwh_residencial_por_uc"] - dados["consumo_medio_cidade"])

    dados = dados.dropna(subset=["desvio_temp", "desvio_consumo"])

    fig, ax = plt.subplots(figsize=(10, 7))
    for regiao, dados_regiao in dados.groupby("regiao"):
        ax.scatter(dados_regiao["desvio_temp"], dados_regiao["desvio_consumo"],
            color=CORES_REGIAO[regiao], label=regiao, s=18, alpha=0.25)

    ax.axvline(0, color="black", linewidth=0.8)
    ax.axhline(0, color="black", linewidth=0.8)

    ax.set_xlabel("Desvio da temperatura em relação à média da cidade (°C)")
    ax.set_ylabel("Desvio do consumo em relação à média da cidade (kWh/UC/mês)")
    ax.set_title("Temperatura e consumo em relação à média de cada cidade")

    ax.legend(title="Região")
    ax.grid(alpha=0.25)

    return fig

def grafico_sazonalidade(df):
    """Média de cada mês do ano: temperatura em cima, consumo por casa embaixo (sem eixo duplo)."""
    fig, eixos = plt.subplots(
        2, len(CIDADES_SAZONALIDADE), figsize=(11, 6), sharex=True, sharey="row"
    )
    for coluna, cidade in enumerate(CIDADES_SAZONALIDADE):
        da_cidade = df[df["cidade"] == cidade]
        medias = da_cidade.groupby("mes")[
            ["temp_media_c", "kwh_residencial_por_uc"]
        ].mean()
        eixos[0, coluna].plot(
            MESES, medias["temp_media_c"], color="#f47230", marker="o", linewidth=2
        )
        eixos[1, coluna].plot(
            MESES, medias["kwh_residencial_por_uc"], color="#257de0", marker="o", linewidth=2
        )
        eixos[0, coluna].set_title(cidade)
    eixos[0, 0].set_ylabel("Temperatura (°C)")
    eixos[1, 0].set_ylabel("Consumo por casa (kWh/mês)")
    fig.suptitle(f"Média de cada mês do ano, {df['ano'].min()}–{df['ano'].max()}")
    return fig

def grafico_sazonalidade_por_regiao_normalizada(df):
    medias_cidade = (df.groupby(["regiao", "cidade", "mes"], as_index=False)["kwh_residencial_por_uc"].mean())
    medias_regiao = (medias_cidade.groupby(["regiao", "mes"], as_index=False)["kwh_residencial_por_uc"].mean())
    medias_regiao["media_anual_regiao"] = (medias_regiao.groupby("regiao")["kwh_residencial_por_uc"].transform("mean"))
    medias_regiao["indice_sazonal"] = (medias_regiao["kwh_residencial_por_uc"] / medias_regiao["media_anual_regiao"] * 100)

    fig, ax = plt.subplots(figsize=(10, 6))

    for regiao in REGIOES:
        dados_regiao = (medias_regiao[medias_regiao["regiao"] == regiao].set_index("mes").reindex(range(1, 13)))
        ax.plot(MESES, dados_regiao["indice_sazonal"], color=CORES_REGIAO[regiao], marker="o", linewidth=2, label=regiao)

    ax.axhline(100, color="black", linestyle="--", linewidth=1)

    ax.set_xlabel("Mês")
    ax.set_ylabel("Índice sazonal do consumo")
    ax.set_title("Perfil sazonal normalizado do consumo residencial por região")
    ax.legend(title="Região")
    ax.grid(axis="y", alpha=0.25)

    ax.set_ylim(medias_regiao["indice_sazonal"].min() - 3, medias_regiao["indice_sazonal"].max() + 3)

    return fig

def grafico_correlacao_por_regiao(df):
    ranking = correlacao_por_cidade(df)
    ranking = ranking.dropna(subset=["corr"])
    
    valores = [ ranking.loc[ranking["regiao"] == regiao, "corr"] for regiao in REGIOES ]

    fig, ax = plt.subplots(figsize=(10, 6))

    caixas = ax.boxplot(valores, tick_labels=REGIOES, patch_artist=True, showmeans=True, meanline=True, medianprops={"color": "red", "linewidth": 1.5}, meanprops={"color": "black", "linestyle": "--", "linewidth": 1.5})

    for caixa, regiao in zip(caixas["boxes"], REGIOES):
        caixa.set_facecolor(CORES_REGIAO[regiao])
        caixa.set_alpha(0.7)

    linha_zero = ax.axhline(0, color="black", linewidth=0.9)
    ax.legend(
        [caixas["medians"][0], caixas["means"][0], linha_zero],
        ["Mediana", "Média", "Correlação nula"],
    )

    ax.set_xlabel("Região")
    ax.set_ylabel("Correlação entre temperatura e consumo residencial por UC")
    ax.set_title("Distribuição das correlações entre temperatura e consumo por região")
    ax.set_ylim(-1, 1)
    ax.grid(axis="y", alpha=0.25)

    return fig

def grafico_correlacao_temperatura(df):
    ranking = correlacao_por_cidade(df)
    ranking = ranking.dropna(subset=["corr"])

    clima_medio = (df.groupby(["cod_ibge", "cidade", "uf", "regiao"], as_index=False)
        .agg(temp_media_c=("temp_media_c", "mean")))

    dados = ranking.merge(clima_medio[["cod_ibge", "temp_media_c"]], on="cod_ibge", how="inner")

    fig, ax = plt.subplots(figsize=(10, 7))
    for regiao, dados_regiao in dados.groupby("regiao"):
        ax.scatter(dados_regiao["temp_media_c"], dados_regiao["corr"],
            color=CORES_REGIAO[regiao], label=regiao, s=55, alpha=0.8)

    ax.set_xlabel("Temperatura média da cidade (°C)")
    ax.set_ylabel("Correlação temperatura x consumo")
    ax.set_title("Correlação entre temperatura e consumo por cidade\n"
        "em relação à temperatura média da cidade")
    ax.axhline(0, color="black", linewidth=0.8)
    ax.set_ylim(-1, 1)
    ax.legend(title="Região")
    ax.grid(True, alpha=0.25)

    return fig

def grafico_correlacao(df):
    ranking = correlacao_por_cidade(df)
    extremos = pd.concat([ranking.head(EXTREMOS), ranking.tail(EXTREMOS)])

    fig, ax = plt.subplots(figsize=(9, 6))
    ax.barh(
        extremos["cidade"], extremos["corr"], color=extremos["regiao"].map(CORES_REGIAO)
    )
    ax.axvline(0, color="black", linewidth=0.8)
    ax.axhline(EXTREMOS - 0.5, color="gray", linestyle="--", linewidth=0.8)
    ax.set_xlabel("Correlação entre temperatura e consumo por casa (-1 a 1)")
    ax.set_title(
        f"As {EXTREMOS} maiores e as {EXTREMOS} menores correlações entre as {len(ranking)} cidades"
    )
    legenda = [Patch(color=cor, label=regiao) for regiao, cor in CORES_REGIAO.items()]
    ax.legend(handles=legenda, loc="lower right", frameon=False)
    return fig

def grafico_sazonalidade_por_regiao(df):
    fig, ax = plt.subplots(figsize=(10, 8))

    medias_cidade = (df.groupby(["regiao", "cidade", "mes"], as_index=False) ["kwh_residencial_por_uc"].mean())
    medias_regiao = (medias_cidade.groupby(["regiao", "mes"], as_index=False) ["kwh_residencial_por_uc"].mean())

    for regiao in REGIOES:
        dados = medias_regiao[medias_regiao["regiao"] == regiao]
        plt.plot(MESES, dados["kwh_residencial_por_uc"], marker="o", label=regiao)

    plt.xlabel("Mês")
    plt.ylabel("Consumo residencial médio (kWh/UC/mês)")
    plt.title("Perfil sazonal do consumo residencial por região")
    plt.legend(title="Região")
    plt.grid(axis="y", alpha=0.25)

    return fig

def main():
    config.configurar_saida()
    df = config.ler_csv(config.ARQ_DATASET_FINAL, dtype={"cod_ibge": str})
    PASTA_FIGURAS.mkdir(parents=True, exist_ok=True)
    
    figuras = {
        "02_evolucao_anual_regioes.png": grafico_evolucao_anual_por_regiao(df),
        "03_dispersao_correlacao_paineis.png": grafico_dispersao_paineis(df),
        "04_dispersao_padronizada_cidades.png": grafico_dispersao_padronizada(df),
        "05a_sazonalidade_natal_caxias.png": grafico_sazonalidade(df),
        "06_sazonalidade_por_regiao_normalizada.png": grafico_sazonalidade_por_regiao_normalizada(df),
        "07_correlacao_por_regiao.png": grafico_correlacao_por_regiao(df),
        "08_correlacao_por_temperatura.png": grafico_correlacao_temperatura(df),
        "A2_correlacao_cidades.png": grafico_correlacao(df),
        "A3_sazonalidade_por_regiao.png": grafico_sazonalidade_por_regiao(df), 
    }
    for nome, fig in figuras.items():
        fig.tight_layout()
        fig.savefig(PASTA_FIGURAS / nome, dpi=200)
        plt.close(fig)
        print(f"-> {(PASTA_FIGURAS / nome).relative_to(config.RAIZ)}")

if __name__ == "__main__":
    main()
    
