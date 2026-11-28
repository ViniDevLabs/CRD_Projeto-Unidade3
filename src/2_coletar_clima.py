"""Passo 2 — Clima diário das cidades do projeto pela API histórica do Open-Meteo.

Para cada UF, consulta a API para as cidades de config.CIDADES (capital + uma cidade do interior) e
grava o clima diário em data/raw/clima/clima_<UF>.csv. UFs que já têm arquivo não são consultadas de
novo (use --recoletar para forçar). Depois agrega o clima de todas as cidades por mês em
data/interim/clima_mensal.csv.

Uso: README.md. Detalhes da fonte: docs/coleta_clima.md.
"""

import argparse
import sys
import time

import pandas as pd

import config
from config import CIDADES, UFS

URL_OPEN_METEO = "https://archive-api.open-meteo.com/v1/archive"

# variável diária da API -> coluna no projeto
VARIAVEIS = {
    "temperature_2m_mean": "temp_media_c",
    "temperature_2m_max": "temp_max_c",
    "temperature_2m_min": "temp_min_c",
    "relative_humidity_2m_mean": "umidade_media_pct",
    "precipitation_sum": "precipitacao_mm",
}

# como cada variável diária vira mensal
AGREGACAO_MENSAL = {
    "temp_media_c": "mean",
    "temp_max_c": "max",
    "temp_min_c": "min",
    "umidade_media_pct": "mean",
    "precipitacao_mm": "sum",
}


def coletar_cidade(sessao, cidade):
    """Clima diário de uma cidade no período config.PERIODO_CLIMA."""
    inicio, fim = config.PERIODO_CLIMA
    params = {
        "latitude": cidade.latitude,
        "longitude": cidade.longitude,
        "start_date": inicio,
        "end_date": fim,
        "daily": ",".join(VARIAVEIS),
        "timezone": "auto",
    }
    dados = config.get_json(sessao, URL_OPEN_METEO, params=params)["daily"]
    diario = pd.DataFrame(dados).rename(columns={"time": "data", **VARIAVEIS})
    diario.insert(0, "cidade", cidade.nome)
    diario.insert(0, "uf", cidade.uf)
    return diario


def coletar_uf(sessao, uf, recoletar):
    caminho = config.PASTA_CLIMA_RAW / f"clima_{uf}.csv"
    if caminho.exists() and not recoletar:
        print(f"   {uf}: já coletado")
        return
    partes = []
    for cidade in (cidade for cidade in CIDADES if cidade.uf == uf):
        partes.append(coletar_cidade(sessao, cidade))
        time.sleep(config.PAUSA_OPEN_METEO)
    config.salvar_csv(pd.concat(partes, ignore_index=True), caminho)
    print(f"   {uf}: salvo em {caminho.relative_to(config.RAIZ)}")


def agregar_mensal():
    """Clima mensal de todas as cidades, com n_dias = dias com temperatura no mês."""
    diario = pd.concat(
        [
            config.ler_csv(arquivo)
            for arquivo in sorted(config.PASTA_CLIMA_RAW.glob("clima_*.csv"))
        ],
        ignore_index=True,
    )
    diario["ano_mes"] = diario["data"].str[:7]
    regras = {coluna: (coluna, funcao) for coluna, funcao in AGREGACAO_MENSAL.items()}
    mensal = (
        diario.groupby(["uf", "cidade", "ano_mes"], as_index=False)
        .agg(n_dias=("temp_media_c", "count"), **regras)
        .round(2)
    )

    por_nome = {(cidade.uf, cidade.nome): cidade for cidade in CIDADES}
    desconhecidas = set(zip(mensal["uf"], mensal["cidade"])) - set(por_nome)
    if desconhecidas:
        raise RuntimeError(
            f"cidades fora de config.CIDADES nos arquivos de clima: {sorted(desconhecidas)}"
        )
    chaves = list(zip(mensal["uf"], mensal["cidade"]))
    mensal.insert(2, "cod_ibge", [por_nome[chave].cod_ibge for chave in chaves])
    mensal.insert(3, "capital", [por_nome[chave].capital for chave in chaves])
    return mensal


def main():
    config.configurar_saida()

    parser = argparse.ArgumentParser(
        description="Passo 2: clima diário (Open-Meteo) e mensal das cidades do projeto."
    )
    parser.add_argument(
        "--recoletar",
        action="store_true",
        help="consulta a API de novo mesmo para UFs já coletadas",
    )
    args = parser.parse_args()

    config.PASTA_CLIMA_RAW.mkdir(parents=True, exist_ok=True)
    inicio, fim = config.PERIODO_CLIMA
    print(
        f"Clima diário (Open-Meteo, {inicio} a {fim}) em {config.PASTA_CLIMA_RAW.relative_to(config.RAIZ)}:"
    )
    sessao = config.nova_sessao()
    erros = []
    for uf in UFS:
        try:
            coletar_uf(sessao, uf, args.recoletar)
        except config.ERROS_DE_API as erro:
            print(f"   {uf}: ERRO {erro}")
            erros.append(uf)

    mensal = agregar_mensal()
    config.salvar_csv(mensal, config.ARQ_CLIMA_MENSAL)
    print(
        f"\n{config.ARQ_CLIMA_MENSAL.relative_to(config.RAIZ)}: {len(mensal)} linhas, "
        f"{mensal.groupby(['uf', 'cidade']).ngroups} cidades, {mensal['ano_mes'].min()} a {mensal['ano_mes'].max()}"
    )
    if erros:
        sys.exit(f"UFs com erro na coleta (rode de novo): {', '.join(erros)}")


if __name__ == "__main__":
    main()
