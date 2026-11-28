"""Biblioteca da BDGD (ANEEL): catálogo, download e extração do consumo das cidades do projeto.

Fonte, colunas usadas e decisões de tratamento: docs/coleta_energia_bdgd.md.
"""

import re
import shutil
import time
import zipfile

import pandas as pd
import pyogrio
from pyogrio.raw import read as ler_tabela

from config import (
    ARQ_CATALOGO_BDGD,
    CIDADES_POR_IBGE,
    ERROS_DE_API,
    FOLGA_DISCO_GB,
    PAUSA_ENTRE_CONSULTAS,
    atende,
    br,
    configurar_saida,
    formatar_bytes,
    get_json,
    ler_csv,
    salvar_csv,
)

ANEEL_ORG_ID = "J5unWNi0P2dwjI3y"  # organização da ANEEL no ArcGIS
PORTAL_HOST = "dadosabertos-aneel.opendata.arcgis.com"
ARCGIS = "https://www.arcgis.com/sharing/rest"

# Nome dos arquivos da BDGD, ex.: Enel_SP_390_2025-12-31_V10_20260130-1530
RX_TITULO = re.compile(
    r"^(?P<sigla>.+?)_(?P<cod>\d+)_(?P<data>\d{4}-\d{2}-\d{2})_(?P<versao>[A-Za-z]+\d+)_(?P<envio>\d{8}-\d{4})$"
)
# Energia do mês: ENE_xx, ou ENE_P_xx / ENE_F_xx (ponta e fora de ponta) na média e alta tensão
RX_ENERGIA = re.compile(r"^ENE(?:_[PF])?_(\d{2})$", re.IGNORECASE)

# Nível de tensão -> nomes possíveis da tabela de unidades consumidoras no .gdb
TABELAS = {
    "BT": ["UCBT_tab", "UCBT"],
    "MT": ["UCMT_tab", "UCMT"],
    "AT": ["UCAT_tab", "UCAT"],
    "IP": ["PIP"],
}
LINHAS_POR_BLOCO = 500_000
# Falhas esperadas ao ler um arquivo da BDGD: disco (OSError), GDAL/pyogrio (RuntimeError), zip
# corrompido (BadZipFile) e tabela fora do formato esperado (ValueError, KeyError)
ERROS_DE_EXTRACAO = (OSError, RuntimeError, ValueError, KeyError, zipfile.BadZipFile)

MESES = [f"kwh_{mes:02d}" for mes in range(1, 13)]
# Os 6 primeiros dígitos do código IBGE já identificam o município (o 7º é verificador)
CIDADE_POR_PREFIXO = {cod[:6]: cod for cod in CIDADES_POR_IBGE}
CHAVE_AGREGACAO = ["nivel_tensao", "cod_ibge", "clas_sub"]

# Prefixo do código CLAS_SUB -> classe de consumo
CLASSES_DE_CONSUMO = {
    "RE": "Residencial",
    "CO": "Comercial",
    "IN": "Industrial",
    "RU": "Rural",
    "PP": "Poder Público",
    "IP": "Iluminação Pública",
    "SP": "Serviço Público",
    "CP": "Consumo Próprio",
    "CS": "Consumo Próprio",
}

COLUNAS_SAIDA = [
    "ano",
    "data_referencia",
    "cod_distribuidora",
    "distribuidora",
    "arquivo_bdgd",
    "cod_ibge",
    "cidade",
    "uf",
    "nivel_tensao",
    "classe",
    "clas_sub",
    "n_registros",
    "n_com_consumo",
    "kwh_ano",
] + MESES


# =============================================================================
# Catálogo
# =============================================================================
def info_titulo(titulo):
    """Dados extraídos do nome de um arquivo da BDGD, ou None se o nome não segue o padrão."""
    partes = RX_TITULO.match(titulo)
    if partes is None:
        return None
    data = partes["data"]
    return {
        "titulo": titulo,
        "sigla": partes["sigla"],
        "distribuidora": re.sub(r"[_-]+", " ", partes["sigla"]).strip(),
        "cod_distribuidora": int(partes["cod"]),
        "data_referencia": data,
        "ano": int(data[:4]),
        "anual": data.endswith("-12-31"),
        "versao": partes["versao"],
        "envio": partes["envio"],
    }


def _buscar_itens(sessao, org_id):
    """Todos os File Geodatabases publicados pela organização (a busca vem em páginas de 100)."""
    itens = []
    inicio = 1
    while inicio > 0:  # "nextStart" vale -1 na última página
        resposta = get_json(
            sessao,
            f"{ARCGIS}/search",
            params={
                "q": f'orgid:{org_id} AND type:"File Geodatabase"',
                "f": "json",
                "num": 100,
                "start": inicio,
            },
        )
        itens += resposta.get("results", [])
        inicio = resposta.get("nextStart", -1)
        time.sleep(PAUSA_ENTRE_CONSULTAS)
    return itens


def _descobrir_org_id(sessao):
    try:
        return get_json(sessao, f"https://hub.arcgis.com/api/v3/domains/{PORTAL_HOST}")[
            "orgId"
        ]
    except ERROS_DE_API:
        return ANEEL_ORG_ID


def baixar_catalogo(sessao):
    """Tabela com todos os arquivos da BDGD publicados no portal da ANEEL."""
    print("Consultando o catálogo da BDGD no portal da ANEEL...")
    itens = _buscar_itens(sessao, ANEEL_ORG_ID)
    if not itens:  # o código fixo da organização pode ter mudado: pergunta ao portal
        org_id = _descobrir_org_id(sessao)
        if org_id != ANEEL_ORG_ID:
            itens = _buscar_itens(sessao, org_id)

    linhas = []
    for item in itens:
        info = info_titulo(item.get("title", ""))
        if info is None:
            continue
        info["item_id"] = item["id"]
        info["arquivo"] = item.get("name") or f"{info['titulo']}.gdb.zip"
        info["link"] = f"https://{PORTAL_HOST}/datasets/{item['id']}"
        linhas.append(info)
    if not linhas:
        raise RuntimeError(
            f"nenhum arquivo da BDGD encontrado; verifique a internet ou o portal https://{PORTAL_HOST}"
        )

    catalogo = (
        pd.DataFrame(linhas)
        .sort_values(["sigla", "data_referencia", "envio"])
        .reset_index(drop=True)
    )
    print(
        f"   {len(catalogo)} arquivos BDGD encontrados ({catalogo['cod_distribuidora'].nunique()} distribuidoras)."
    )
    return catalogo


def escolher_arquivo(catalogo, cod_distribuidora, ano):
    """Arquivo anual (referência 31/12) com o envio mais recente da distribuidora no ano, ou None."""
    selecionados = catalogo[
        (catalogo["cod_distribuidora"] == cod_distribuidora)
        & (catalogo["ano"] == ano)
        & catalogo["anual"]
    ]
    if selecionados.empty:
        return None
    return selecionados.sort_values("envio").iloc[-1]


def anos_disponiveis(catalogo, cod_distribuidora):
    filtro = (catalogo["cod_distribuidora"] == cod_distribuidora) & catalogo["anual"]
    return sorted(set(catalogo.loc[filtro, "ano"].tolist()))


def tamanho_item(sessao, item_id):
    """Tamanho do arquivo em bytes (a busca do catálogo não informa), ou None se desconhecido."""
    time.sleep(PAUSA_ENTRE_CONSULTAS)
    try:
        tamanho = get_json(
            sessao, f"{ARCGIS}/content/items/{item_id}", params={"f": "json"}
        ).get("size")
    except ERROS_DE_API:
        return None
    return int(tamanho) if tamanho and tamanho > 0 else None


# =============================================================================
# Download (com retomada)
# =============================================================================
def verificar_espaco(pasta, necessario):
    livre = shutil.disk_usage(pasta).free
    if livre < necessario + FOLGA_DISCO_GB * 1024**3:
        raise RuntimeError(
            f"espaço insuficiente em {pasta}: precisa de {formatar_bytes(necessario)} "
            f"+ {FOLGA_DISCO_GB} GB de folga, livre {formatar_bytes(livre)}"
        )


def _transferir(sessao, url, parcial, ja, tamanho):
    """Grava a resposta em `parcial`, pedindo ao servidor só os bytes a partir de `ja`."""
    cabecalho = {"Range": f"bytes={ja}-"} if ja else {}
    with sessao.get(url, headers=cabecalho, stream=True, timeout=(30, 300)) as resposta:
        resposta.raise_for_status()
        if (
            ja and resposta.status_code != 206
        ):  # o servidor ignorou o Range: recomeça do zero
            ja = 0
        total = tamanho or ja + int(resposta.headers.get("Content-Length") or 0)
        baixado, inicio, ultimo_aviso = ja, time.time(), 0.0
        with open(parcial, "ab" if ja else "wb") as arquivo:
            for bloco in resposta.iter_content(chunk_size=1024 * 1024):
                arquivo.write(bloco)
                baixado += len(bloco)
                agora = time.time()
                if agora - ultimo_aviso > 2:
                    velocidade = (baixado - ja) / max(agora - inicio, 1e-6)
                    porcentagem = f"{100 * baixado / total:5.1f}%" if total else ""
                    print(
                        f"\r   baixando {porcentagem}  {formatar_bytes(baixado)} de {formatar_bytes(total)}"
                        f"  ({formatar_bytes(velocidade)}/s)   ",
                        end="",
                        flush=True,
                    )
                    ultimo_aviso = agora
    print()


def baixar_arquivo(sessao, item_id, destino, tamanho):
    """Baixa um item do portal para `destino`. Durante o download o arquivo se chama `<nome>.part`;
    se a conexão cair, a próxima tentativa (ou execução) continua de onde parou."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_name(destino.name + ".part")
    url = f"{ARCGIS}/content/items/{item_id}/data"

    if tamanho and parcial.exists() and parcial.stat().st_size > tamanho:
        parcial.unlink()  # .part maior que o arquivo: corrompido, recomeça
    if tamanho:
        verificar_espaco(
            destino.parent,
            tamanho - (parcial.stat().st_size if parcial.exists() else 0),
        )

    for tentativa in range(1, 7):
        ja = parcial.stat().st_size if parcial.exists() else 0
        try:
            if not (tamanho and ja >= tamanho):
                _transferir(sessao, url, parcial, ja, tamanho)
            if tamanho and parcial.stat().st_size != tamanho:
                raise OSError(
                    f"download incompleto ({parcial.stat().st_size} de {tamanho} bytes)"
                )
            parcial.replace(destino)
            return
        except OSError as erro:  # inclui requests.RequestException
            espera = 15 * tentativa
            print(f"\n   conexão falhou ({erro}); nova tentativa em {espera}s...")
            time.sleep(espera)
    raise RuntimeError("não foi possível baixar o arquivo depois de várias tentativas")


# =============================================================================
# Leitura do .gdb e agregação (somente as cidades do projeto)
# =============================================================================
def abrir_gdb(arquivo_zip):
    """Caminho do .gdb para o GDAL e a pasta extraída (None se leu direto do zip via /vsizip/)."""
    with zipfile.ZipFile(arquivo_zip) as z:
        nomes = z.namelist()
        tamanho_extraido = sum(info.file_size for info in z.infolist())
    primeiro = next((nome for nome in nomes if ".gdb/" in nome.lower()), None)
    if primeiro is None:
        raise RuntimeError("o zip não contém uma pasta .gdb")
    interno = primeiro[: primeiro.lower().find(".gdb/") + len(".gdb")]
    caminho = f"/vsizip/{arquivo_zip.resolve().as_posix()}/{interno}"

    try:
        pyogrio.list_layers(caminho)
        return caminho, None
    except RuntimeError:  # erros do GDAL/pyogrio
        print("   leitura direta do zip falhou; extraindo o arquivo...")
        verificar_espaco(arquivo_zip.parent, tamanho_extraido)
        pasta = arquivo_zip.parent / (arquivo_zip.name + ".extraido")
        with zipfile.ZipFile(arquivo_zip) as z:
            z.extractall(pasta)
        return str(pasta / interno), pasta


def normalizar_mun(mun: pd.Series) -> pd.Series:
    """Código IBGE do município como texto de 7 dígitos.

    Aceita os formatos encontrados na BDGD: "3550308", "3550308.0" (coluna lida como número) e o
    código de 6 dígitos sem o verificador, às vezes com zero à esquerda ("0420540", Celesc 2023).
    Códigos de 6 dígitos são convertidos para o de 7 da cidade do projeto com o mesmo prefixo.
    """
    codigos = mun.astype("string").str.strip().str.replace(r"\.0$", "", regex=True)
    de_seis = codigos.str.lstrip("0").map(CIDADE_POR_PREFIXO)
    return codigos.where(codigos.isin(list(CIDADES_POR_IBGE)), de_seis)


def agregar_bloco(
    df: pd.DataFrame, colunas_mes: dict, nivel: str
) -> pd.DataFrame | None:
    """Soma o consumo de um bloco de linhas por (nível de tensão, município, subclasse), mantendo
    só os municípios das cidades do projeto (config.CIDADES). Devolve None se o bloco não tem nenhuma."""
    codigos = normalizar_mun(df["MUN"])
    eh_cidade = codigos.isin(list(CIDADES_POR_IBGE)).fillna(False).astype(bool)
    if not eh_cidade.any():
        return None
    df = df[eh_cidade]

    out = pd.DataFrame({"nivel_tensao": nivel, "cod_ibge": codigos[eh_cidade]})
    if "CLAS_SUB" in df.columns:
        out["clas_sub"] = df["CLAS_SUB"].fillna("").astype(str).str.strip().str.upper()
    else:  # a tabela de iluminação pública não tem CLAS_SUB
        out["clas_sub"] = "IP" if nivel == "IP" else ""

    for mes, coluna in enumerate(MESES, start=1):
        colunas = colunas_mes.get(mes, [])
        if colunas:
            # valores ausentes ou inválidos viram 0 (atenção: nulo mascarado, ver docs)
            out[coluna] = (
                df[colunas].apply(pd.to_numeric, errors="coerce").fillna(0).sum(axis=1)
            )
        else:
            out[coluna] = 0.0

    out["kwh_ano"] = out[MESES].sum(axis=1)
    out["n_registros"] = 1
    out["n_com_consumo"] = (out["kwh_ano"] > 0).astype(int)
    return out.groupby(CHAVE_AGREGACAO, as_index=False).sum(numeric_only=True)


def _colunas_energia(campos):
    """{número do mês: [colunas de energia daquele mês]}."""
    colunas_mes = {}
    for campo in campos:
        achou = RX_ENERGIA.match(campo)
        if achou:
            colunas_mes.setdefault(int(achou.group(1)), []).append(campo)
    return colunas_mes


def processar_bdgd(gdb: str) -> pd.DataFrame:
    """Lê as tabelas de consumo do .gdb em blocos e devolve o consumo das cidades somado por
    (nível de tensão, município, subclasse)."""
    camadas = {linha[0].upper(): linha[0] for linha in pyogrio.list_layers(gdb)}
    partes = []
    for nivel, candidatas in TABELAS.items():
        camada = next(
            (camadas[c.upper()] for c in candidatas if c.upper() in camadas), None
        )
        if camada is None:
            print(f"   aviso: tabela {candidatas[0]} não existe neste arquivo")
            continue

        info = pyogrio.read_info(gdb, layer=camada)
        campos = list(info["fields"])
        colunas_mes = _colunas_energia(campos)
        if "MUN" not in campos or not colunas_mes:
            print(f"   aviso: {camada} não tem as colunas MUN/ENE_xx; ignorada")
            continue

        colunas = ["MUN"] + (["CLAS_SUB"] if "CLAS_SUB" in campos else [])
        colunas += [campo for mes in sorted(colunas_mes) for campo in colunas_mes[mes]]
        total = int(
            info.get("features") or -1
        )  # -1 = o arquivo não informa a quantidade

        lidos = 0
        while total < 0 or lidos < total:
            resultado = ler_tabela(
                gdb,
                layer=camada,
                columns=colunas,
                read_geometry=False,
                skip_features=lidos,
                max_features=LINHAS_POR_BLOCO,
            )
            meta, dados = resultado[0], resultado[3]
            n = len(dados[0]) if len(dados) else 0
            if n == 0:
                break
            agregado = agregar_bloco(
                pd.DataFrame(dict(zip(meta["fields"], dados))), colunas_mes, nivel
            )
            if agregado is not None:
                partes.append(agregado)
            lidos += n
            print(
                f"\r   {camada:<9} {br(lidos):>12} registros lidos", end="", flush=True
            )
            if n < LINHAS_POR_BLOCO:
                break
        print()

    if not partes:
        raise RuntimeError(
            "nenhuma cidade do projeto encontrada nas tabelas do arquivo"
        )
    return (
        pd.concat(partes)
        .groupby(CHAVE_AGREGACAO, as_index=False)
        .sum(numeric_only=True)
    )


def processar_arquivo_no_filho(item, arquivo_zip, pasta_parciais):
    """Ponto de entrada da extração num processo Python separado (ver 1_coletar_bdgd.extrair_isolado).

    A leitura do .gdb usa bibliotecas nativas (GDAL/pyogrio); numa coleta longa, elas chegaram a
    corromper a memória do processo. Num processo próprio, uma falha atinge só o arquivo da vez.
    """
    configurar_saida()
    return processar_arquivo(item, arquivo_zip, pasta_parciais)


def processar_arquivo(item, arquivo_zip, pasta_parciais):
    """Extrai o consumo das cidades de um .gdb.zip e salva em <pasta_parciais>/<titulo>.csv."""
    gdb, pasta_extraida = abrir_gdb(arquivo_zip)
    try:
        resultado = processar_bdgd(gdb)
    finally:
        if pasta_extraida is not None:
            shutil.rmtree(pasta_extraida, ignore_errors=True)

    identificacao = {
        "ano": item["ano"],
        "data_referencia": item["data_referencia"],
        "cod_distribuidora": item["cod_distribuidora"],
        "distribuidora": item["distribuidora"],
        "arquivo_bdgd": item["titulo"],
    }
    for posicao, (coluna, valor) in enumerate(identificacao.items()):
        resultado.insert(posicao, coluna, valor)
    # arredonda para tirar resíduos de ponto flutuante
    resultado[MESES + ["kwh_ano"]] = resultado[MESES + ["kwh_ano"]].round(3)

    destino = pasta_parciais / f"{item['titulo']}.csv"
    salvar_csv(resultado, destino)
    consumo_por_cidade = resultado.groupby("cod_ibge")["kwh_ano"].sum().to_dict()
    for cod_ibge, kwh in consumo_por_cidade.items():
        print(
            f"   OK: {CIDADES_POR_IBGE[str(cod_ibge)].nome} consumiu {br(kwh / 1e6, 1)} GWh em {item['ano']}"
        )
    return destino


# =============================================================================
# Unificação
# =============================================================================
def classe_consumo(codigo):
    """Classe de consumo a partir do código CLAS_SUB: 'RE1' -> 'Residencial'."""
    codigo = (codigo or "").strip().upper()
    for prefixo, nome in CLASSES_DE_CONSUMO.items():
        if codigo.startswith(prefixo):
            return nome
    return "Não informado"


def parciais_mais_recentes(pasta_parciais):
    """CSVs parciais a unificar. Se houver mais de uma versão da mesma distribuidora e ano, fica só
    a mais recente (arquivo anual primeiro, depois o último envio), para não somar duas vezes."""
    escolhidos = {}
    for csv in pasta_parciais.glob("*.csv"):
        info = info_titulo(csv.stem)
        if info is None:
            continue
        chave = (info["cod_distribuidora"], info["ano"])
        atual = escolhidos.get(chave)
        if atual is None or (info["anual"], info["envio"]) > (
            atual[0]["anual"],
            atual[0]["envio"],
        ):
            if atual is not None:
                print(
                    f"   aviso: ignorando {atual[0]['titulo']} (há versão mais recente: {info['titulo']})"
                )
            escolhidos[chave] = (info, csv)
        else:
            print(
                f"   aviso: ignorando {info['titulo']} (há versão mais recente: {atual[0]['titulo']})"
            )
    return [
        csv
        for info, csv in sorted(
            escolhidos.values(), key=lambda par: (par[0]["ano"], par[0]["titulo"])
        )
    ]


def descartar_distribuidora_inesperada(df: pd.DataFrame) -> pd.DataFrame:
    """Mantém o consumo de cada cidade só das distribuidoras que a atendiam naquele ano
    (config.CIDADES e config.VIGENCIA).

    Arquivos de outras distribuidoras às vezes trazem algumas UCs cadastradas com o código de uma
    cidade do projeto (ex.: o arquivo da Amazonas Energia com o código de Cruzeiro do Sul-AC, ou
    1 UC de Campina Grande na Energisa Paraíba antes de 2023); somá-las inflaria a contagem de UCs.
    """
    esperada = [
        atende(CIDADES_POR_IBGE[cod_ibge], int(cod_distribuidora), int(ano))
        for cod_ibge, cod_distribuidora, ano in zip(
            df["cod_ibge"], df["cod_distribuidora"], df["ano"], strict=True
        )
    ]
    inesperadas = df[[not ok for ok in esperada]]
    if not inesperadas.empty:
        resumo = (
            inesperadas.groupby(["cod_ibge", "cod_distribuidora", "ano"])["kwh_ano"]
            .sum()
            .reset_index()
        )
        print(
            "   aviso: consumo descartado por vir de distribuidora que não atende a cidade:"
        )
        for linha in resumo.itertuples(index=False):
            nome = CIDADES_POR_IBGE[str(linha.cod_ibge)].nome
            print(
                f"      {nome}: distribuidora {linha.cod_distribuidora}, {linha.ano}, "
                f"{br(linha.kwh_ano)} kWh"
            )
    return df[esperada].copy()


def montar_unificado(pasta_parciais):
    """Junta os parciais em uma tabela só, com classe, nome da cidade e UF."""
    arquivos = parciais_mais_recentes(pasta_parciais)
    if not arquivos:
        raise RuntimeError(f"nenhum arquivo processado em {pasta_parciais}")
    tabelas = [
        ler_csv(
            arquivo,
            dtype={"cod_ibge": str, "clas_sub": str},
            keep_default_na=False,
            na_values=[""],
        )
        for arquivo in arquivos
    ]
    df = pd.concat(tabelas, ignore_index=True)
    df = df[df["cod_ibge"].isin(list(CIDADES_POR_IBGE))]
    df = descartar_distribuidora_inesperada(df)

    df["clas_sub"] = df["clas_sub"].fillna("")
    df["classe"] = df["clas_sub"].map(classe_consumo)
    df["cidade"] = df["cod_ibge"].map(
        {cod: c.nome for cod, c in CIDADES_POR_IBGE.items()}
    )
    df["uf"] = df["cod_ibge"].map({cod: c.uf for cod, c in CIDADES_POR_IBGE.items()})
    df[MESES + ["kwh_ano"]] = df[MESES + ["kwh_ano"]].round(3)
    ordem = ["ano", "uf", "cidade", "nivel_tensao", "clas_sub", "cod_distribuidora"]
    return df[COLUNAS_SAIDA].sort_values(ordem).reset_index(drop=True)


def cobertura(unificado):
    """Consumo anual e distribuidoras que contribuíram, por cidade e ano (para conferir a coleta)."""
    agrupado = unificado.groupby(["cod_ibge", "cidade", "uf", "ano"])
    return agrupado.agg(
        kwh_ano=("kwh_ano", "sum"),
        distribuidoras=("cod_distribuidora", lambda cods: sorted(set(cods))),
    ).reset_index()


def montar_manifesto(unificado, catalogo=None):
    """Lista dos arquivos da BDGD que compõem o dataset (com id e link do portal), para rastreabilidade."""
    usados = unificado[
        ["ano", "cod_distribuidora", "distribuidora", "arquivo_bdgd", "data_referencia"]
    ]
    usados = usados.drop_duplicates()
    if catalogo is None and ARQ_CATALOGO_BDGD.exists():
        catalogo = ler_csv(ARQ_CATALOGO_BDGD)
    if catalogo is not None:
        usados = usados.merge(
            catalogo[["titulo", "envio", "item_id", "link"]],
            left_on="arquivo_bdgd",
            right_on="titulo",
            how="left",
        ).drop(columns="titulo")
    return usados.sort_values(["ano", "cod_distribuidora"]).reset_index(drop=True)
