"""Passo 5 — Gráficos de resultados a partir do dataset final.

Lê data/processed/energia_clima_cidade_mensal.csv e grava 12 figuras em reports/figuras/:

    01  boxplot_regioes                      distribuição do consumo por casa e da temperatura, por região
    02  evolucao_anual_regioes               consumo médio por casa ao longo dos anos, por região
    03  dispersao_correlacao_paineis         temperatura × consumo, um painel por região, com curva de tendência
    04  dispersao_padronizada_cidades        desvios em relação à média de cada cidade
    05a sazonalidade_natal_caxias            média de cada mês do ano numa cidade quente e numa fria
    05b serie_natal                          série mensal de temperatura e consumo de Natal
    06  sazonalidade_por_regiao_normalizada  índice sazonal do consumo (100 = média anual da região)
    07  correlacao_por_regiao                distribuição das correlações das cidades, por região
    08  correlacao_por_temperatura           correlação de cada cidade × temperatura média da cidade
    A1  dispersao_temperatura_consumo        todas as cidades e meses, cores por região
    A2  correlacao_cidades                   as maiores e as menores correlações
    A3  sazonalidade_por_regiao              consumo médio por casa em cada mês, por região

As funções grafico_* devolvem a figura sem salvar; o notebook notebooks/resultados.ipynb as reutiliza.
O que cada gráfico mostra e como interpretá-lo: docs/resultados.md. Colunas: docs/dicionario_dados.md.
"""

from typing import Any

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.figure import Figure
from matplotlib.patches import Patch
from matplotlib.typing import RcKeyType

import config

PASTA_FIGURAS = config.PASTA_REPORTS / "figuras"
REGIOES = ["Norte", "Nordeste", "Centro-Oeste", "Sudeste", "Sul"]
CORES_REGIAO = {
    "Norte": "#257de0",
    "Nordeste": "#f47230",
    "Centro-Oeste": "#00b894",
    "Sudeste": "#f2a600",
    "Sul": "#ee7fac",
}
MARCADORES_REGIAO = {
    "Norte": "o",
    "Nordeste": "s",
    "Centro-Oeste": "^",
    "Sudeste": "D",
    "Sul": "v",
}
MESES = [
    "jan",
    "fev",
    "mar",
    "abr",
    "mai",
    "jun",
    "jul",
    "ago",
    "set",
    "out",
    "nov",
    "dez",
]
CIDADES_SAZONALIDADE = ["Natal", "Caxias do Sul"]  # uma quente e uma fria
CIDADE_SERIE = "Natal"
EXTREMOS = 10  # quantas cidades mostrar em cada ponta do ranking (A2)
# Estilo sem bordas superior e direita, com grade clara (usado nos gráficos 01, 05b e A1)
ESTILO_LIMPO: dict[RcKeyType, Any] = {
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.grid": True,
    "grid.color": "#e5e5e5",
    "axes.axisbelow": True,
}


# =============================================================================
# Cálculos auxiliares
# =============================================================================
def correlacao_por_cidade(df: pd.DataFrame) -> pd.DataFrame:
    """Correlação entre temperatura e consumo por casa, calculada dentro de cada cidade (ao longo dos meses)."""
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


def media_por_regiao(df: pd.DataFrame, por: str) -> pd.DataFrame:
    """Consumo por casa médio por região e `por` (ano ou mês): média de cada cidade e, depois, média das
    cidades da região. Assim cada cidade pesa igual, qualquer que seja o número de meses com dado."""
    medias_cidade = df.groupby(["regiao", "cidade", por], as_index=False)[
        "kwh_residencial_por_uc"
    ].mean()
    return medias_cidade.groupby(["regiao", por], as_index=False)[
        "kwh_residencial_por_uc"
    ].mean()


# =============================================================================
# Gráficos
# =============================================================================
def grafico_boxplot_regioes(df: pd.DataFrame) -> Figure:
    """01 — Distribuição mensal do consumo por casa e da temperatura média, por região."""
    with plt.rc_context(ESTILO_LIMPO):
        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4))
        estilo = {
            "patch_artist": True,
            "boxprops": {"facecolor": "#cce3fd", "edgecolor": "#2370cd"},
            "medianprops": {"color": "#0e3d7e", "linewidth": 2},
            "flierprops": {"markersize": 3},
        }
        ax1.boxplot(
            [df.loc[df["regiao"] == r, "kwh_residencial_por_uc"] for r in REGIOES],
            tick_labels=REGIOES,
            **estilo,
        )
        ax1.set_title("Consumo residencial por UC (kWh/mês)")
        ax2.boxplot(
            [df.loc[df["regiao"] == r, "temp_media_c"] for r in REGIOES],
            tick_labels=REGIOES,
            **estilo,
        )
        ax2.set_title("Temperatura média mensal (°C)")
        fig.tight_layout()
    return fig


def grafico_evolucao_anual_por_regiao(df: pd.DataFrame) -> Figure:
    """02 — Consumo médio por casa em cada ano, por região (média das cidades)."""
    medias = media_por_regiao(df, "ano")
    fig, ax = plt.subplots(figsize=(10, 6))
    for regiao in REGIOES:
        dados_regiao = medias[medias["regiao"] == regiao].sort_values("ano")
        ax.plot(
            dados_regiao["ano"],
            dados_regiao["kwh_residencial_por_uc"],
            color=CORES_REGIAO[regiao],
            marker="o",
            linewidth=2,
            label=regiao,
        )
    ax.set_xlabel("Ano")
    ax.set_ylabel("Consumo residencial médio (kWh/UC/mês)")
    ax.set_title("Evolução anual do consumo residencial médio por região")
    ax.legend(title="Região")
    ax.grid(axis="y", alpha=0.25)
    fig.tight_layout()
    return fig


def grafico_dispersao_paineis(df: pd.DataFrame) -> Figure:
    """03 — Temperatura × consumo por casa, um painel por região, com curva de tendência de 2º grau.

    A curva junta cidades de níveis de consumo diferentes; a 04 tira essa diferença."""
    dados = df[["regiao", "temp_media_c", "kwh_residencial_por_uc"]].dropna()
    fig, eixos = plt.subplots(2, 3, figsize=(14, 8), sharey=True)
    eixos = eixos.flatten()
    for posicao, regiao in enumerate(REGIOES):
        ax = eixos[posicao]
        dados_regiao = dados[dados["regiao"] == regiao]
        ax.scatter(
            dados_regiao["temp_media_c"],
            dados_regiao["kwh_residencial_por_uc"],
            color=CORES_REGIAO[regiao],
            s=14,
            alpha=0.25,
        )
        coeficientes = np.polyfit(
            dados_regiao["temp_media_c"], dados_regiao["kwh_residencial_por_uc"], 2
        )
        x_curva = np.linspace(
            dados_regiao["temp_media_c"].min(), dados_regiao["temp_media_c"].max(), 100
        )
        ax.plot(x_curva, np.polyval(coeficientes, x_curva), color="black", linewidth=2)
        ax.set_title(regiao)
        ax.grid(alpha=0.25)
    eixos[-1].set_visible(False)
    fig.supxlabel("Temperatura média mensal (°C)")
    fig.supylabel("Consumo residencial por UC (kWh/UC/mês)")
    fig.suptitle("Temperatura mensal × consumo residencial por região", fontsize=14)
    fig.tight_layout()
    return fig


def grafico_dispersao_padronizada(df: pd.DataFrame) -> Figure:
    """04 — Desvio da temperatura × desvio do consumo, ambos em relação à média da própria cidade.

    Tira a diferença de nível entre cidades (uma cidade rica e quente não se mistura a uma pobre e fria) e
    deixa só a variação de cada cidade ao longo do tempo."""
    dados = df.copy()
    media_temp = dados.groupby("cod_ibge")["temp_media_c"].transform("mean")
    media_consumo = dados.groupby("cod_ibge")["kwh_residencial_por_uc"].transform(
        "mean"
    )
    dados["desvio_temp"] = dados["temp_media_c"] - media_temp
    dados["desvio_consumo"] = dados["kwh_residencial_por_uc"] - media_consumo
    dados = dados.dropna(subset=["desvio_temp", "desvio_consumo"])

    fig, ax = plt.subplots(figsize=(10, 7))
    for regiao in REGIOES:
        dados_regiao = dados[dados["regiao"] == regiao]
        ax.scatter(
            dados_regiao["desvio_temp"],
            dados_regiao["desvio_consumo"],
            color=CORES_REGIAO[regiao],
            label=regiao,
            s=18,
            alpha=0.25,
        )
    ax.axvline(0, color="black", linewidth=0.8)
    ax.axhline(0, color="black", linewidth=0.8)
    ax.set_xlabel("Desvio da temperatura em relação à média da cidade (°C)")
    ax.set_ylabel("Desvio do consumo em relação à média da cidade (kWh/UC/mês)")
    ax.set_title("Temperatura e consumo em relação à média de cada cidade")
    ax.legend(title="Região")
    ax.grid(alpha=0.25)
    fig.tight_layout()
    return fig


def grafico_sazonalidade(df: pd.DataFrame) -> Figure:
    """05a — Média de cada mês do ano: temperatura em cima, consumo por casa embaixo (sem eixo duplo)."""
    fig, eixos = plt.subplots(
        2, len(CIDADES_SAZONALIDADE), figsize=(11, 6), sharex=True, sharey="row"
    )
    for coluna, cidade in enumerate(CIDADES_SAZONALIDADE):
        medias = (
            df[df["cidade"] == cidade]
            .groupby("mes")[["temp_media_c", "kwh_residencial_por_uc"]]
            .mean()
        )
        eixos[0, coluna].plot(
            MESES, medias["temp_media_c"], color="#f47230", marker="o", linewidth=2
        )
        eixos[1, coluna].plot(
            MESES,
            medias["kwh_residencial_por_uc"],
            color="#257de0",
            marker="o",
            linewidth=2,
        )
        eixos[0, coluna].set_title(cidade)
    eixos[0, 0].set_ylabel("Temperatura (°C)")
    eixos[1, 0].set_ylabel("Consumo por casa (kWh/mês)")
    fig.suptitle(f"Média de cada mês do ano, {df['ano'].min()}–{df['ano'].max()}")
    fig.tight_layout()
    return fig


def grafico_serie_cidade(df: pd.DataFrame, cidade: str = CIDADE_SERIE) -> Figure:
    """05b — Série mensal de temperatura e de consumo por casa de uma cidade, em dois painéis.

    Meses sem dado (ano ausente ou anulado) aparecem como lacuna: a linha não liga os pontos."""
    serie = df[df["cidade"] == cidade].assign(
        data=lambda x: pd.to_datetime(x["ano_mes"])
    )
    serie = serie.set_index("data").asfreq("MS")
    with plt.rc_context(ESTILO_LIMPO):
        fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10, 5), sharex=True)
        ax1.plot(serie.index, serie["temp_media_c"], color="#f47230", linewidth=2)
        ax1.set_ylabel("°C")
        ax1.set_title(f"{cidade}: temperatura média mensal")
        ax2.plot(
            serie.index, serie["kwh_residencial_por_uc"], color="#257de0", linewidth=2
        )
        ax2.set_ylabel("kWh/mês")
        ax2.set_title(f"{cidade}: consumo residencial por UC")
        fig.tight_layout()
    return fig


def grafico_sazonalidade_por_regiao_normalizada(df: pd.DataFrame) -> Figure:
    """06 — Índice sazonal do consumo por região: consumo médio do mês ÷ média anual da região × 100.

    Compara o formato da sazonalidade, sem a diferença de nível entre regiões."""
    medias = media_por_regiao(df, "mes")
    medias["indice_sazonal"] = (
        medias["kwh_residencial_por_uc"]
        / medias.groupby("regiao")["kwh_residencial_por_uc"].transform("mean")
        * 100
    )
    fig, ax = plt.subplots(figsize=(10, 6))
    for regiao in REGIOES:
        dados_regiao = (
            medias[medias["regiao"] == regiao].set_index("mes").reindex(range(1, 13))
        )
        ax.plot(
            MESES,
            dados_regiao["indice_sazonal"],
            color=CORES_REGIAO[regiao],
            marker="o",
            linewidth=2,
            label=regiao,
        )
    ax.axhline(100, color="black", linestyle="--", linewidth=1)
    ax.set_xlabel("Mês")
    ax.set_ylabel("Índice sazonal do consumo (100 = média anual)")
    ax.set_title("Perfil sazonal normalizado do consumo residencial por região")
    ax.legend(title="Região")
    ax.grid(axis="y", alpha=0.25)
    ax.set_ylim(medias["indice_sazonal"].min() - 3, medias["indice_sazonal"].max() + 3)
    fig.tight_layout()
    return fig


def grafico_correlacao_por_regiao(df: pd.DataFrame) -> Figure:
    """07 — Distribuição das correlações das cidades (temperatura × consumo por casa), por região."""
    ranking = correlacao_por_cidade(df).dropna(subset=["corr"])
    valores = [ranking.loc[ranking["regiao"] == regiao, "corr"] for regiao in REGIOES]

    fig, ax = plt.subplots(figsize=(10, 6))
    caixas = ax.boxplot(
        valores,
        tick_labels=REGIOES,
        patch_artist=True,
        showmeans=True,
        meanline=True,
        medianprops={"color": "red", "linewidth": 1.5},
        meanprops={"color": "black", "linestyle": "--", "linewidth": 1.5},
    )
    for caixa, regiao in zip(caixas["boxes"], REGIOES, strict=True):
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
    fig.tight_layout()
    return fig


def grafico_correlacao_temperatura(df: pd.DataFrame) -> Figure:
    """08 — Correlação de cada cidade em função da sua temperatura média (o clima típico da cidade)."""
    ranking = correlacao_por_cidade(df).dropna(subset=["corr"])
    clima_medio = df.groupby("cod_ibge", as_index=False).agg(
        temp_media_c=("temp_media_c", "mean")
    )
    dados = ranking.merge(clima_medio, on="cod_ibge", how="inner")

    fig, ax = plt.subplots(figsize=(10, 7))
    for regiao in REGIOES:
        dados_regiao = dados[dados["regiao"] == regiao]
        ax.scatter(
            dados_regiao["temp_media_c"],
            dados_regiao["corr"],
            color=CORES_REGIAO[regiao],
            label=regiao,
            s=55,
            alpha=0.8,
        )
    ax.axhline(0, color="black", linewidth=0.8)
    ax.set_xlabel("Temperatura média da cidade (°C)")
    ax.set_ylabel("Correlação temperatura × consumo")
    ax.set_title(
        "Correlação entre temperatura e consumo por cidade\nem relação à temperatura média da cidade"
    )
    ax.set_ylim(-1, 1)
    ax.legend(title="Região")
    ax.grid(True, alpha=0.25)
    fig.tight_layout()
    return fig


def grafico_dispersao_regioes(df: pd.DataFrame) -> Figure:
    """A1 — Temperatura × consumo por casa de todas as cidades e meses, com cor e marcador por região."""
    with plt.rc_context(ESTILO_LIMPO):
        fig, ax = plt.subplots(figsize=(8, 5))
        for regiao in REGIOES:
            d = df[df["regiao"] == regiao]
            ax.scatter(
                d["temp_media_c"],
                d["kwh_residencial_por_uc"],
                s=30,
                alpha=0.6,
                label=regiao,
                color=CORES_REGIAO[regiao],
                marker=MARCADORES_REGIAO[regiao],
                edgecolors="white",
                linewidths=0.5,
            )
        ax.set_xlabel("Temperatura média mensal (°C)")
        ax.set_ylabel("Consumo residencial por UC (kWh/mês)")
        ax.set_title("Temperatura × consumo residencial por UC, por cidade e mês")
        ax.legend(title="Região", frameon=False)
        fig.tight_layout()
    return fig


def grafico_correlacao(df: pd.DataFrame) -> Figure:
    """A2 — As EXTREMOS maiores e as EXTREMOS menores correlações entre as cidades."""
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
    fig.tight_layout()
    return fig


def grafico_sazonalidade_por_regiao(df: pd.DataFrame) -> Figure:
    """A3 — Consumo médio por casa em cada mês do ano, por região (valores absolutos; ver a 06 normalizada)."""
    medias = media_por_regiao(df, "mes")
    fig, ax = plt.subplots(figsize=(10, 8))
    for regiao in REGIOES:
        dados_regiao = (
            medias[medias["regiao"] == regiao].set_index("mes").reindex(range(1, 13))
        )
        ax.plot(
            MESES,
            dados_regiao["kwh_residencial_por_uc"],
            color=CORES_REGIAO[regiao],
            marker="o",
            label=regiao,
        )
    ax.set_xlabel("Mês")
    ax.set_ylabel("Consumo residencial médio (kWh/UC/mês)")
    ax.set_title("Perfil sazonal do consumo residencial por região")
    ax.legend(title="Região")
    ax.grid(axis="y", alpha=0.25)
    fig.tight_layout()
    return fig


FIGURAS = {
    "01_boxplot_regioes.png": grafico_boxplot_regioes,
    "02_evolucao_anual_regioes.png": grafico_evolucao_anual_por_regiao,
    "03_dispersao_correlacao_paineis.png": grafico_dispersao_paineis,
    "04_dispersao_padronizada_cidades.png": grafico_dispersao_padronizada,
    "05a_sazonalidade_natal_caxias.png": grafico_sazonalidade,
    "05b_serie_natal.png": grafico_serie_cidade,
    "06_sazonalidade_por_regiao_normalizada.png": grafico_sazonalidade_por_regiao_normalizada,
    "07_correlacao_por_regiao.png": grafico_correlacao_por_regiao,
    "08_correlacao_por_temperatura.png": grafico_correlacao_temperatura,
    "A1_dispersao_temperatura_consumo.png": grafico_dispersao_regioes,
    "A2_correlacao_cidades.png": grafico_correlacao,
    "A3_sazonalidade_por_regiao.png": grafico_sazonalidade_por_regiao,
}


def carregar_dataset() -> pd.DataFrame:
    return config.ler_csv(config.ARQ_DATASET_FINAL, dtype={"cod_ibge": str})


def main():
    config.configurar_saida()
    df = carregar_dataset()
    PASTA_FIGURAS.mkdir(parents=True, exist_ok=True)
    for nome, gerar in FIGURAS.items():
        fig = gerar(df)
        fig.savefig(PASTA_FIGURAS / nome, dpi=200)
        plt.close(fig)
        print(f"-> {(PASTA_FIGURAS / nome).relative_to(config.RAIZ)}")


if __name__ == "__main__":
    main()
