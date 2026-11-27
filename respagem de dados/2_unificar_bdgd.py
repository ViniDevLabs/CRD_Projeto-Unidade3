#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# =============================================================================
# PASSO 2 de 2 - Unificar a BDGD em um dataset
# =============================================================================
#
# Lê todos os arquivos da BDGD baixados no PASSO 1 (1_baixar_bdgd.py), soma o consumo
# de energia de cada unidade consumidora por município, classe e nível de tensão, e junta
# tudo em um único dataset. Também gera um Excel comparando as capitais.
#
# COMO USAR (no Prompt de Comando, dentro da pasta deste arquivo, com a venv ativada:
# rode antes  .venv\Scripts\activate  ou troque "python" por ".venv\Scripts\python"):
#     python 2_unificar_bdgd.py                     processa tudo o que foi baixado
#     python 2_unificar_bdgd.py --apagar-zips       apaga cada .zip depois de processar (libera espaço)
#     python 2_unificar_bdgd.py --apenas-capitais   dataset só com as capitais
#     python 2_unificar_bdgd.py --reprocessar       lê de novo os zips, mesmo os já processados
#
# ARQUIVOS GERADOS NA PASTA DE RESULTADOS:
#     bdgd_consumo_unificado.csv   dataset unificado: município x classe x nível de tensão, consumo mês a mês (kWh)
#     comparativo_capitais.xlsx    resumo pronto para comparar as capitais (total, por classe, per capita, mensal)
#     parciais\                    resultado de cada arquivo da BDGD (rodar de novo não precisa reler os zips)
#
# Funciona com qualquer arquivo da BDGD colocado na pasta de downloads, não só os das capitais.
# =============================================================================

import argparse           # lê as opções digitadas no Prompt de Comando (--apagar-zips...)
import re                 # expressões regulares (usadas para "ler" o nome dos arquivos)
import shutil             # apaga pastas inteiras
import sys                # encerra o programa com uma mensagem
import time               # pausas entre tentativas
import zipfile            # abre arquivos .zip
from pathlib import Path  # caminhos de pastas e arquivos (o operador / junta pasta + nome)

try:
    import pandas as pd
    import pyogrio
    import requests
    from pyogrio.raw import read as ler_tabela  # lê uma tabela do arquivo .gdb
except ImportError as erro:
    mensagem = "Falta instalar a biblioteca '" + str(erro.name) + "'. Rode no Prompt de Comando:\n"
    mensagem = mensagem + "    pip install -r requirements.txt"
    sys.exit(mensagem)

# =============================================================================
# CONFIGURAÇÃO (as mesmas pastas do 1_baixar_bdgd.py)
# =============================================================================
PASTA_DOWNLOADS = Path.home() / "bdgd_aneel_downloads"          # C:\Users\yagog\bdgd_aneel_downloads
# O r antes das aspas faz o Python tratar as barras \ como texto normal
PASTA_RESULTADOS = Path(r"C:\Users\yagog\OneDrive\Desktop\respagem de dados")

IBGE = "https://servicodados.ibge.gov.br/api"

# Capitais: código IBGE -> (nome, UF). Usadas para montar o comparativo.
CAPITAIS = {
    "3550308": ("São Paulo", "SP"),
    "3304557": ("Rio de Janeiro", "RJ"),
    "5300108": ("Brasília", "DF"),
    "2304400": ("Fortaleza", "CE"),
    "2927408": ("Salvador", "BA"),
    "3106200": ("Belo Horizonte", "MG"),
    "1302603": ("Manaus", "AM"),
    "4106902": ("Curitiba", "PR"),
    "2611606": ("Recife", "PE"),
    "5208707": ("Goiânia", "GO"),
    "1501402": ("Belém", "PA"),
    "4314902": ("Porto Alegre", "RS"),
    "2111300": ("São Luís", "MA"),
    "2704302": ("Maceió", "AL"),
    "5002704": ("Campo Grande", "MS"),
    "2211001": ("Teresina", "PI"),
    "2507507": ("João Pessoa", "PB"),
    "2408102": ("Natal", "RN"),
    "5103403": ("Cuiabá", "MT"),
    "2800308": ("Aracaju", "SE"),
    "4205407": ("Florianópolis", "SC"),
    "1100205": ("Porto Velho", "RO"),
    "1600303": ("Macapá", "AP"),
    "1200401": ("Rio Branco", "AC"),
    "3205309": ("Vitória", "ES"),
    "1400100": ("Boa Vista", "RR"),
    "1721000": ("Palmas", "TO"),
}

# Tabelas da BDGD com o consumo das unidades consumidoras (UC):
#   UCBT = baixa tensão (casas, comércio pequeno)  UCMT = média tensão  UCAT = alta tensão (indústrias)
#   PIP  = pontos de iluminação pública
# Cada linha: [nível de tensão, [nomes possíveis da tabela no arquivo]]
TABELAS = [
    ["BT", ["UCBT_tab", "UCBT"]],
    ["MT", ["UCMT_tab", "UCMT"]],
    ["AT", ["UCAT_tab", "UCAT"]],
    ["IP", ["PIP"]],
]

# Energia mensal em kWh: ENE_01..ENE_12; na alta tensão vem separada em ponta (ENE_P_xx) e
# fora de ponta (ENE_F_xx). A expressão abaixo reconhece as três formas e guarda o número do mês.
RX_ENERGIA = re.compile(r"^ENE(?:_[PF])?_(\d{2})$", re.IGNORECASE)

# Padrão do nome dos arquivos da BDGD. Exemplo: Enel_SP_390_2025-12-31_V10_20260130-1530
#   sigla = Enel_SP   cod = 390   data = 2025-12-31   versao = V10   envio = 20260130-1530
RX_TITULO = re.compile(
    r"^(?P<sigla>.+?)_(?P<cod>\d+)_(?P<data>\d{4}-\d{2}-\d{2})_(?P<versao>[A-Za-z]+\d+)_(?P<envio>\d{8}-\d{4})$"
)

LINHAS_POR_BLOCO = 500000  # quantas linhas ler de cada vez (para não estourar a memória)

MESES = ["kwh_01", "kwh_02", "kwh_03", "kwh_04", "kwh_05", "kwh_06",
         "kwh_07", "kwh_08", "kwh_09", "kwh_10", "kwh_11", "kwh_12"]

# Formato dos CSV: separador ";" e vírgula decimal, para abrir direto no Excel em português
CSV_SEPARADOR = ";"
CSV_DECIMAL = ","
CSV_CODIFICACAO = "utf-8-sig"

# Classe de consumo a partir do começo do código CLAS_SUB: [prefixo, nome da classe]
CLASSES_DE_CONSUMO = [
    ["RE", "Residencial"],
    ["CO", "Comercial"],
    ["IN", "Industrial"],
    ["RU", "Rural"],
    ["PP", "Poder Público"],
    ["IP", "Iluminação Pública"],
    ["SP", "Serviço Público"],
    ["CP", "Consumo Próprio"],
    ["CS", "Consumo Próprio"],
]

# Nome por extenso de cada nível de tensão (usado na aba "Por nivel de tensao")
NOMES_NIVEIS_TENSAO = {
    "BT": "Baixa tensão",
    "MT": "Média tensão",
    "AT": "Alta tensão",
    "IP": "Iluminação pública",
}


# =============================================================================
# UTILIDADES
# =============================================================================
def br(numero, casas=0):
    """Formata um número no padrão brasileiro. Exemplo: br(1234.5, 1) -> '1.234,5'"""
    # 1º) formata no padrão americano, com vírgula nos milhares: 1234.5 -> "1,234.5"
    formato = ",." + str(casas) + "f"
    texto = format(numero, formato)
    # 2º) troca vírgula por ponto e ponto por vírgula (usando "X" como passo intermediário)
    texto = texto.replace(",", "X")
    texto = texto.replace(".", ",")
    texto = texto.replace("X", ".")
    return texto


def classe_consumo(codigo):
    """Converte o código CLAS_SUB no nome da classe. Exemplo: 'RE1' -> 'Residencial'"""
    if not codigo:
        codigo = ""
    codigo = codigo.strip()
    codigo = codigo.upper()
    for par in CLASSES_DE_CONSUMO:
        prefixo = par[0]
        nome = par[1]
        if codigo.startswith(prefixo):
            return nome
    return "Não informado"


def get_json(sessao, url, params=None, tentativas=4):
    """Consulta uma URL e devolve a resposta (JSON) já convertida em dicionário/lista.
    Se der erro, espera um pouco e tenta de novo, até 'tentativas' vezes."""
    for tentativa in range(1, tentativas + 1):
        try:
            resposta = sessao.get(url, params=params, timeout=60)
            resposta.raise_for_status()  # dá erro se o servidor respondeu com falha (404, 500...)
            return resposta.json()
        except Exception as erro:
            if tentativa == tentativas:
                raise  # era a última tentativa: deixa o erro seguir adiante
            endereco = url.split("?")[0]
            print(f"   (falha ao consultar {endereco}: {erro}; tentando de novo)")
            time.sleep(5 * tentativa)


def info_titulo(titulo):
    """Extrai distribuidora, código, data e versão do nome do arquivo da BDGD.
    Devolve um dicionário, ou None se o nome não segue o padrão."""
    partes = RX_TITULO.match(titulo)
    if partes is None:
        return None

    data = partes.group("data")
    # nome da distribuidora: a sigla trocando "_" e "-" por espaço. Ex.: "Enel_SP" -> "Enel SP"
    distribuidora = re.sub(r"[_-]+", " ", partes.group("sigla"))
    distribuidora = distribuidora.strip()

    info = {}
    info["titulo"] = titulo
    info["distribuidora"] = distribuidora
    info["cod_distribuidora"] = int(partes.group("cod"))
    info["data_referencia"] = data
    info["ano"] = int(data[0:4])             # os 4 primeiros caracteres da data
    info["anual"] = data.endswith("-12-31")  # arquivo anual = data de referência 31/12
    info["envio"] = partes.group("envio")
    return info


# =============================================================================
# 1) QUAIS ARQUIVOS PROCESSAR
# =============================================================================
def eh_mais_recente(novo, atual):
    """True se o arquivo 'novo' deve substituir o 'atual' (mesma distribuidora e ano).
    Primeiro critério: arquivo anual (31/12) ganha de arquivo não anual.
    Segundo critério (empate): ganha o enviado por último."""
    if novo["anual"] and not atual["anual"]:
        return True
    if atual["anual"] and not novo["anual"]:
        return False
    return novo["envio"] > atual["envio"]


def ordem_ano_titulo(info):
    """Critério de ordenação dos arquivos: primeiro pelo ano, depois pelo nome."""
    return (info["ano"], info["titulo"])


def localizar_arquivos(pasta_downloads, pasta_parciais):
    """Junta os zips baixados e os já processados; se houver mais de uma versão da mesma
    distribuidora/ano, usa só a mais recente (para não somar duas vezes)."""
    # encontrados[titulo] = informações do arquivo
    encontrados = {}

    # Arquivos .zip baixados no passo 1
    for arquivo_zip in pasta_downloads.glob("*.gdb.zip"):
        nome = arquivo_zip.name
        titulo = nome[0:len(nome) - len(".gdb.zip")]  # o nome sem o ".gdb.zip" do final
        info = info_titulo(titulo)
        if info is not None:
            info["zip"] = arquivo_zip
            encontrados[info["titulo"]] = info

    # Resultados (.csv) de arquivos já processados antes
    for csv in pasta_parciais.glob("*.csv"):
        info = info_titulo(csv.stem)  # .stem = nome do arquivo sem a extensão
        if info is not None:
            titulo = info["titulo"]
            if titulo not in encontrados:
                info["zip"] = None  # o .zip não está mais na pasta
                encontrados[titulo] = info
            encontrados[titulo]["parcial"] = csv

    # Para cada (distribuidora, ano) fica só a versão mais recente
    escolhidos = {}
    for titulo in encontrados:
        info = encontrados[titulo]
        chave = (info["cod_distribuidora"], info["ano"])
        if chave in escolhidos:
            atual = escolhidos[chave]
        else:
            atual = None

        if atual is None or eh_mais_recente(info, atual):
            if atual is not None:
                print(f"   aviso: ignorando {atual['titulo']} (há versão mais recente: {info['titulo']})")
            escolhidos[chave] = info
        else:
            print(f"   aviso: ignorando {info['titulo']} (há versão mais recente: {atual['titulo']})")

    lista = list(escolhidos.values())
    lista = sorted(lista, key=ordem_ano_titulo)
    return lista


# =============================================================================
# 2) LEITURA DA BDGD E AGREGAÇÃO POR MUNICÍPIO / CLASSE
# =============================================================================
def abrir_gdb(arquivo_zip):
    """Devolve o caminho do .gdb para o GDAL (a biblioteca que lê o arquivo).
    Tenta ler direto de dentro do zip; se não der, extrai o zip numa pasta.
    Devolve dois valores: (caminho do .gdb, pasta extraída ou None se não precisou extrair)."""
    with zipfile.ZipFile(arquivo_zip) as z:
        nomes = z.namelist()

    # procura o primeiro arquivo que está dentro de uma pasta .gdb
    primeiro = None
    for nome in nomes:
        if ".gdb/" in nome.lower():
            primeiro = nome
            break
    if primeiro is None:
        raise RuntimeError("o zip não contém uma pasta .gdb")

    # nome da pasta .gdb dentro do zip (tudo até o ".gdb", inclusive)
    posicao = primeiro.lower().find(".gdb/")
    interno = primeiro[0:posicao + 4]
    # "/vsizip/" é o jeito do GDAL ler um arquivo de dentro de um zip sem extrair
    caminho = "/vsizip/" + arquivo_zip.resolve().as_posix() + "/" + interno

    try:
        pyogrio.list_layers(caminho)  # só um teste: dá erro se não conseguir abrir
        return caminho, None
    except Exception:
        print("   lendo direto do zip não funcionou; extraindo (precisa de mais espaço em disco)...")
        pasta = arquivo_zip.parent / (arquivo_zip.name + ".extraido")
        with zipfile.ZipFile(arquivo_zip) as z:
            z.extractall(pasta)
        return str(pasta / interno), pasta


def agregar_bloco(df, colunas_mes, nivel):
    """Soma o consumo de um bloco de linhas por (nível de tensão, município, classe).
    df          = linhas lidas da tabela da BDGD
    colunas_mes = {número do mês: [colunas de energia daquele mês]}
    nivel       = "BT", "MT", "AT" ou "IP" """
    # Código IBGE do município como texto, sem espaços e sem ".0" no final (ex.: "3550308.0" -> "3550308")
    codigos = df["MUN"].fillna("")
    codigos = codigos.astype(str)
    codigos = codigos.str.strip()
    codigos = codigos.str.replace(r"\.0$", "", regex=True)
    out = pd.DataFrame({"nivel_tensao": nivel, "cod_ibge": codigos})

    # Código da classe de consumo (a tabela de iluminação pública não tem essa coluna)
    if "CLAS_SUB" in df.columns:
        classes = df["CLAS_SUB"].fillna("")
        classes = classes.astype(str)
        classes = classes.str.strip()
        classes = classes.str.upper()
        out["clas_sub"] = classes
    else:
        if nivel == "IP":
            out["clas_sub"] = "IP"
        else:
            out["clas_sub"] = ""

    # Consumo de cada mês = soma das colunas de energia daquele mês
    numero_mes = 0
    for nome_coluna in MESES:
        numero_mes = numero_mes + 1
        if numero_mes in colunas_mes:
            colunas_do_mes = colunas_mes[numero_mes]
        else:
            colunas_do_mes = []

        if len(colunas_do_mes) > 0:
            valores = df[colunas_do_mes]
            valores = valores.apply(pd.to_numeric, errors="coerce")  # texto inválido vira vazio (NaN)
            valores = valores.fillna(0)                              # vazio vira 0
            out[nome_coluna] = valores.sum(axis=1)                   # soma as colunas, linha a linha
        else:
            out[nome_coluna] = 0.0

    out["kwh_ano"] = out[MESES].sum(axis=1)
    out["n_registros"] = 1
    out["n_com_consumo"] = (out["kwh_ano"] > 0).astype(int)  # 1 se consumiu algo no ano, 0 se não

    agrupado = out.groupby(["nivel_tensao", "cod_ibge", "clas_sub"], as_index=False)
    return agrupado.sum(numeric_only=True)


def processar_bdgd(gdb):
    """Lê as tabelas de consumo do arquivo .gdb e devolve o consumo somado por
    (nível de tensão, município, classe)."""
    # camadas[NOME EM MAIÚSCULAS] = nome original da tabela no arquivo
    camadas = {}
    lista_camadas = pyogrio.list_layers(gdb)  # cada linha: [nome, tipo de geometria]
    for linha in lista_camadas:
        nome = linha[0]
        camadas[nome.upper()] = nome

    partes = []
    for tabela in TABELAS:
        nivel = tabela[0]
        candidatas = tabela[1]

        # procura o primeiro dos nomes possíveis que existe neste arquivo
        camada = None
        for candidata in candidatas:
            if candidata.upper() in camadas:
                camada = camadas[candidata.upper()]
                break
        if camada is None:
            print(f"   aviso: tabela {candidatas[0]} não existe neste arquivo")
            continue

        info = pyogrio.read_info(gdb, layer=camada)
        campos = list(info["fields"])

        # colunas_mes[número do mês] = [colunas de energia daquele mês]
        colunas_mes = {}
        for campo in campos:
            achou = RX_ENERGIA.match(campo)
            if achou is not None:
                numero_mes = int(achou.group(1))
                if numero_mes not in colunas_mes:
                    colunas_mes[numero_mes] = []
                colunas_mes[numero_mes].append(campo)

        if "MUN" not in campos or len(colunas_mes) == 0:
            print(f"   aviso: {camada} não tem as colunas MUN/ENE_xx; ignorada")
            continue

        # colunas que serão lidas: MUN, CLAS_SUB (se existir) e as de energia, na ordem dos meses
        colunas = ["MUN"]
        if "CLAS_SUB" in campos:
            colunas.append("CLAS_SUB")
        meses_ordenados = sorted(colunas_mes.keys())
        for numero_mes in meses_ordenados:
            for campo in colunas_mes[numero_mes]:
                colunas.append(campo)

        # total de linhas da tabela (-1 se o arquivo não informar)
        quantidade = info.get("features")
        if not quantidade:
            quantidade = -1
        total = int(quantidade)

        # lê a tabela em blocos de LINHAS_POR_BLOCO linhas
        lidos = 0
        while total < 0 or lidos < total:
            resultado = ler_tabela(gdb, layer=camada, columns=colunas, read_geometry=False,
                                   skip_features=lidos, max_features=LINHAS_POR_BLOCO)
            # a leitura devolve 4 coisas: (informações, ids, geometrias, dados das colunas)
            meta = resultado[0]
            dados = resultado[3]

            if len(dados) > 0:
                n = len(dados[0])  # quantas linhas vieram neste bloco
            else:
                n = 0
            if n == 0:
                break

            # monta a tabela do bloco: {nome da coluna: valores}
            nomes_campos = meta["fields"]
            colunas_lidas = {}
            for posicao in range(len(nomes_campos)):
                colunas_lidas[nomes_campos[posicao]] = dados[posicao]
            bloco = pd.DataFrame(colunas_lidas)

            partes.append(agregar_bloco(bloco, colunas_mes, nivel))
            lidos = lidos + n

            # o \r volta ao começo da linha, para reescrever o progresso no mesmo lugar
            # ljust/rjust completam com espaços à direita/esquerda (para alinhar)
            print(f"\r   {camada.ljust(9)} {br(lidos).rjust(12)} registros lidos", end="", flush=True)

            if n < LINHAS_POR_BLOCO:
                break  # veio menos que um bloco cheio: era o último
        print()

    if len(partes) == 0:
        raise RuntimeError("nenhuma tabela de consumo encontrada no arquivo")

    juntos = pd.concat(partes)
    juntos = juntos.groupby(["nivel_tensao", "cod_ibge", "clas_sub"], as_index=False)
    return juntos.sum(numeric_only=True)


def processar_arquivo(info, pasta_parciais):
    """Processa um .zip da BDGD e salva o resultado em parciais\\<titulo>.csv"""
    gdb, pasta_extraida = abrir_gdb(info["zip"])
    try:
        resultado = processar_bdgd(gdb)
    finally:
        # "finally" roda sempre, mesmo se der erro: apaga a pasta extraída (se houver)
        if pasta_extraida is not None:
            shutil.rmtree(pasta_extraida, ignore_errors=True)

    # Acrescenta colunas de identificação no começo da tabela. Cada insert(0, ...) coloca a
    # coluna na primeira posição, então a ordem final fica:
    # ano, data_referencia, cod_distribuidora, distribuidora, arquivo_bdgd, ...
    resultado.insert(0, "arquivo_bdgd", info["titulo"])
    resultado.insert(0, "distribuidora", info["distribuidora"])
    resultado.insert(0, "cod_distribuidora", info["cod_distribuidora"])
    resultado.insert(0, "data_referencia", info["data_referencia"])
    resultado.insert(0, "ano", info["ano"])

    destino = pasta_parciais / (info["titulo"] + ".csv")
    resultado.to_csv(destino, index=False, sep=CSV_SEPARADOR, decimal=CSV_DECIMAL, encoding=CSV_CODIFICACAO)

    # mostra o consumo das capitais que aparecem neste arquivo
    for codigo in CAPITAIS:
        nome = CAPITAIS[codigo][0]
        linhas_da_capital = resultado["cod_ibge"] == codigo
        kwh = resultado.loc[linhas_da_capital, "kwh_ano"].sum()
        if kwh != 0:
            print(f"   OK: {nome} consumiu {br(kwh / 1e6, 1)} GWh em {info['ano']}")
    return destino


# =============================================================================
# 3) IBGE: NOMES DOS MUNICÍPIOS E POPULAÇÃO
# =============================================================================
def nomes_municipios(sessao):
    """Tabela com código IBGE, nome e UF de todos os municípios do Brasil.
    Se o site do IBGE falhar, usa só as capitais."""
    try:
        dados = get_json(sessao, IBGE + "/v1/localidades/municipios", params={"view": "nivelado"})
        codigos = []
        nomes = []
        ufs = []
        for municipio in dados:
            codigos.append(str(municipio["municipio-id"]))
            nomes.append(municipio["municipio-nome"])
            ufs.append(municipio["UF-sigla"])
        return pd.DataFrame({"cod_ibge": codigos, "municipio": nomes, "uf": ufs})
    except Exception as erro:
        print(f"   aviso: não consegui baixar os nomes dos municípios do IBGE ({erro}); uso só os das capitais")
        linhas = []
        for codigo in CAPITAIS:
            nome = CAPITAIS[codigo][0]
            uf = CAPITAIS[codigo][1]
            linhas.append({"cod_ibge": codigo, "municipio": nome, "uf": uf})
        return pd.DataFrame(linhas)


def ano_mais_proximo(anos_com_dado, ano):
    """Dos anos que têm população, escolhe o mais próximo de 'ano'.
    Se houver empate (ex.: um ano antes e um depois), escolhe o mais recente."""
    melhor = None
    for ano_disponivel in anos_com_dado:
        if melhor is None:
            melhor = ano_disponivel
        else:
            distancia_nova = abs(ano_disponivel - ano)
            distancia_melhor = abs(melhor - ano)
            if distancia_nova < distancia_melhor:
                melhor = ano_disponivel
            elif distancia_nova == distancia_melhor and ano_disponivel > melhor:
                melhor = ano_disponivel
    return melhor


def populacao(sessao, codigos, anos):
    """Devolve um dicionário {(cod_ibge, ano): (população, fonte)} usando a estimativa do IBGE
    do ano (ou a do ano mais próximo)."""
    # series[codigo][ano] = (população, fonte)
    series = {}
    for codigo in codigos:
        series[codigo] = {}
    locais = ",".join(codigos)

    # Duas consultas ao IBGE: primeiro as estimativas anuais; depois o Censo 2022 (para completar)
    consultas = [
        {"agregado": "6579", "periodos": "-20", "variavel": "9324", "fonte": "IBGE - estimativa {ano}"},
        {"agregado": "4709", "periodos": "2022", "variavel": "93", "fonte": "IBGE - Censo 2022"},
    ]
    for consulta in consultas:
        agregado = consulta["agregado"]
        try:
            url = (IBGE + "/v3/agregados/" + agregado + "/periodos/" + consulta["periodos"]
                   + "/variaveis/" + consulta["variavel"])
            dados = get_json(sessao, url, params={"localidades": "N6[" + locais + "]"})
            lista_series = dados[0]["resultados"][0]["series"]
            for serie in lista_series:
                valores_por_ano = serie["serie"]  # {"2021": "12345678", "2022": "...", ...}
                for ano in valores_por_ano:
                    valor = valores_por_ano[ano]
                    if valor and valor.isdigit():  # ignora valores vazios ou não numéricos
                        serie_do_municipio = series[serie["localidade"]["id"]]
                        ano_numero = int(ano)
                        habitantes = int(valor)
                        fonte = consulta["fonte"].replace("{ano}", ano)
                        # guarda só o primeiro valor encontrado para cada ano
                        if ano_numero not in serie_do_municipio:
                            serie_do_municipio[ano_numero] = (habitantes, fonte)
        except Exception as erro:
            print(f"   aviso: falha ao consultar população no IBGE (tabela {agregado}): {erro}")

    resultado = {}
    for codigo in codigos:
        for ano in anos:
            anos_com_dado = series[codigo]
            if len(anos_com_dado) > 0:
                melhor = ano_mais_proximo(anos_com_dado, ano)
                resultado[(codigo, ano)] = anos_com_dado[melhor]
    return resultado


# =============================================================================
# 4) DATASET UNIFICADO E COMPARATIVO
# =============================================================================
def montar_unificado(parciais, municipios):
    """Junta todos os CSV de parciais\\ numa tabela só, com nome do município, UF e classe."""
    tabelas = []
    for arquivo in parciais:
        tabela = pd.read_csv(arquivo, dtype={"cod_ibge": str, "clas_sub": str}, keep_default_na=False,
                             na_values=[""], sep=CSV_SEPARADOR, decimal=CSV_DECIMAL, encoding=CSV_CODIFICACAO)
        tabelas.append(tabela)
    df = pd.concat(tabelas, ignore_index=True)

    df["clas_sub"] = df["clas_sub"].fillna("")
    df["classe"] = df["clas_sub"].map(classe_consumo)  # aplica classe_consumo() em cada linha
    df = df.merge(municipios, on="cod_ibge", how="left")  # acrescenta município e UF
    df["capital"] = df["cod_ibge"].isin(list(CAPITAIS.keys()))  # True se o município é capital

    ordem = ["ano", "data_referencia", "cod_distribuidora", "distribuidora", "arquivo_bdgd",
             "cod_ibge", "municipio", "uf", "capital", "nivel_tensao", "classe", "clas_sub",
             "n_registros", "n_com_consumo", "kwh_ano"] + MESES
    df = df[ordem]
    df = df.sort_values(["ano", "uf", "municipio", "nivel_tensao", "clas_sub"])
    df = df.reset_index(drop=True)
    return df


def montar_comparativo(df, pop):
    """Monta as abas do Excel comparando as capitais. Devolve {nome da aba: tabela}."""
    capitais = df[df["capital"]].copy()
    if capitais.empty:
        return {}
    chave = ["ano", "municipio", "uf", "cod_ibge"]

    # Observação: agg(nova_coluna=("coluna", "sum")) cria 'nova_coluna' com a soma de 'coluna'.
    # GWh = kWh / 1 milhão (1e6)

    # ----- Consumo total de cada capital
    total = capitais.groupby(chave, as_index=False).agg(consumo_total_gwh=("kwh_ano", "sum"))
    total["consumo_total_gwh"] = total["consumo_total_gwh"] / 1e6

    # ----- Consumo por classe: uma coluna para cada classe
    por_classe = capitais.pivot_table(index=chave, columns="classe", values="kwh_ano",
                                      aggfunc="sum", fill_value=0)
    por_classe = por_classe / 1e6
    novos_nomes = []
    for nome_classe in por_classe.columns:
        novos_nomes.append(str(nome_classe) + " (GWh)")
    por_classe.columns = novos_nomes

    # ----- Número de unidades consumidoras (sem contar a iluminação pública)
    sem_iluminacao = capitais[capitais["nivel_tensao"] != "IP"]
    ucs = sem_iluminacao.groupby(chave, as_index=False).agg(unidades_consumidoras=("n_registros", "sum"))

    # ----- Consumo e número de residências que consumiram
    residenciais = capitais[capitais["classe"] == "Residencial"]
    res = residenciais.groupby(chave, as_index=False).agg(kwh_res=("kwh_ano", "sum"),
                                                          ucs_res=("n_com_consumo", "sum"))

    # ----- Junta tudo numa tabela de resumo
    resumo = total.merge(por_classe.reset_index(), on=chave, how="left")
    resumo = resumo.merge(ucs, on=chave, how="left")
    resumo = resumo.merge(res, on=chave, how="left")

    # ----- População de cada capital no ano
    lista_codigos = list(resumo["cod_ibge"])
    lista_anos = list(resumo["ano"])
    lista_populacao = []
    lista_fonte = []
    for posicao in range(len(lista_codigos)):
        chave_pop = (lista_codigos[posicao], lista_anos[posicao])
        if chave_pop in pop:
            dado = pop[chave_pop]
        else:
            dado = (None, "")
        lista_populacao.append(dado[0])
        lista_fonte.append(dado[1])
    resumo["populacao"] = lista_populacao
    resumo["fonte_populacao"] = lista_fonte

    # ----- Indicadores por habitante e por residência
    habitantes = pd.to_numeric(resumo["populacao"], errors="coerce")
    resumo["kwh_por_habitante"] = resumo["consumo_total_gwh"] * 1e6 / habitantes
    resumo["kwh_residencial_por_habitante"] = resumo["kwh_res"] / habitantes
    resumo["kwh_mes_medio_por_residencia"] = resumo["kwh_res"] / resumo["ucs_res"] / 12
    resumo = resumo.drop(columns=["kwh_res", "ucs_res"])

    # ----- Rankings dentro de cada ano (1 = maior consumo)
    ranking_total = resumo.groupby("ano")["consumo_total_gwh"].rank(ascending=False)
    resumo["ranking_consumo_total"] = ranking_total.astype(int)
    ranking_per_capita = resumo.groupby("ano")["kwh_por_habitante"].rank(ascending=False)
    resumo["ranking_per_capita"] = ranking_per_capita.astype("Int64")  # "Int64" aceita valor vazio
    resumo = resumo.sort_values(["ano", "consumo_total_gwh"], ascending=[True, False])

    # ----- Aba "Mensal": consumo de cada mês
    mensal = capitais.groupby(chave, as_index=False)[MESES].sum()
    mensal[MESES] = mensal[MESES] / 1e6
    nomes_meses = {}
    for nome_coluna in MESES:
        nomes_meses[nome_coluna] = nome_coluna.replace("kwh_", "") + " (GWh)"  # "kwh_01" -> "01 (GWh)"
    mensal = mensal.rename(columns=nomes_meses)

    # ----- Aba "Por classe": uma linha para cada capital e classe
    classe = capitais.groupby(chave + ["classe"], as_index=False).agg(consumo_gwh=("kwh_ano", "sum"),
                                                                      unidades=("n_registros", "sum"))
    classe["consumo_gwh"] = classe["consumo_gwh"] / 1e6
    # transform("sum") repete, em cada linha, o total da capital naquele ano
    total_da_capital = classe.groupby(["ano", "cod_ibge"])["consumo_gwh"].transform("sum")
    classe["participacao_%"] = 100 * classe["consumo_gwh"] / total_da_capital

    # ----- Aba "Por nivel de tensao": uma coluna para cada nível
    tensao = capitais.pivot_table(index=chave, columns="nivel_tensao", values="kwh_ano",
                                  aggfunc="sum", fill_value=0)
    tensao = tensao / 1e6
    novos_nomes = []
    for nivel in tensao.columns:
        if nivel in NOMES_NIVEIS_TENSAO:
            nome = NOMES_NIVEIS_TENSAO[nivel]
        else:
            nome = nivel
        novos_nomes.append(nome + " (GWh)")
    tensao.columns = novos_nomes

    abas = {}
    abas["Resumo capitais"] = resumo
    abas["Mensal"] = mensal
    abas["Por classe"] = classe
    abas["Por nivel de tensao"] = tensao.reset_index()
    return abas


LEIA_ME = [
    ("Fonte", "ANEEL - BDGD (Base de Dados Geográfica da Distribuidora), https://dadosabertos-aneel.opendata.arcgis.com"),
    ("O que é", "Soma do consumo (kWh) informado pelas distribuidoras para cada unidade consumidora, "
                "agrupado por município, classe de consumo e nível de tensão."),
    ("Tabelas usadas", "UCBT (baixa tensão), UCMT (média tensão), UCAT (alta tensão: ponta + fora de ponta) "
                       "e PIP (iluminação pública)."),
    ("Classe", "Derivada do campo CLAS_SUB: RE=Residencial, CO=Comercial, IN=Industrial, RU=Rural, "
               "PP=Poder Público, IP=Iluminação Pública, SP=Serviço Público, CPR=Consumo Próprio."),
    ("População", "IBGE: estimativa do mesmo ano (tabela 6579) ou o ano mais próximo; Censo 2022 se não houver."),
    ("Atenção", "É o consumo registrado na rede da distribuidora. Energia gerada e consumida no próprio local "
                "(ex.: painéis solares) não aparece. Valores negativos podem ocorrer por refaturamento."),
    ("Comparação", "Prefira kWh por habitante ou por residência: em valor absoluto, as cidades maiores sempre lideram."),
]


def salvar_excel(caminho, abas, arquivos_usados):
    """Grava o Excel com as abas do comparativo, a lista de arquivos usados e o Leia-me."""
    # copia as abas (para não alterar o dicionário recebido) e acrescenta mais duas
    todas_abas = {}
    for nome in abas:
        todas_abas[nome] = abas[nome]
    todas_abas["Arquivos BDGD usados"] = arquivos_usados
    todas_abas["Leia-me"] = pd.DataFrame(LEIA_ME, columns=["Item", "Descrição"])

    with pd.ExcelWriter(caminho, engine="openpyxl") as excel:
        for nome in todas_abas:
            tabela = todas_abas[nome]
            nome_aba = nome[0:31]  # o Excel aceita no máximo 31 caracteres no nome da aba
            tabela.to_excel(excel, sheet_name=nome_aba, index=False)
            planilha = excel.sheets[nome_aba]
            planilha.freeze_panes = "A2"  # congela a primeira linha (cabeçalho)

            numero_coluna = 0
            for coluna in tabela.columns:
                numero_coluna = numero_coluna + 1

                # largura da coluna = maior texto entre o cabeçalho e as 200 primeiras linhas
                largura = len(str(coluna))
                for valor in tabela[coluna].head(200):
                    if isinstance(valor, float):
                        texto = format(valor, ",.2f")  # número com 2 casas e separador de milhar
                    else:
                        texto = str(valor)
                    if len(texto) > largura:
                        largura = len(texto)
                largura = largura + 2
                if largura > 70:
                    largura = 70
                letra = planilha.cell(row=1, column=numero_coluna).column_letter
                planilha.column_dimensions[letra].width = largura

                # colunas com números decimais: formato 1.234,56 no Excel
                if pd.api.types.is_float_dtype(tabela[coluna]):
                    for celulas_da_coluna in planilha.iter_cols(min_col=numero_coluna, max_col=numero_coluna,
                                                                min_row=2):
                        for celula in celulas_da_coluna:
                            celula.number_format = "#,##0.00"


# =============================================================================
# PROGRAMA PRINCIPAL
# =============================================================================
def main():
    # Evita erro ao imprimir algum caractere que o terminal não consegue mostrar
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")

    # Opções aceitas no Prompt de Comando
    parser = argparse.ArgumentParser(description="PASSO 2: unifica os arquivos da BDGD baixados em um dataset.")
    parser.add_argument("--downloads", type=Path, default=PASTA_DOWNLOADS, help="pasta com os .zip do passo 1")
    parser.add_argument("--saida", type=Path, default=PASTA_RESULTADOS, help="pasta dos resultados")
    parser.add_argument("--apagar-zips", action="store_true", help="apaga cada .zip depois de processado")
    parser.add_argument("--apenas-capitais", action="store_true", help="dataset unificado só com as capitais")
    parser.add_argument("--reprocessar", action="store_true", help="lê de novo os zips, mesmo os já processados")
    args = parser.parse_args()

    saida = args.saida
    pasta_parciais = args.saida / "parciais"
    pasta_parciais.mkdir(parents=True, exist_ok=True)
    args.downloads.mkdir(parents=True, exist_ok=True)

    print(f"Procurando arquivos da BDGD em: {args.downloads}")
    arquivos = localizar_arquivos(args.downloads, pasta_parciais)
    if len(arquivos) == 0:
        sys.exit("Nenhum arquivo da BDGD encontrado. Rode antes:  python 1_baixar_bdgd.py")

    # ----- Processa cada arquivo (ou reaproveita o resultado de uma execução anterior)
    parciais = []
    erros = []
    numero = 0
    for info in arquivos:
        numero = numero + 1
        print(f"\n[{numero}/{len(arquivos)}] {info['titulo']}")
        parcial_anterior = info.get("parcial")  # None se o arquivo ainda não foi processado
        ja_feito = parcial_anterior is not None and not args.reprocessar
        try:
            if ja_feito:
                print("   já processado antes (use --reprocessar para refazer)")
                parciais.append(info["parcial"])
            elif info["zip"] is None:
                print("   aviso: o .zip não está mais na pasta; usando o resultado anterior")
                parciais.append(info["parcial"])
            else:
                print("   lendo as tabelas de consumo...")
                parciais.append(processar_arquivo(info, pasta_parciais))
        except Exception as erro:
            print(f"\n   ERRO: {erro}")
            erros.append(info["titulo"] + ": " + str(erro))
            if parcial_anterior is not None:
                parciais.append(parcial_anterior)
            continue  # vai para o próximo arquivo sem apagar o .zip

        if args.apagar_zips and info["zip"] is not None:
            info["zip"].unlink(missing_ok=True)
            print("   .zip apagado")

    if len(parciais) == 0:
        sys.exit("Nenhum arquivo foi processado.")

    # ----- Dataset unificado
    print("\nMontando o dataset unificado...")
    sessao = requests.Session()
    sessao.headers["User-Agent"] = "bdgd-capitais/1.0 (python-requests)"
    municipios = nomes_municipios(sessao)
    unificado = montar_unificado(parciais, municipios)
    if args.apenas_capitais:
        unificado = unificado[unificado["capital"]]
        unificado = unificado.reset_index(drop=True)
    unificado.to_csv(saida / "bdgd_consumo_unificado.csv", index=False,
                     sep=CSV_SEPARADOR, decimal=CSV_DECIMAL, encoding=CSV_CODIFICACAO)

    # ----- População das capitais que apareceram nos dados
    codigos_encontrados = set()
    for codigo in unificado.loc[unificado["capital"], "cod_ibge"]:
        codigos_encontrados.add(codigo)
    codigos_capitais = sorted(codigos_encontrados)
    if len(codigos_capitais) > 0:
        anos_unicos = unificado["ano"].unique().tolist()
        anos_ordenados = sorted(anos_unicos)
        pop = populacao(sessao, codigos_capitais, anos_ordenados)
    else:
        pop = {}

    # ----- Excel comparativo
    abas = montar_comparativo(unificado, pop)
    usados = unificado[["ano", "cod_distribuidora", "distribuidora", "arquivo_bdgd", "data_referencia"]]
    usados = usados.drop_duplicates()
    usados = usados.reset_index(drop=True)
    catalogo = args.downloads / "catalogo_bdgd_aneel.csv"
    if catalogo.exists():
        # acrescenta o link de cada arquivo, que está no catálogo salvo pelo passo 1
        links = pd.read_csv(catalogo, usecols=["titulo", "link"],
                            sep=CSV_SEPARADOR, decimal=CSV_DECIMAL, encoding=CSV_CODIFICACAO)
        usados = usados.merge(links, left_on="arquivo_bdgd", right_on="titulo", how="left")
        usados = usados.drop(columns="titulo")
    salvar_excel(saida / "comparativo_capitais.xlsx", abas, usados)

    # ----- Resumo na tela
    print(f"\nPronto! Arquivos em: {saida}")
    quantidade_linhas = br(len(unificado))
    quantidade_municipios = br(unificado["cod_ibge"].nunique())
    print(f"   bdgd_consumo_unificado.csv  ({quantidade_linhas} linhas, {quantidade_municipios} municípios)")
    print("   comparativo_capitais.xlsx")

    if len(abas) > 0:
        resumo = abas["Resumo capitais"]
        ano_mais_recente = resumo["ano"].max()
        resumo = resumo[resumo["ano"] == ano_mais_recente]
        print(f"\nResumo {resumo['ano'].iloc[0]}:")
        # ljust/rjust completam com espaços à direita/esquerda (para alinhar as colunas)
        print("   " + "Capital".ljust(16) + "GWh".rjust(12) + "kWh/hab".rjust(11)
              + "kWh/mês por residência".rjust(25))
        for posicao in range(len(resumo)):
            linha = resumo.iloc[posicao]
            municipio = str(linha["municipio"]).ljust(16)
            gwh = br(linha["consumo_total_gwh"], 1).rjust(12)
            por_habitante = br(linha["kwh_por_habitante"]).rjust(11)
            por_residencia = br(linha["kwh_mes_medio_por_residencia"]).rjust(25)
            print("   " + municipio + gwh + por_habitante + por_residencia)

    if len(erros) > 0:
        print("\nArquivos com erro:")
        for erro in erros:
            print("   " + erro)


# Só roda o main() quando o arquivo é executado diretamente (python 2_unificar_bdgd.py)
if __name__ == "__main__":
    main()
