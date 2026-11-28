"""Passo 3 — Pré-processamento do consumo de energia (BDGD) e do clima mensal.

Energia: do formato do passo 1 (uma linha por ano × subclasse, meses em colunas) para uma linha por
cidade × mês, com consumo por classe, tratamento de nulos mascarados, outliers e lacunas curtas.
Clima: remove meses incompletos, recorta o período de análise e marca valores extremos.
Gera também um relatório de qualidade (reports/qualidade_dados.csv).

Decisões de tratamento: docs/preprocessamento_integracao.md.
"""

import pandas as pd

import config
from config import CIDADES, CIDADES_POR_IBGE

NAN = float("nan")
MESES = [f"kwh_{mes:02d}" for mes in range(1, 13)]
# classe da BDGD -> grupo usado no dataset (as demais classes vão para "outros")
GRUPOS = {
    "Residencial": "residencial",
    "Comercial": "comercial",
    "Industrial": "industrial",
}
COLUNAS_CLASSES = ["kwh_residencial", "kwh_comercial", "kwh_industrial", "kwh_outros"]
VARIAVEIS_CLIMA = [
    "temp_media_c",
    "temp_max_c",
    "temp_min_c",
    "umidade_media_pct",
    "precipitacao_mm",
]
# limites fisicamente plausíveis para as cidades do Brasil (fora disso é erro de dado)
LIMITES_CLIMA = {
    "temp_media_c": (-10, 45),
    "temp_max_c": (-10, 50),
    "temp_min_c": (-15, 40),
    "umidade_media_pct": (0, 100),
    "precipitacao_mm": (0, 2000),
}

JANELA_TENDENCIA = (
    13  # meses da mediana móvel usada para tirar a tendência antes do IQR
)
MAX_LACUNA_ENERGIA = 2  # meses seguidos sem dado que podem ser interpolados
MAX_LACUNA_CLIMA = 1
# Um ano de uma cidade é válido se o consumo anual e as UCs residenciais ficam nesta faixa em relação
# à mediana dos anos da própria cidade; fora dela, o arquivo da BDGD daquele ano está incompleto.
FAIXA_ANO_VALIDO = (0.5, 2.0)
# Uma queda só é tratada como erro de medição/faturamento se, além de sair do IQR, deixar o mês abaixo
# desta fração do normal da época (mediana móvel). Quedas menores (inverno, pandemia em 2020, parada
# de uma indústria) são variação real e são mantidas.
QUEDA_MINIMA_ERRO = 0.5


# =============================================================================
# Funções genéricas
# =============================================================================
def grade_completa(df, chaves_cidade, inicio, fim):
    """Reindexa para todas as combinações cidade × mês do período, deixando as lacunas explícitas."""
    meses = pd.period_range(inicio, fim, freq="M").astype(str)
    cidades = df[chaves_cidade].drop_duplicates()
    grade = cidades.merge(pd.DataFrame({"ano_mes": meses}), how="cross")
    return grade.merge(df, on=chaves_cidade + ["ano_mes"], how="left")


def razao_tendencia(serie):
    """Valor dividido pela mediana móvel centrada da própria série: ~1 = normal; tira tendência e sazonalidade
    lenta, para que o IQR aponte desvios pontuais e não o crescimento ao longo dos anos."""
    mediana = serie.rolling(JANELA_TENDENCIA, center=True, min_periods=6).median()
    return serie / mediana


def limites_iqr(valores):
    q1, q3 = valores.quantile(0.25), valores.quantile(0.75)
    iqr = q3 - q1
    return q1 - 1.5 * iqr, q3 + 1.5 * iqr


def interpolar_lacunas_curtas(serie, max_lacuna):
    """Interpolação linear só em lacunas internas de até `max_lacuna` valores seguidos."""
    nulo = serie.isna()
    tamanho_lacuna = nulo.groupby((nulo != nulo.shift()).cumsum()).transform("sum")
    interpolada = serie.interpolate(limit_area="inside")
    return serie.where(~(nulo & (tamanho_lacuna <= max_lacuna)), interpolada)


# =============================================================================
# Energia
# =============================================================================
def carregar_energia():
    return config.ler_csv(
        config.ARQ_CONSUMO_BDGD,
        dtype={"cod_ibge": str, "clas_sub": str},
        keep_default_na=False,
        na_values=[""],
    )


def remover_duplicatas_energia(df, rel):
    exatas = int(df.duplicated().sum())
    df = df.drop_duplicates()
    rel.registrar("energia", "duplicatas", "linhas duplicadas removidas", exatas)
    chave = ["ano", "cod_distribuidora", "cod_ibge", "nivel_tensao", "clas_sub"]
    rel.registrar(
        "energia",
        "duplicatas",
        "chaves repetidas (ano, distribuidora, cidade, tensão, subclasse)",
        int(df.duplicated(chave).sum()),
    )
    # uma cidade atendida por duas distribuidoras no mesmo ano é legítima: os consumos são somados
    multiplas = df.groupby(["ano", "cod_ibge"])["cod_distribuidora"].nunique()
    rel.registrar(
        "energia",
        "duplicatas",
        "cidade-ano com mais de uma distribuidora (somadas)",
        int((multiplas > 1).sum()),
    )
    return df


def energia_por_mes(df):
    """Uma linha por cidade × mês, com o consumo (kWh) de cada grupo de classes e as UCs residenciais."""
    df = df.assign(grupo=df["classe"].map(GRUPOS).fillna("outros"))
    longo = df.melt(
        id_vars=["cod_ibge", "ano", "grupo"],
        value_vars=MESES,
        var_name="mes",
        value_name="kwh",
    )
    longo["ano_mes"] = longo["ano"].astype(str) + "-" + longo["mes"].str[-2:]
    por_grupo = longo.pivot_table(
        index=["cod_ibge", "ano_mes"], columns="grupo", values="kwh", aggfunc="sum"
    )
    por_grupo = por_grupo.reindex(
        columns=["residencial", "comercial", "industrial", "outros"]
    )
    por_grupo.columns = COLUNAS_CLASSES
    mensal = por_grupo.reset_index()

    # UCs residenciais com consumo no ano (base de clientes ativa), repetidas em cada mês do ano
    ucs = (
        df[df["classe"] == "Residencial"]
        .groupby(["cod_ibge", "ano"])["n_com_consumo"]
        .sum()
        .rename("ucs_residenciais")
        .reset_index()
    )
    mensal["ano"] = mensal["ano_mes"].str[:4].astype(int)
    mensal = mensal.merge(ucs, on=["cod_ibge", "ano"], how="left").drop(columns="ano")
    return mensal


def invalidar_anos_incompletos(mensal, rel):
    """Anula os 12 meses de uma cidade-ano cujo consumo anual ou nº de UCs residenciais foge da faixa
    FAIXA_ANO_VALIDO em relação à mediana dos anos da própria cidade (arquivo da BDGD incompleto)."""
    ano = mensal["ano_mes"].str[:4]
    anual = (
        mensal.assign(ano=ano, kwh=mensal[COLUNAS_CLASSES].sum(axis=1))
        .groupby(["cod_ibge", "ano"])
        .agg(kwh=("kwh", "sum"), ucs=("ucs_residenciais", "max"))
    )
    mediana = anual.groupby(level="cod_ibge").transform("median")
    minimo, maximo = FAIXA_ANO_VALIDO
    razao = anual / mediana
    invalido = ((razao < minimo) | (razao > maximo)).any(axis=1)
    invalidos = set(invalido[invalido].index)
    nomes = sorted(f"{CIDADES_POR_IBGE[cod].nome} {a}" for cod, a in invalidos)
    rel.registrar(
        "energia",
        "anos incompletos na fonte",
        f"cidade-ano anulados (consumo ou UCs fora de {minimo:.0%}–{maximo:.0%} da mediana da cidade)",
        f"{len(nomes)}: {', '.join(nomes)}" if nomes else 0,
    )
    anular = [
        (cod, a) in invalidos for cod, a in zip(mensal["cod_ibge"], ano, strict=True)
    ]
    mensal = mensal.copy()
    mensal.loc[anular, [*COLUNAS_CLASSES, "ucs_residenciais"]] = NAN
    return mensal


def tratar_energia(mensal, rel):
    """Grade completa, anos incompletos, nulos mascarados, outliers e lacunas curtas, cidade a cidade."""
    inicio, fim = config.PERIODO_ANALISE
    mensal = mensal[(mensal["ano_mes"] >= inicio) & (mensal["ano_mes"] <= fim)]
    mensal = invalidar_anos_incompletos(mensal, rel)
    mensal = grade_completa(mensal, ["cod_ibge"], inicio, fim)
    mensal = mensal.sort_values(["cod_ibge", "ano_mes"]).reset_index(drop=True)
    sem_arquivo = mensal[COLUNAS_CLASSES].isna().all(axis=1)
    rel.registrar(
        "energia",
        "grade",
        "cidade-mês sem arquivo da BDGD (ano não publicado ou não coletado)",
        int(sem_arquivo.sum()),
    )

    # nulos mascarados: na extração, energia ausente virou 0; consumo <= 0 de uma cidade inteira não é real
    mascarados = mensal[COLUNAS_CLASSES] <= 0
    rel.registrar(
        "energia",
        "nulos mascarados",
        "valores <= 0 convertidos em ausentes",
        int(mascarados.sum().sum()),
    )
    mensal[COLUNAS_CLASSES] = mensal[COLUNAS_CLASSES].mask(mascarados)

    mensal["energia_outlier_alto"] = False
    baixos = 0
    for coluna in COLUNAS_CLASSES:
        razao = mensal.groupby("cod_ibge")[coluna].transform(razao_tendencia)
        for indices in mensal.groupby("cod_ibge").groups.values():
            valores = razao.loc[indices].dropna()
            if len(valores) < 12:
                continue
            minimo, maximo = limites_iqr(valores)
            baixo = (razao.loc[indices] < minimo) & (
                razao.loc[indices] < QUEDA_MINIMA_ERRO
            )
            alto = razao.loc[indices] > maximo
            baixos += int(baixo.sum())
            # queda fora do padrão = erro de medição/faturamento: vira ausente para ser interpolado
            mensal.loc[baixo[baixo].index, coluna] = NAN
            # pico fora do padrão pode ser real (onda de calor): é mantido e só marcado
            if coluna in ("kwh_residencial", "kwh_comercial"):
                mensal.loc[alto[alto].index, "energia_outlier_alto"] = True
    rel.registrar(
        "energia",
        "outliers (IQR sobre a razão à mediana móvel)",
        f"quedas abaixo do IQR e de {QUEDA_MINIMA_ERRO:.0%} do normal tratadas como erro (viram ausentes)",
        baixos,
    )
    rel.registrar(
        "energia",
        "outliers (IQR sobre a razão à mediana móvel)",
        "cidade-mês com pico alto marcado (residencial/comercial)",
        int(mensal["energia_outlier_alto"].sum()),
    )

    nulo_antes = mensal[COLUNAS_CLASSES].isna()
    for coluna in COLUNAS_CLASSES:
        mensal[coluna] = mensal.groupby("cod_ibge")[coluna].transform(
            lambda serie: interpolar_lacunas_curtas(serie, MAX_LACUNA_ENERGIA)
        )
    mensal["energia_imputada"] = (nulo_antes & mensal[COLUNAS_CLASSES].notna()).any(
        axis=1
    )
    rel.registrar(
        "energia",
        "imputação",
        f"cidade-mês interpolados (lacunas de até {MAX_LACUNA_ENERGIA} meses)",
        int(mensal["energia_imputada"].sum()),
    )

    mensal["kwh_total"] = mensal[COLUNAS_CLASSES].sum(axis=1, skipna=False)
    mensal["kwh_residencial_por_uc"] = (
        mensal["kwh_residencial"] / mensal["ucs_residenciais"]
    ).round(2)
    mensal[COLUNAS_CLASSES + ["kwh_total"]] = mensal[
        COLUNAS_CLASSES + ["kwh_total"]
    ].round(3)
    rel.registrar(
        "energia",
        "resultado",
        "cidade-mês com consumo total disponível",
        int(mensal["kwh_total"].notna().sum()),
    )
    rel.registrar(
        "energia",
        "resultado",
        "cidade-mês ainda sem consumo",
        int(mensal["kwh_total"].isna().sum()),
    )
    return mensal


def preprocessar_energia(rel):
    print("Energia (BDGD):")
    bruto = carregar_energia()
    rel.registrar(
        "energia",
        "entrada",
        "linhas lidas (ano × distribuidora × cidade × tensão × subclasse)",
        len(bruto),
    )
    bruto = remover_duplicatas_energia(bruto, rel)
    mensal = tratar_energia(energia_por_mes(bruto), rel)
    cidades = pd.DataFrame(
        [(c.cod_ibge, c.nome, c.uf) for c in CIDADES if c.cod_ibge],
        columns=["cod_ibge", "cidade", "uf"],
    )
    mensal = cidades.merge(mensal, on="cod_ibge", how="right")
    colunas = (
        ["cod_ibge", "cidade", "uf", "ano_mes"]
        + COLUNAS_CLASSES
        + [
            "kwh_total",
            "ucs_residenciais",
            "kwh_residencial_por_uc",
            "energia_imputada",
            "energia_outlier_alto",
        ]
    )
    return mensal[colunas]


# =============================================================================
# Clima
# =============================================================================
def carregar_clima():
    return config.ler_csv(config.ARQ_CLIMA_MENSAL, dtype={"cod_ibge": str})


def tratar_clima(clima, rel):
    rel.registrar("clima", "entrada", "linhas lidas (cidade × mês)", len(clima))
    chave = ["uf", "cidade", "ano_mes"]
    rel.registrar(
        "clima",
        "duplicatas",
        "chaves repetidas (uf, cidade, mês) removidas",
        int(clima.duplicated(chave).sum()),
    )
    clima = clima.drop_duplicates(chave)

    dias_no_mes = pd.PeriodIndex(clima["ano_mes"], freq="M").days_in_month
    incompleto = clima["n_dias"] < dias_no_mes
    rel.registrar(
        "clima",
        "meses incompletos",
        "cidade-mês removidos (n_dias < dias do mês)",
        int(incompleto.sum()),
    )
    clima = clima[~incompleto]

    inicio, fim = config.PERIODO_ANALISE
    fora = (clima["ano_mes"] < inicio) | (clima["ano_mes"] > fim)
    rel.registrar(
        "clima",
        "período",
        f"cidade-mês fora de {inicio} a {fim} removidos",
        int(fora.sum()),
    )
    clima = clima[~fora]

    clima = grade_completa(clima, ["uf", "cidade"], inicio, fim)
    clima["cod_ibge"] = clima.groupby(["uf", "cidade"])["cod_ibge"].transform("first")
    clima["capital"] = clima.groupby(["uf", "cidade"])["capital"].transform("first")
    clima = clima.sort_values(["uf", "cidade", "ano_mes"]).reset_index(drop=True)

    invalidos = 0
    for coluna, (minimo, maximo) in LIMITES_CLIMA.items():
        fora_limite = (clima[coluna] < minimo) | (clima[coluna] > maximo)
        invalidos += int(fora_limite.sum())
        clima.loc[fora_limite, coluna] = NAN
    rel.registrar(
        "clima",
        "limites físicos",
        "valores fora dos limites convertidos em ausentes",
        invalidos,
    )

    original_nulo = clima[VARIAVEIS_CLIMA].isna()
    rel.registrar(
        "clima",
        "ausentes",
        "valores ausentes antes da imputação",
        int(original_nulo.sum().sum()),
    )
    for coluna in VARIAVEIS_CLIMA:
        clima[coluna] = clima.groupby(["uf", "cidade"])[coluna].transform(
            lambda serie: interpolar_lacunas_curtas(serie, MAX_LACUNA_CLIMA)
        )
    clima["clima_imputado"] = (original_nulo & clima[VARIAVEIS_CLIMA].notna()).any(
        axis=1
    )
    rel.registrar(
        "clima",
        "imputação",
        "cidade-mês interpolados",
        int(clima["clima_imputado"].sum()),
    )

    # extremos: comparados com o mesmo mês do calendário na mesma cidade (sazonalidade); são mantidos,
    # pois podem ser eventos reais (ondas de calor, El Niño)
    mes = clima["ano_mes"].str[-2:]
    clima["clima_outlier"] = False
    for indices in clima.groupby(["uf", "cidade", mes]).groups.values():
        valores = clima.loc[indices, "temp_media_c"]
        minimo, maximo = limites_iqr(valores.dropna())
        clima.loc[indices, "clima_outlier"] = (valores < minimo) | (valores > maximo)
    rel.registrar(
        "clima",
        "outliers (IQR por cidade e mês do calendário)",
        "cidade-mês com temperatura extrema marcados",
        int(clima["clima_outlier"].sum()),
    )

    colunas = (
        ["uf", "cidade", "cod_ibge", "capital", "ano_mes", "n_dias"]
        + VARIAVEIS_CLIMA
        + ["clima_imputado", "clima_outlier"]
    )
    return clima[colunas]


def preprocessar_clima(rel):
    print("Clima (Open-Meteo):")
    return tratar_clima(carregar_clima(), rel)


def main():
    config.configurar_saida()
    rel = config.Relatorio()
    energia = preprocessar_energia(rel)
    clima = preprocessar_clima(rel)
    config.salvar_csv(energia, config.ARQ_ENERGIA_TRATADA)
    config.salvar_csv(clima, config.ARQ_CLIMA_TRATADO)
    config.salvar_csv(rel.tabela(), config.ARQ_QUALIDADE)
    for caminho in (
        config.ARQ_ENERGIA_TRATADA,
        config.ARQ_CLIMA_TRATADO,
        config.ARQ_QUALIDADE,
    ):
        print(f"-> {caminho.relative_to(config.RAIZ)}")


if __name__ == "__main__":
    main()
