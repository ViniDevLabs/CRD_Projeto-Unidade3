"""Passo 1 — Consumo de energia das cidades do projeto a partir da BDGD (ANEEL).

As cidades são as mesmas da coleta de clima (config.CIDADES). Para cada ano (do mais recente para o
mais antigo) e distribuidora: baixa o arquivo da BDGD, extrai o consumo das cidades e apaga o arquivo
baixado (o pico de uso do disco é o tamanho de um arquivo). No fim, junta tudo em
data/interim/consumo_bdgd_cidades.csv e registra as versões usadas em bdgd_arquivos_usados.csv.

Uso: README.md. Detalhes da fonte: docs/coleta_energia_bdgd.md.
"""

import argparse
import multiprocessing
import shutil
import sys
from concurrent.futures import ProcessPoolExecutor

import bdgd
import config
from config import CIDADES, DISTRIBUIDORAS, UFS, atende, br, formatar_bytes

TENTATIVAS_EXTRACAO = 2  # cada tentativa roda num processo Python novo


def interpretar_anos(texto):
    """'2024' -> [2024]   '2023,2024' -> [2023, 2024]   '2016-2025' -> [2016, ..., 2025]"""
    anos = set()
    try:
        for parte in texto.replace(" ", "").split(","):
            if "-" in parte:
                inicio, fim = sorted(int(ano) for ano in parte.split("-"))
                anos.update(range(inicio, fim + 1))
            elif parte:
                anos.add(int(parte))
    except ValueError:
        raise argparse.ArgumentTypeError(f"ano(s) inválido(s): {texto!r}")
    return sorted(anos)


def nomes(cidades):
    return ", ".join(cidade.nome for cidade in cidades)


def selecionar_cidades(ufs):
    """Cidades com consumo próprio na BDGD das UFs pedidas (padrão: todas)."""
    if ufs:
        pedidas = {uf.strip().upper() for uf in ufs.split(",") if uf.strip()}
        invalidas = sorted(pedidas - set(UFS))
        if invalidas:
            sys.exit(
                f"UF(s) não reconhecida(s): {', '.join(invalidas)}.\nOpções: {', '.join(UFS)}"
            )
    else:
        pedidas = set(UFS)
    return [
        cidade for cidade in CIDADES if cidade.uf in pedidas and cidade.distribuidoras
    ]


def montar_plano(sessao, catalogo, cidades, anos, reprocessar):
    """Uma tarefa por (ano, distribuidora) com arquivo anual publicado, anos mais recentes primeiro.
    situacao: 'processado' (já extraído), 'baixado' (zip completo no disco) ou None (baixar)."""
    atendidas = {}  # distribuidora -> cidades que ela atende
    for cidade in cidades:
        for cod_distribuidora in cidade.distribuidoras:
            atendidas.setdefault(cod_distribuidora, []).append(cidade)

    plano, sem_arquivo = [], {}
    for ano in sorted(anos, reverse=True):
        for cod_distribuidora, cidades_possiveis in atendidas.items():
            # só baixa o arquivo se a distribuidora atendia alguma das cidades naquele ano
            cidades_atendidas = [
                c for c in cidades_possiveis if atende(c, cod_distribuidora, ano)
            ]
            if not cidades_atendidas:
                continue
            item = bdgd.escolher_arquivo(catalogo, cod_distribuidora, ano)
            if item is None:
                sem_arquivo.setdefault(cod_distribuidora, []).append(ano)
                continue
            tarefa = {
                "item": item,
                "cidades": cidades_atendidas,
                "tamanho": None,
                "situacao": None,
            }
            if (
                not reprocessar
                and (config.PASTA_BDGD_PARCIAIS / f"{item['titulo']}.csv").exists()
            ):
                tarefa["situacao"] = "processado"
            else:
                tarefa["tamanho"] = bdgd.tamanho_item(sessao, item["item_id"])
                zip_local = config.PASTA_BDGD_RAW / item["arquivo"]
                if zip_local.exists() and tarefa["tamanho"] in (
                    None,
                    zip_local.stat().st_size,
                ):
                    tarefa["situacao"] = "baixado"
            plano.append(tarefa)

    for cod_distribuidora, anos_sem in sem_arquivo.items():
        print(
            f"   aviso: {DISTRIBUIDORAS.get(cod_distribuidora, cod_distribuidora)} "
            f"({nomes(atendidas[cod_distribuidora])}) não tem BDGD de {sorted(anos_sem)}"
        )
    return plano


def mostrar_plano(plano, manter_zips):
    print(f"\nArquivos ({config.PASTA_BDGD_RAW}):")
    tamanhos = []
    for tarefa in plano:
        item, tamanho, situacao = tarefa["item"], tarefa["tamanho"], tarefa["situacao"]
        if situacao == "processado":
            texto = "já processado"
        elif situacao == "baixado":
            texto = "já baixado (falta extrair)"
        else:
            texto = formatar_bytes(tamanho) if tamanho else "tamanho desconhecido"
            tamanhos.append(tamanho or 0)
        print(
            f"   {item['ano']}  {nomes(tarefa['cidades'])[:30]:<30} {item['titulo']:<56} {texto}"
        )

    total, maior = sum(tamanhos), max(tamanhos, default=0)
    necessario = total if manter_zips else maior
    livre = shutil.disk_usage(config.PASTA_BDGD_RAW).free
    print(
        f"   A baixar: {len(tamanhos)} arquivos, {formatar_bytes(total)} no total | maior: {formatar_bytes(maior)}"
    )
    print(
        f"   Pico de disco: ~{formatar_bytes(necessario)}"
        f" ({'zips mantidos' if manter_zips else 'cada zip é apagado após a extração'})"
        f" | livre: {formatar_bytes(livre)}"
    )
    if livre < necessario + config.FOLGA_DISCO_GB * 1024**3:
        print(
            f"   ATENÇÃO: pouco espaço livre (são mantidos {config.FOLGA_DISCO_GB} GB de folga)."
        )


def extrair_isolado(item, arquivo_zip):
    """Extrai o consumo das cidades num processo Python novo, com até TENTATIVAS_EXTRACAO tentativas.

    Se a extração falhar (inclusive se o processo filho morrer por corrupção de memória em biblioteca
    nativa), tenta de novo num processo limpo; depois disso, lança RuntimeError só para este arquivo.
    """
    contexto = multiprocessing.get_context("spawn")
    falhas = []
    for tentativa in range(1, TENTATIVAS_EXTRACAO + 1):
        print(f"   extraindo o consumo das cidades (tentativa {tentativa})...")
        try:
            with ProcessPoolExecutor(max_workers=1, mp_context=contexto) as executor:
                executor.submit(
                    bdgd.processar_arquivo_no_filho,
                    item,
                    arquivo_zip,
                    config.PASTA_BDGD_PARCIAIS,
                ).result()
            return
        # o processo filho pode falhar de qualquer forma (inclusive morrer: BrokenProcessPool);
        # a falha fica restrita a este arquivo
        except Exception as erro:  # noqa: BLE001
            falhas.append(f"{type(erro).__name__}: {erro}")
            print(f"   falha na extração: {falhas[-1]}")
    raise RuntimeError(falhas[-1])


def coletar(sessao, plano, manter_zips):
    """Baixa, extrai e apaga cada arquivo pendente. Devolve a lista de erros."""
    pendentes = [tarefa for tarefa in plano if tarefa["situacao"] != "processado"]
    erros = []
    for numero, tarefa in enumerate(pendentes, start=1):
        item = tarefa["item"]
        arquivo_zip = config.PASTA_BDGD_RAW / item["arquivo"]
        print(
            f"\n[{numero}/{len(pendentes)}] {item['titulo']}  ->  {nomes(tarefa['cidades'])}"
        )
        try:
            if tarefa["situacao"] != "baixado":
                bdgd.baixar_arquivo(
                    sessao, item["item_id"], arquivo_zip, tarefa["tamanho"]
                )
        except (
            OSError,
            RuntimeError,
        ) as erro:  # o .part fica no disco para a próxima execução continuar
            print(f"\n   ERRO no download: {erro}")
            erros.append(f"{item['titulo']}: {erro}")
            continue
        try:
            extrair_isolado(item, arquivo_zip)
        except RuntimeError as erro:
            print(f"\n   ERRO na extração: {erro}")
            erros.append(f"{item['titulo']}: {erro}")
        finally:
            if not manter_zips:
                arquivo_zip.unlink(missing_ok=True)
                print("   arquivo baixado apagado")
    return erros


def mostrar_cobertura(unificado, cidades, anos):
    """Anos com consumo de cada cidade; aponta cidades ausentes em arquivos já processados
    (distribuidora errada em config.CIDADES?) e anos com mais de uma distribuidora (dupla contagem?)."""
    tabela = bdgd.cobertura(unificado)
    processados = set(zip(unificado["cod_distribuidora"], unificado["ano"]))
    print("\nCobertura por cidade:")
    for cidade in cidades:
        da_cidade = tabela[tabela["cod_ibge"] == cidade.cod_ibge]
        anos_com = set(da_cidade["ano"].tolist())
        faltando = [ano for ano in anos if ano not in anos_com]
        suspeitos = [
            ano
            for ano in faltando
            if any(
                (cod, ano) in processados and atende(cidade, cod, ano)
                for cod in cidade.distribuidoras
            )
        ]
        multiplas = da_cidade.loc[
            da_cidade["distribuidoras"].map(len) > 1, "ano"
        ].tolist()
        linha = f"   {cidade.uf} {cidade.nome:<24} {len(anos_com):>2} ano(s)"
        if faltando:
            linha += f" | sem dado: {faltando}"
        if suspeitos:
            linha += f" | ATENÇÃO: arquivo processado sem a cidade em {suspeitos}"
        if multiplas:
            linha += f" | mais de uma distribuidora em {multiplas} (conferir)"
        print(linha)


def unificar(catalogo, cidades, anos):
    print("\nMontando o dataset das cidades...")
    unificado = bdgd.montar_unificado(config.PASTA_BDGD_PARCIAIS)
    config.salvar_csv(unificado, config.ARQ_CONSUMO_BDGD)
    config.salvar_csv(
        bdgd.montar_manifesto(unificado, catalogo), config.ARQ_MANIFESTO_BDGD
    )
    print(
        f"   {config.ARQ_CONSUMO_BDGD.relative_to(config.RAIZ)}: {br(len(unificado))} linhas, "
        f"{unificado['cod_ibge'].nunique()} cidades, anos {sorted(unificado['ano'].unique().tolist())}"
    )
    print(
        f"   {config.ARQ_MANIFESTO_BDGD.relative_to(config.RAIZ)}: versões da BDGD usadas"
    )
    mostrar_cobertura(unificado, cidades, anos)


def main():
    config.configurar_saida()

    parser = argparse.ArgumentParser(
        description="Passo 1: consumo de energia das cidades do projeto (BDGD/ANEEL)."
    )
    parser.add_argument(
        "--listar", action="store_true", help="só mostra o que seria baixado"
    )
    parser.add_argument(
        "--ano",
        type=interpretar_anos,
        help=f"ano(s): 2024 | 2023,2024 | 2016-2025 (padrão: {config.ANOS_BDGD[0]}-{config.ANOS_BDGD[-1]})",
    )
    parser.add_argument(
        "--ufs", help='UFs separadas por vírgula, ex.: "RN, PB" (padrão: todas)'
    )
    parser.add_argument(
        "--reprocessar",
        action="store_true",
        help="baixa e extrai de novo, mesmo o já processado",
    )
    parser.add_argument(
        "--manter-zips", action="store_true", help="não apaga os arquivos baixados"
    )
    parser.add_argument(
        "--so-unificar",
        action="store_true",
        help="só junta os arquivos já processados (não acessa a internet)",
    )
    args = parser.parse_args()

    cidades = selecionar_cidades(args.ufs)
    anos = args.ano or config.ANOS_BDGD
    config.PASTA_BDGD_RAW.mkdir(parents=True, exist_ok=True)
    config.PASTA_BDGD_PARCIAIS.mkdir(parents=True, exist_ok=True)

    if args.so_unificar:
        try:
            unificar(None, cidades, anos)
        except RuntimeError as erro:
            sys.exit(f"ERRO: {erro}")
        return

    sessao = config.nova_sessao()
    try:
        catalogo = bdgd.baixar_catalogo(sessao)
    except config.ERROS_DE_API as erro:
        sys.exit(f"ERRO ao consultar o catálogo: {erro}")
    config.salvar_csv(catalogo, config.ARQ_CATALOGO_BDGD)

    print(
        f"Cidades: {len(cidades)} | Ano(s) de referência: {', '.join(str(ano) for ano in anos)}"
    )
    plano = montar_plano(sessao, catalogo, cidades, anos, args.reprocessar)
    mostrar_plano(plano, args.manter_zips)
    if args.listar:
        print("\n(--listar: nada foi baixado)")
        return

    erros = coletar(sessao, plano, args.manter_zips)
    try:
        unificar(catalogo, cidades, anos)
    except RuntimeError as erro:
        print(f"\nERRO: {erro}")
    if erros:
        print("\nArquivos com erro (rode de novo para tentar só estes):")
        for erro in erros:
            print(f"   {erro}")


if __name__ == "__main__":
    main()
