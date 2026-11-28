"""Passo 4 — Integração do consumo de energia com o clima, por cidade e mês.

Junta data/interim/energia_mensal_tratada.csv e clima_mensal_tratado.csv pela chave (cod_ibge, ano_mes),
confere a integridade da junção e grava o dataset final em data/processed/energia_clima_cidade_mensal.csv.

Dicionário do dataset final: docs/dicionario_dados.md.
"""

import pandas as pd

import config
from config import CIDADES_POR_IBGE

CHAVE = ["cod_ibge", "ano_mes"]
ESTACOES = {
    12: "Verão",
    1: "Verão",
    2: "Verão",
    3: "Outono",
    4: "Outono",
    5: "Outono",
    6: "Inverno",
    7: "Inverno",
    8: "Inverno",
    9: "Primavera",
    10: "Primavera",
    11: "Primavera",
}
COLUNAS_FINAIS = [
    "cod_ibge",
    "cidade",
    "uf",
    "regiao",
    "capital",
    "ano_mes",
    "ano",
    "mes",
    "estacao",
    "temp_media_c",
    "temp_max_c",
    "temp_min_c",
    "umidade_media_pct",
    "precipitacao_mm",
    "kwh_residencial",
    "kwh_comercial",
    "kwh_industrial",
    "kwh_outros",
    "kwh_total",
    "ucs_residenciais",
    "kwh_residencial_por_uc",
    "energia_imputada",
    "energia_outlier_alto",
    "clima_imputado",
    "clima_outlier",
]


def validar_chave(df, nome, rel):
    """A chave (cod_ibge, ano_mes) precisa ser completa, bem formada e única antes da junção."""
    assert df["cod_ibge"].notna().all(), f"{nome}: cod_ibge vazio"
    assert df["cod_ibge"].str.fullmatch(r"\d{7}").all(), (
        f"{nome}: cod_ibge fora do padrão de 7 dígitos"
    )
    assert df["ano_mes"].str.fullmatch(r"\d{4}-\d{2}").all(), (
        f"{nome}: ano_mes fora do padrão AAAA-MM"
    )
    duplicadas = int(df.duplicated(CHAVE).sum())
    assert duplicadas == 0, f"{nome}: {duplicadas} chaves (cod_ibge, ano_mes) repetidas"
    rel.registrar(
        "integração", "chaves", f"linhas de {nome} com chave válida e única", len(df)
    )


def integrar(energia, clima, rel):
    sem_codigo = clima["cod_ibge"].isna()
    excluidas = sorted(set(clima.loc[sem_codigo, "cidade"]))
    rel.registrar(
        "integração",
        "cidades sem município próprio",
        f"cidade-mês de clima sem energia possível ({', '.join(excluidas) or 'nenhuma'})",
        int(sem_codigo.sum()),
    )
    clima = clima[~sem_codigo]
    validar_chave(energia, "energia", rel)
    validar_chave(clima, "clima", rel)

    # diagnóstico: o que existe só de um lado
    diagnostico = energia[CHAVE].merge(
        clima[CHAVE], on=CHAVE, how="outer", indicator=True
    )
    contagem = diagnostico["_merge"].value_counts()
    rel.registrar(
        "integração",
        "diagnóstico (outer)",
        "cidade-mês nas duas bases",
        int(contagem.get("both", 0)),
    )
    rel.registrar(
        "integração",
        "diagnóstico (outer)",
        "cidade-mês só na energia",
        int(contagem.get("left_only", 0)),
    )
    rel.registrar(
        "integração",
        "diagnóstico (outer)",
        "cidade-mês só no clima",
        int(contagem.get("right_only", 0)),
    )

    # junção final: inner, 1 para 1 (o pandas interrompe se houver chave repetida em qualquer lado)
    clima_sem_repetir = clima.drop(columns=["cidade", "uf"])
    juntos = energia.merge(
        clima_sem_repetir, on=CHAVE, how="inner", validate="one_to_one"
    )
    assert len(juntos) == int(contagem.get("both", 0)), (
        "a junção mudou o número de linhas esperado"
    )

    # linhas sem consumo (ano sem BDGD) ou sem temperatura não servem para a análise
    incompletas = juntos["kwh_total"].isna() | juntos["temp_media_c"].isna()
    rel.registrar(
        "integração",
        "linhas incompletas",
        "cidade-mês sem consumo total ou sem temperatura removidos",
        int(incompletas.sum()),
    )
    final = juntos[~incompletas].copy()

    final["ano"] = final["ano_mes"].str[:4].astype(int)
    final["mes"] = final["ano_mes"].str[-2:].astype(int)
    final["estacao"] = final["mes"].map(ESTACOES)
    final["regiao"] = final["cod_ibge"].map(lambda cod: CIDADES_POR_IBGE[cod].regiao)
    final["capital"] = final["cod_ibge"].map(lambda cod: CIDADES_POR_IBGE[cod].capital)
    final = (
        final[COLUNAS_FINAIS]
        .sort_values(["uf", "cidade", "ano_mes"])
        .reset_index(drop=True)
    )

    assert not final.duplicated(CHAVE).any()
    rel.registrar("integração", "resultado", "linhas do dataset final", len(final))
    rel.registrar(
        "integração",
        "resultado",
        "cidades no dataset final",
        int(final["cod_ibge"].nunique()),
    )
    rel.registrar(
        "integração",
        "resultado",
        "período",
        f"{final['ano_mes'].min()} a {final['ano_mes'].max()}",
    )
    return final


def main():
    config.configurar_saida()
    rel = config.Relatorio()
    energia = config.ler_csv(config.ARQ_ENERGIA_TRATADA, dtype={"cod_ibge": str})
    clima = config.ler_csv(config.ARQ_CLIMA_TRATADO, dtype={"cod_ibge": str})
    print("Integração:")
    final = integrar(energia, clima, rel)
    config.salvar_csv(final, config.ARQ_DATASET_FINAL)

    # acrescenta as métricas da integração ao relatório de qualidade do passo 3
    anterior = (
        config.ler_csv(config.ARQ_QUALIDADE)
        if config.ARQ_QUALIDADE.exists()
        else pd.DataFrame()
    )
    if not anterior.empty:
        anterior = anterior[anterior["base"] != "integração"]
    config.salvar_csv(
        pd.concat([anterior, rel.tabela()], ignore_index=True), config.ARQ_QUALIDADE
    )
    print(f"-> {config.ARQ_DATASET_FINAL.relative_to(config.RAIZ)}")
    print(f"-> {config.ARQ_QUALIDADE.relative_to(config.RAIZ)}")


if __name__ == "__main__":
    main()
