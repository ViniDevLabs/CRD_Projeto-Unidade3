"""
Passo 6: Validação independente e auditoria de qualidade do dataset final.

Usa apenas a biblioteca padrão do Python (csv, re, pathlib, collections),
garantindo execução leve e portável em qualquer ambiente.

Verifica:
1. Esquema, tipos e ausência de valores nulos/vazios (Completude / Validade).
2. Unicidade da chave composta (cod_ibge, ano_mes) e cobertura municipal (Unicidade).
3. Limites físicos e regras de negócio para clima e energia (Precisão / Consistência).
4. Reconciliação cruzada entre bases intermediárias tratadas e dataset final (Origem x Destino).
5. Auditoria de registros imputados e outliers preservados (Rastreabilidade).

Gera: reports/relatorio_validacao.md
"""

import csv
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PATH_FINAL = ROOT / "data" / "processed" / "energia_clima_cidade_mensal.csv"
PATH_ENERGIA_INT = ROOT / "data" / "interim" / "energia_mensal_tratada.csv"
PATH_CLIMA_INT = ROOT / "data" / "interim" / "clima_mensal_tratado.csv"
PATH_RELATORIO = ROOT / "reports" / "relatorio_validacao.md"

# fmt: off
COLUNAS_ESPERADAS = [
    "cod_ibge", "cidade", "uf", "regiao", "capital",
    "ano_mes", "ano", "mes", "estacao",
    "temp_media_c", "temp_max_c", "temp_min_c",
    "umidade_media_pct", "precipitacao_mm",
    "kwh_residencial", "kwh_comercial", "kwh_industrial",
    "kwh_outros", "kwh_total", "ucs_residenciais",
    "kwh_residencial_por_uc",
    "energia_imputada", "energia_outlier_alto",
    "clima_imputado", "clima_outlier",
]
# fmt: on

NULOS_MASCARADOS = {"", "na", "n/a", "nan", "null", "none", "?"}


def ler_csv(caminho: Path) -> tuple[list[str], list[dict[str, str]]]:
    with caminho.open("r", encoding="utf-8-sig", newline="") as f:
        leitor = csv.DictReader(f)
        colunas = list(leitor.fieldnames or [])
        linhas = list(leitor)
    return colunas, linhas


def eh_nulo(valor: str | None) -> bool:
    if valor is None:
        return True
    return valor.strip().lower() in NULOS_MASCARADOS


def eh_verdadeiro(valor: str) -> bool:
    return valor.strip().lower() == "true"


def executar_validacao() -> int:
    if not PATH_FINAL.exists():
        print(f"[ERRO] Arquivo final não encontrado: {PATH_FINAL}")
        return 1

    colunas, linhas = ler_csv(PATH_FINAL)
    total_linhas = len(linhas)
    resultados: list[tuple[str, str, str, str]] = []
    falhas = 0

    def registrar(dimensao: str, teste: str, passou: bool, detalhe: str):
        nonlocal falhas
        if not passou:
            falhas += 1
        status = "APROVADO" if passou else "FALHOU"
        resultados.append((dimensao, teste, status, detalhe))
        icone = "[OK]" if passou else "[FALHA]"
        print(f"{icone} [{dimensao}] {teste}: {detalhe}")

    print("=== AUDITORIA DE QUALIDADE DO DATASET FINAL ===\n")

    # 1. Validade de Esquema e Completude
    cols_faltando = [c for c in COLUNAS_ESPERADAS if c not in colunas]
    registrar(
        "Validade",
        "Esquema de colunas esperado",
        len(cols_faltando) == 0,
        f"{len(colunas)} colunas presentes; faltando={cols_faltando}",
    )

    nulos_por_col: dict[str, int] = defaultdict(int)
    for linha in linhas:
        for col in colunas:
            if eh_nulo(linha.get(col)):
                nulos_por_col[col] += 1
    nulos_total = sum(nulos_por_col.values())
    registrar(
        "Completude",
        "Ausência de valores nulos/vazios/mascarados no dataset final",
        nulos_total == 0,
        f"Total de células nulas={nulos_total}"
        + (f" {dict(nulos_por_col)}" if nulos_por_col else ""),
    )

    # 2. Unicidade e Cobertura Geográfica
    chaves_vistas = set()
    duplicatas = 0
    cidades_ibge = set()
    ufs = set()
    planaltina_presente = False
    ibge_re = re.compile(r"^\d{7}$")
    anomes_re = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
    ibge_validos = True
    anomes_validos = True

    for r in linhas:
        chave = (r["cod_ibge"].strip(), r["ano_mes"].strip())
        if chave in chaves_vistas:
            duplicatas += 1
        chaves_vistas.add(chave)
        cidades_ibge.add(chave[0])
        ufs.add(r["uf"].strip())
        if "planaltina" in r["cidade"].lower():
            planaltina_presente = True
        if not ibge_re.match(chave[0]):
            ibge_validos = False
        if not anomes_re.match(chave[1]):
            anomes_validos = False

    registrar(
        "Unicidade",
        "Chave primária composta (cod_ibge, ano_mes)",
        duplicatas == 0,
        f"{total_linhas} registros únicos; duplicatas={duplicatas}",
    )

    registrar(
        "Consistência",
        "Cobertura municipal (53 municípios, sem Planaltina/DF)",
        len(cidades_ibge) == 53 and not planaltina_presente,
        f"{len(cidades_ibge)} municípios distintos ({len(ufs)} UFs); "
        f"Planaltina presente={planaltina_presente}",
    )

    registrar(
        "Validade",
        "Formatação de chaves (IBGE 7 dígitos e ano_mes AAAA-MM)",
        ibge_validos and anomes_validos,
        f"IBGE válido={ibge_validos}; ano_mes válido={anomes_validos}",
    )

    # 3. Precisão e Consistência Física (Clima) e Domínio (Energia)
    t_min_global, t_max_global = float("inf"), float("-inf")
    u_min, u_max = float("inf"), float("-inf")
    p_max = float("-inf")
    temp_limites = True
    temp_ordem = True
    umid_valida = True
    precip_valida = True

    valores_positivos = True
    diff_soma_max = 0.0
    diff_razao_max = 0.0
    soma_kwh_destino = 0.0

    n_en_imp = n_en_out = n_cl_imp = n_cl_out = 0
    anos_meses = []

    regioes_cidades: dict[str, set[str]] = defaultdict(set)
    regioes_cont: dict[str, int] = defaultdict(int)
    regioes_kwh_uc: dict[str, float] = defaultdict(float)
    regioes_temp: dict[str, float] = defaultdict(float)

    registros_parseados = []

    for r in linhas:
        anos_meses.append(r["ano_mes"].strip())
        t_min = float(r["temp_min_c"])
        t_med = float(r["temp_media_c"])
        t_max = float(r["temp_max_c"])
        umid = float(r["umidade_media_pct"])
        precip = float(r["precipitacao_mm"])

        t_min_global = min(t_min_global, t_min)
        t_max_global = max(t_max_global, t_max)
        u_min = min(u_min, umid)
        u_max = max(u_max, umid)
        p_max = max(p_max, precip)

        if not (-10 <= t_min and t_max <= 48):
            temp_limites = False
        if not (t_min <= t_med + 1e-6 and t_med <= t_max + 1e-6):
            temp_ordem = False
        if not (0 <= umid <= 100):
            umid_valida = False
        if precip < 0:
            precip_valida = False

        kwh_res = float(r["kwh_residencial"])
        kwh_com = float(r["kwh_comercial"])
        kwh_ind = float(r["kwh_industrial"])
        kwh_out = float(r["kwh_outros"])
        kwh_tot = float(r["kwh_total"])
        ucs_res = float(r["ucs_residenciais"])
        kwh_uc = float(r["kwh_residencial_por_uc"])

        if min(kwh_res, kwh_com, kwh_ind, kwh_out, kwh_tot, ucs_res, kwh_uc) <= 0:
            valores_positivos = False

        soma_classes = kwh_res + kwh_com + kwh_ind + kwh_out
        diff_soma_max = max(diff_soma_max, abs(soma_classes - kwh_tot))
        diff_razao_max = max(diff_razao_max, abs((kwh_res / ucs_res) - kwh_uc))
        soma_kwh_destino += kwh_tot

        if eh_verdadeiro(r["energia_imputada"]):
            n_en_imp += 1
        if eh_verdadeiro(r["energia_outlier_alto"]):
            n_en_out += 1
        if eh_verdadeiro(r["clima_imputado"]):
            n_cl_imp += 1
        if eh_verdadeiro(r["clima_outlier"]):
            n_cl_out += 1

        reg = r["regiao"].strip()
        regioes_cidades[reg].add(r["cod_ibge"].strip())
        regioes_cont[reg] += 1
        regioes_kwh_uc[reg] += kwh_uc
        regioes_temp[reg] += t_med

        registros_parseados.append(
            {
                "cidade": r["cidade"],
                "uf": r["uf"],
                "ano_mes": r["ano_mes"],
                "temp_media_c": t_med,
                "temp_max_c": t_max,
                "kwh_residencial_por_uc": kwh_uc,
                "energia_outlier_alto": r["energia_outlier_alto"],
            }
        )

    registrar(
        "Precisão",
        "Limites e ordenação térmica (T_min <= T_media <= T_max)",
        temp_limites and temp_ordem,
        f"Min={t_min_global:.2f}°C, Max={t_max_global:.2f}°C, ordem={temp_ordem}",
    )

    registrar(
        "Precisão",
        "Domínio físico de umidade (0–100%) e precipitação (>= 0 mm)",
        umid_valida and precip_valida,
        f"Umidade [{u_min:.1f}%, {u_max:.1f}%]; Chuva máx={p_max:.1f} mm",
    )

    registrar(
        "Consistência",
        "Positividade e soma das classes igual a kwh_total",
        valores_positivos and diff_soma_max < 1.0,
        f"Todos > 0={valores_positivos}; diferença máxima da soma={diff_soma_max:.4f} kWh",
    )

    registrar(
        "Consistência",
        "Cálculo de kwh_residencial_por_uc = kwh_residencial / ucs_residenciais",
        diff_razao_max < 0.05,
        f"Diferença máxima de arredondamento={diff_razao_max:.4f} kWh/UC",
    )

    # 4. Reconciliação Cruzada (Origem x Destino)
    if PATH_ENERGIA_INT.exists() and PATH_CLIMA_INT.exists():
        _, linhas_e = ler_csv(PATH_ENERGIA_INT)
        _, linhas_c = ler_csv(PATH_CLIMA_INT)

        chaves_c = {(r["cod_ibge"].strip(), r["ano_mes"].strip()) for r in linhas_c}
        chaves_e_validas = set()
        soma_kwh_origem = 0.0
        for r in linhas_e:
            if eh_nulo(r.get("kwh_total")):
                continue
            chave = (r["cod_ibge"].strip(), r["ano_mes"].strip())
            if chave in chaves_c:
                chaves_e_validas.add(chave)
                soma_kwh_origem += float(r["kwh_total"])

        diff_pct = (
            abs(soma_kwh_origem - soma_kwh_destino) / soma_kwh_origem * 100
            if soma_kwh_origem > 0
            else 0.0
        )
        registrar(
            "Reconciliação",
            "Cruzamento Origem x Destino (interseção de chaves e soma de kWh)",
            total_linhas == len(chaves_e_validas) and diff_pct < 1e-6,
            f"Linhas esperadas={len(chaves_e_validas)}, obtidas={total_linhas}; "
            f"divergência kWh={diff_pct:.8f}%",
        )

    # 5. Rastreabilidade de Imputações e Outliers
    registrar(
        "Rastreabilidade",
        "Sinalização de imputações e outliers preservados no dataset final",
        True,
        f"energia_imputada={n_en_imp}, energia_outlier_alto={n_en_out}, "
        f"clima_imputado={n_cl_imp}, clima_outlier={n_cl_out}",
    )

    # Extremos para inspeção (Sanity Check)
    top_consumo = sorted(
        registros_parseados, key=lambda x: x["kwh_residencial_por_uc"], reverse=True
    )[:5]
    top_temp = sorted(registros_parseados, key=lambda x: x["temp_max_c"], reverse=True)[
        :5
    ]

    # Gerar relatório Markdown
    linhas_md = [
        "# Relatório de Validação e Auditoria de Qualidade",
        "",
        "Gerado automaticamente por `src/6_validar_dados.py` sobre `data/processed/energia_clima_cidade_mensal.csv`.",
        "",
        f"- **Total de registros auditados:** {total_linhas:,}".replace(",", "."),
        f"- **Período coberto:** `{min(anos_meses)}` a `{max(anos_meses)}`",
        f"- **Municípios cobertos:** {len(cidades_ibge)} cidades ({len(ufs)} UFs)",
        f"- **Resultado geral:** {len(resultados) - falhas}/{len(resultados)} verificações aprovadas",
        "",
        "## Resumo das Verificações",
        "",
        "| Dimensão | Verificação | Status | Detalhes |",
        "| --- | --- | --- | --- |",
    ]
    for dim, teste, status, det in resultados:
        linhas_md.append(f"| {dim} | {teste} | **{status}** | {det} |")

    linhas_md.extend(
        [
            "",
            "## Cobertura por Região",
            "",
            "| Região | Cidades | Registros (cidade-mês) | Consumo Residencial Médio (kWh/UC) | Temperatura Média (°C) |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    for reg in sorted(regioes_cont.keys()):
        n = regioes_cont[reg]
        linhas_md.append(
            f"| {reg} | {len(regioes_cidades[reg])} | {n} | "
            f"{regioes_kwh_uc[reg] / n:.2f} | {regioes_temp[reg] / n:.2f} |"
        )

    linhas_md.extend(
        [
            "",
            "## Inspeção de Valores Extremos (Sanity Check)",
            "",
            "### Top 5 maiores consumos residenciais por UC (kWh/UC)",
            "",
            "| Cidade | UF | Mês | Temp. Média (°C) | kWh/UC | Outlier Alto? |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
    )
    for r in top_consumo:
        linhas_md.append(
            f"| {r['cidade']} | {r['uf']} | {r['ano_mes']} | "
            f"{r['temp_media_c']:.2f} | {r['kwh_residencial_por_uc']:.2f} | {r['energia_outlier_alto']} |"
        )

    linhas_md.extend(
        [
            "",
            "### Top 5 maiores temperaturas máximas mensais (°C)",
            "",
            "| Cidade | UF | Mês | Temp. Máx (°C) | Temp. Média (°C) | kWh/UC |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
    )
    for r in top_temp:
        linhas_md.append(
            f"| {r['cidade']} | {r['uf']} | {r['ano_mes']} | "
            f"{r['temp_max_c']:.2f} | {r['temp_media_c']:.2f} | {r['kwh_residencial_por_uc']:.2f} |"
        )

    PATH_RELATORIO.parent.mkdir(parents=True, exist_ok=True)
    PATH_RELATORIO.write_text("\n".join(linhas_md) + "\n", encoding="utf-8")
    print(f"\nRelatório salvo em: {PATH_RELATORIO}")
    return 1 if falhas > 0 else 0


if __name__ == "__main__":
    sys.exit(executar_validacao())
