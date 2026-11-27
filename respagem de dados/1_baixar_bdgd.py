#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# =============================================================================
# PASSO 1 de 2 - Baixar a BDGD da ANEEL
# =============================================================================
#
# Baixa do portal https://dadosabertos-aneel.opendata.arcgis.com os arquivos da BDGD
# (Base de Dados Geográfica da Distribuidora) das distribuidoras que atendem as capitais.
# Depois rode o PASSO 2 (2_unificar_bdgd.py) para juntar tudo em um dataset.
#
# INSTALAÇÃO (uma vez só, no Prompt de Comando, dentro da pasta deste arquivo):
#     python -m venv .venv
#     .venv\Scripts\activate
#     pip install -r requirements.txt
#
# COMO USAR (no Prompt de Comando, dentro da pasta deste arquivo, com a venv ativada:
# rode antes  .venv\Scripts\activate  ou troque "python" por ".venv\Scripts\python"):
#     python 1_baixar_bdgd.py --listar            só mostra o que vai baixar e o tamanho (não baixa nada)
#     python 1_baixar_bdgd.py                     12 maiores capitais, ano mais recente disponível
#     python 1_baixar_bdgd.py --ano 2024          escolhe o ano
#     python 1_baixar_bdgd.py --ano 2022-2025     vários anos (para ver a evolução)
#     python 1_baixar_bdgd.py --cidades "Curitiba, Recife"
#     python 1_baixar_bdgd.py --todas-capitais    as 27 capitais (cerca de 25 GB por ano)
#
# Os arquivos (0,1 a 4 GB cada) vão para PASTA_DOWNLOADS, fora do OneDrive, para ele
# não tentar sincronizar gigabytes. Se a internet cair, rode de novo: o download continua
# de onde parou e o que já foi baixado é pulado.
# =============================================================================

import argparse           # lê as opções digitadas no Prompt de Comando (--ano, --cidades...)
import re                 # expressões regulares (usadas para "ler" o nome dos arquivos)
import shutil             # consulta o espaço livre em disco
import sys                # encerra o programa com uma mensagem
import time               # pausas e medição de tempo
import unicodedata        # usado para remover acentos
from pathlib import Path  # caminhos de pastas e arquivos (o operador / junta pasta + nome)

try:
    import pandas as pd
    import requests
except ImportError as erro:
    mensagem = "Falta instalar a biblioteca '" + str(erro.name) + "'. Rode no Prompt de Comando:\n"
    mensagem = mensagem + "    pip install -r requirements.txt"
    sys.exit(mensagem)

# =============================================================================
# CONFIGURAÇÃO (as mesmas pastas são usadas no 2_unificar_bdgd.py)
# =============================================================================
PASTA_DOWNLOADS = Path.home() / "bdgd_aneel_downloads"          # C:\Users\yagog\bdgd_aneel_downloads
# O r antes das aspas faz o Python tratar as barras \ como texto normal
PASTA_RESULTADOS = Path(r"C:\Users\yagog\OneDrive\Desktop\respagem de dados")

ANEEL_ORG_ID = "J5unWNi0P2dwjI3y"  # organização da ANEEL no ArcGIS (portal de dados abertos)
PORTAL_HOST = "dadosabertos-aneel.opendata.arcgis.com"
ARCGIS = "https://www.arcgis.com/sharing/rest"

# Cada linha tem 6 informações, nesta ordem (o número é a posição usada no código, ex.: capital[3]):
#   [0] nome da capital   [1] UF   [2] código IBGE   [3] código da distribuidora na ANEEL
#   [4] nome da distribuidora   [5] True = entra no padrão (12 maiores); False = só com --todas-capitais
# O código da distribuidora é o número no nome do arquivo da BDGD (ex.: Enel_SP_390_2025-12-31_...).
CAPITAIS = [
    ("São Paulo",      "SP", "3550308",  390, "Enel Distribuição São Paulo", True),
    ("Rio de Janeiro", "RJ", "3304557",  382, "Light",                       True),
    ("Brasília",       "DF", "5300108", 5160, "Neoenergia Brasília",         True),
    ("Fortaleza",      "CE", "2304400",   39, "Enel Distribuição Ceará",     True),
    ("Salvador",       "BA", "2927408",   47, "Neoenergia Coelba",           True),
    ("Belo Horizonte", "MG", "3106200", 4950, "Cemig Distribuição",          True),
    ("Manaus",         "AM", "1302603", 7019, "Amazonas Energia",            True),
    ("Curitiba",       "PR", "4106902", 2866, "Copel Distribuição",          True),
    ("Recife",         "PE", "2611606",   43, "Neoenergia Pernambuco",       True),
    ("Goiânia",        "GO", "5208707", 6072, "Equatorial Goiás",            True),
    ("Belém",          "PA", "1501402",  371, "Equatorial Pará",             True),
    ("Porto Alegre",   "RS", "4314902", 5707, "CEEE Equatorial",             True),
    ("São Luís",       "MA", "2111300",   37, "Equatorial Maranhão",         False),
    ("Maceió",         "AL", "2704302",   44, "Equatorial Alagoas",          False),
    ("Campo Grande",   "MS", "5002704",  404, "Energisa MS",                 False),
    ("Teresina",       "PI", "2211001",   38, "Equatorial Piauí",            False),
    ("João Pessoa",    "PB", "2507507", 6600, "Energisa Paraíba",            False),
    ("Natal",          "RN", "2408102",   40, "Neoenergia Cosern",           False),
    ("Cuiabá",         "MT", "5103403",  405, "Energisa MT",                 False),
    ("Aracaju",        "SE", "2800308", 6587, "Energisa Sergipe",            False),
    ("Florianópolis",  "SC", "4205407", 5697, "Celesc Distribuição",         False),
    ("Porto Velho",    "RO", "1100205",  369, "Energisa Rondônia",           False),
    ("Macapá",         "AP", "1600303",   31, "CEA Equatorial",              False),
    ("Rio Branco",     "AC", "1200401",   26, "Energisa Acre",               False),
    ("Vitória",        "ES", "3205309",  380, "EDP Espírito Santo",          False),
    ("Boa Vista",      "RR", "1400100",  370, "Roraima Energia",             False),
    ("Palmas",         "TO", "1721000",   32, "Energisa Tocantins",          False),
]

# Padrão do nome dos arquivos da BDGD. Exemplo: Enel_SP_390_2025-12-31_V10_20260130-1530
#   sigla = Enel_SP   cod = 390   data = 2025-12-31   versao = V10   envio = 20260130-1530
RX_TITULO = re.compile(
    r"^(?P<sigla>.+?)_(?P<cod>\d+)_(?P<data>\d{4}-\d{2}-\d{2})_(?P<versao>[A-Za-z]+\d+)_(?P<envio>\d{8}-\d{4})$"
)

# Formato dos CSV: separador ";" e vírgula decimal, para abrir direto no Excel em português
CSV_SEPARADOR = ";"
CSV_DECIMAL = ","
CSV_CODIFICACAO = "utf-8-sig"


# =============================================================================
# UTILIDADES
# =============================================================================
def sem_acento(texto):
    """Tira os acentos, deixa em minúsculas e remove os espaços das pontas.
    Exemplo: ' São Paulo' -> 'sao paulo'"""
    # O "NFD" separa cada letra do seu acento: "ã" vira "a" + "~"
    texto_separado = unicodedata.normalize("NFD", texto)
    resultado = ""
    for caractere in texto_separado:
        # "Mn" é a categoria dos acentos soltos: copia só o que não é acento
        if unicodedata.category(caractere) != "Mn":
            resultado = resultado + caractere
    resultado = resultado.lower()
    resultado = resultado.strip()
    return resultado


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


def formatar_bytes(n):
    """Mostra um tamanho em bytes de forma legível. Exemplo: 1536 -> '1,5 KB'"""
    unidades = ["B", "KB", "MB", "GB"]
    for unidade in unidades:
        if n < 1024 or unidade == "GB":
            return br(n, 1) + " " + unidade
        n = n / 1024
    return str(n)


def nomes_das_capitais(lista_capitais):
    """Junta os nomes das capitais em um texto só. Exemplo: 'São Paulo, Curitiba'"""
    nomes = []
    for capital in lista_capitais:
        nomes.append(capital[0])
    return ", ".join(nomes)


def nova_sessao():
    """Cria uma sessão do requests (reaproveita a conexão entre várias consultas)."""
    sessao = requests.Session()
    sessao.headers["User-Agent"] = "bdgd-capitais/1.0 (python-requests)"
    return sessao


def get_json(sessao, url, params=None, tentativas=4):
    """Consulta uma URL e devolve a resposta (JSON) já convertida em dicionário/lista.
    Se der erro, espera um pouco e tenta de novo, até 'tentativas' vezes."""
    for tentativa in range(1, tentativas + 1):
        try:
            resposta = sessao.get(url, params=params, timeout=60)
            resposta.raise_for_status()  # dá erro se o servidor respondeu com falha (404, 500...)
            dados = resposta.json()
            # o ArcGIS às vezes responde "com sucesso", mas com um campo "error" dentro
            if isinstance(dados, dict) and "error" in dados:
                raise RuntimeError(dados["error"])
            return dados
        except Exception as erro:
            if tentativa == tentativas:
                raise  # era a última tentativa: deixa o erro seguir adiante
            endereco = url.split("?")[0]
            print(f"   (falha ao consultar {endereco}: {erro}; tentando de novo)")
            time.sleep(5 * tentativa)


# =============================================================================
# CATÁLOGO DO PORTAL DA ANEEL
# =============================================================================
def descobrir_org_id(sessao):
    """Pergunta ao portal qual é o código da organização da ANEEL.
    Se não conseguir, usa o código fixo ANEEL_ORG_ID."""
    try:
        dados = get_json(sessao, "https://hub.arcgis.com/api/v3/domains/" + PORTAL_HOST)
        return dados["orgId"]
    except Exception:
        return ANEEL_ORG_ID


def baixar_catalogo(sessao):
    """Lista todos os arquivos da BDGD publicados no portal e devolve uma tabela (DataFrame)."""
    print("Consultando o catálogo da BDGD no portal da ANEEL...")

    # Organizações a consultar: a fixa e a descoberta no portal (sem repetir)
    organizacoes = [ANEEL_ORG_ID]
    org_descoberta = descobrir_org_id(sessao)
    if org_descoberta not in organizacoes:
        organizacoes.append(org_descoberta)

    itens = []
    for org in organizacoes:
        # A busca vem em páginas de 100 itens. "nextStart" diz onde começa a próxima página
        # (-1 quando acabou), então repete enquanto houver próxima página.
        inicio = 1
        while inicio and inicio != -1:
            parametros = {
                "q": f'orgid:{org} AND type:"File Geodatabase"',
                "f": "json",
                "num": 100,
                "start": inicio,
            }
            resposta = get_json(sessao, ARCGIS + "/search", params=parametros)
            resultados = resposta.get("results", [])
            for resultado in resultados:
                itens.append(resultado)
            inicio = resposta.get("nextStart", -1)
        if len(itens) > 0:
            break  # já encontrou arquivos: não precisa consultar a outra organização

    # Monta uma linha da tabela para cada arquivo cujo nome segue o padrão da BDGD
    linhas = []
    for item in itens:
        titulo = item.get("title", "")
        partes = RX_TITULO.match(titulo)
        if partes is None:
            continue  # não é um arquivo da BDGD: pula

        nome_arquivo = item.get("name")
        if not nome_arquivo:
            nome_arquivo = titulo + ".gdb.zip"

        data = partes.group("data")
        linha = {}
        linha["item_id"] = item["id"]
        linha["titulo"] = titulo
        linha["arquivo"] = nome_arquivo
        linha["sigla"] = partes.group("sigla")
        linha["cod_distribuidora"] = int(partes.group("cod"))
        linha["data_referencia"] = data
        linha["ano"] = int(data[0:4])             # os 4 primeiros caracteres da data
        linha["anual"] = data.endswith("-12-31")  # arquivo anual = data de referência 31/12
        linha["versao"] = partes.group("versao")
        linha["envio"] = partes.group("envio")
        linha["link"] = "https://" + PORTAL_HOST + "/datasets/" + str(item["id"])
        linhas.append(linha)

    if len(linhas) == 0:
        mensagem = "Não encontrei arquivos da BDGD no portal. Verifique a internet ou se o portal mudou:\n"
        mensagem = mensagem + "    https://" + PORTAL_HOST
        sys.exit(mensagem)

    catalogo = pd.DataFrame(linhas)
    catalogo = catalogo.sort_values(["sigla", "data_referencia", "envio"])
    catalogo = catalogo.reset_index(drop=True)
    quantidade_distribuidoras = catalogo["cod_distribuidora"].nunique()
    print(f"   {len(catalogo)} arquivos BDGD encontrados ({quantidade_distribuidoras} distribuidoras).")
    return catalogo


def escolher_arquivo(catalogo, codigo, ano):
    """Arquivo anual (data de referência 31/12) mais recente enviado para a distribuidora e ano.
    Devolve None se não houver nenhum."""
    mesma_distribuidora = catalogo["cod_distribuidora"] == codigo
    mesmo_ano = catalogo["ano"] == ano
    eh_anual = catalogo["anual"]
    selecionados = catalogo[mesma_distribuidora & mesmo_ano & eh_anual]
    if selecionados.empty:
        return None
    selecionados = selecionados.sort_values("envio")
    return selecionados.iloc[-1]  # a última linha = o envio mais recente


def anos_disponiveis(catalogo, codigo):
    """Conjunto (set) com os anos que têm arquivo anual para a distribuidora."""
    mesma_distribuidora = catalogo["cod_distribuidora"] == codigo
    eh_anual = catalogo["anual"]
    selecionados = catalogo[mesma_distribuidora & eh_anual]
    anos = set()
    for ano in selecionados["ano"]:
        anos.add(ano)
    return anos


def tamanho_item(sessao, item_id):
    """Tamanho do arquivo em bytes, ou None se o portal não informar."""
    try:
        dados = get_json(sessao, ARCGIS + "/content/items/" + item_id, params={"f": "json"})
        tamanho = dados.get("size")
        if tamanho and tamanho > 0:
            return int(tamanho)
        return None
    except Exception:
        return None


# =============================================================================
# DOWNLOAD (com retomada se a conexão cair)
# =============================================================================
def baixar_arquivo(sessao, item_id, destino, tamanho):
    """Baixa um arquivo do portal para 'destino'.
    Durante o download o arquivo se chama '<nome>.part'; se a conexão cair, continua de onde parou.
    'tamanho' é o tamanho esperado em bytes (ou None se for desconhecido)."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_name(destino.name + ".part")
    url = ARCGIS + "/content/items/" + item_id + "/data"

    # Confere se há espaço em disco para o que falta baixar (com 2% de folga)
    tamanho_esperado = 0
    if tamanho:
        tamanho_esperado = tamanho
    ja_no_disco = 0
    if parcial.exists():
        ja_no_disco = parcial.stat().st_size
    falta = tamanho_esperado - ja_no_disco
    livre = shutil.disk_usage(destino.parent).free
    if tamanho and livre < falta * 1.02:
        raise RuntimeError(f"espaço insuficiente em {destino.parent} (precisa de {formatar_bytes(falta)}, "
                           f"livre {formatar_bytes(livre)})")

    for tentativa in range(1, 7):  # até 6 tentativas
        # quantos bytes já foram baixados em tentativas anteriores
        ja = 0
        if parcial.exists():
            ja = parcial.stat().st_size

        try:
            download_completo = False
            if tamanho and ja >= tamanho:
                download_completo = True

            if not download_completo:
                cabecalho = {}
                if ja > 0:
                    # pede ao servidor só o que falta (do byte 'ja' em diante)
                    cabecalho["Range"] = "bytes=" + str(ja) + "-"

                # o "with" garante que a conexão é fechada no final, mesmo se der erro
                with sessao.get(url, headers=cabecalho, stream=True, timeout=(30, 300)) as resposta:
                    resposta.raise_for_status()
                    # 206 = o servidor aceitou continuar; outro código = mandou o arquivo inteiro de novo
                    if ja > 0 and resposta.status_code != 206:
                        ja = 0  # recomeça do zero

                    if tamanho:
                        total = tamanho
                    else:
                        tamanho_informado = resposta.headers.get("Content-Length", 0)
                        if not tamanho_informado:
                            tamanho_informado = 0
                        total = ja + int(tamanho_informado)

                    baixado = ja
                    inicio = time.time()
                    ultimo_aviso = 0.0

                    if ja > 0:
                        modo = "ab"  # acrescenta no fim do arquivo .part
                    else:
                        modo = "wb"  # cria o arquivo .part do zero

                    with open(parcial, modo) as arquivo:
                        for bloco in resposta.iter_content(chunk_size=1024 * 1024):  # blocos de 1 MB
                            arquivo.write(bloco)
                            baixado = baixado + len(bloco)
                            agora = time.time()

                            # mostra o progresso a cada 2 segundos
                            if agora - ultimo_aviso > 2:
                                tempo_passado = agora - inicio
                                if tempo_passado < 1e-6:
                                    tempo_passado = 1e-6  # evita divisão por zero
                                velocidade = (baixado - ja) / tempo_passado

                                if total:
                                    porcentagem = 100 * baixado / total
                                    texto_porcentagem = f"{porcentagem:5.1f}%"  # 5 caracteres, 1 casa decimal
                                else:
                                    texto_porcentagem = ""

                                # o \r volta ao começo da linha, para reescrever o progresso no mesmo lugar
                                print(f"\r   baixando {texto_porcentagem}  {formatar_bytes(baixado)}"
                                      f" de {formatar_bytes(total)}  ({formatar_bytes(velocidade)}/s)   ",
                                      end="", flush=True)
                                ultimo_aviso = agora
                    print()

            if tamanho and parcial.stat().st_size != tamanho:
                raise IOError(f"download incompleto ({parcial.stat().st_size} de {tamanho} bytes)")

            # deu tudo certo: renomeia "arquivo.part" para o nome final
            parcial.replace(destino)
            return

        except (requests.RequestException, IOError) as erro:
            espera = 15 * tentativa
            print(f"\n   conexão falhou ({erro}). Tentando continuar em {espera}s...")
            time.sleep(espera)

    raise RuntimeError("não foi possível baixar o arquivo depois de várias tentativas")


# =============================================================================
# PROGRAMA PRINCIPAL
# =============================================================================
def interpretar_anos(texto):
    """Transforma o texto do --ano em uma lista de anos em ordem.
    Exemplos: '2024' -> [2024]   '2023,2024' -> [2023, 2024]   '2022-2024' -> [2022, 2023, 2024]
    Devolve None se nenhum ano foi informado."""
    if not texto:
        return None

    anos = set()  # set = conjunto: não guarda anos repetidos
    texto_sem_espacos = texto.replace(" ", "")
    for parte in texto_sem_espacos.split(","):
        if "-" in parte:
            # intervalo, ex.: "2022-2025"
            pedacos = parte.split("-")
            if len(pedacos) != 2:
                raise ValueError("intervalo de anos inválido: " + parte)
            ano_a = int(pedacos[0])
            ano_b = int(pedacos[1])
            menor = min(ano_a, ano_b)
            maior = max(ano_a, ano_b)
            for ano in range(menor, maior + 1):
                anos.add(ano)
        elif parte != "":
            anos.add(int(parte))

    return sorted(anos)


def selecionar_capitais(args):
    """Escolhe as capitais conforme as opções --cidades / --todas-capitais."""
    if args.cidades:
        # nomes pedidos, sem acento e em minúsculas (para comparar "Sao Paulo" com "São Paulo")
        pedidas = []
        for pedaco in args.cidades.split(","):
            if pedaco.strip() != "":
                pedidas.append(sem_acento(pedaco))

        selecionadas = []
        for capital in CAPITAIS:
            if sem_acento(capital[0]) in pedidas:
                selecionadas.append(capital)

        encontradas = []
        for capital in selecionadas:
            encontradas.append(sem_acento(capital[0]))

        faltando = []
        for nome in pedidas:
            if nome not in encontradas and nome not in faltando:
                faltando.append(nome)
        faltando.sort()

        if len(faltando) > 0:
            mensagem = "Cidade(s) não reconhecida(s): " + ", ".join(faltando) + ".\n"
            mensagem = mensagem + "Opções: " + nomes_das_capitais(CAPITAIS)
            sys.exit(mensagem)
        return selecionadas

    if args.todas_capitais:
        return list(CAPITAIS)

    # padrão: só as capitais marcadas com True (as 12 maiores)
    padrao = []
    for capital in CAPITAIS:
        if capital[5]:
            padrao.append(capital)
    return padrao


def situacao_local(item, pasta, pasta_parciais, tamanho):
    """Diz se o arquivo já está no computador:
    'baixado'    = o .zip já está completo na pasta de downloads
    'processado' = o passo 2 já processou este arquivo (e o .zip pode ter sido apagado)
    None         = ainda precisa baixar"""
    zip_local = pasta / item["arquivo"]
    if zip_local.exists() and (tamanho is None or zip_local.stat().st_size == tamanho):
        return "baixado"
    csv_parcial = pasta_parciais / (item["titulo"] + ".csv")
    if csv_parcial.exists():
        return "processado"
    return None


def main():
    # Evita erro ao imprimir algum caractere que o terminal não consegue mostrar
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")

    # Opções aceitas no Prompt de Comando
    parser = argparse.ArgumentParser(description="PASSO 1: baixa a BDGD da ANEEL das distribuidoras das capitais.")
    parser.add_argument("--listar", action="store_true", help="só mostra o que seria baixado")
    parser.add_argument("--ano", help="ano(s) de referência: 2024 | 2023,2024 | 2022-2025 (padrão: o mais recente)")
    parser.add_argument("--cidades", help='lista de capitais, ex.: "São Paulo, Curitiba"')
    parser.add_argument("--todas-capitais", action="store_true", help="as 27 capitais (padrão: as 12 maiores)")
    parser.add_argument("--downloads", type=Path, default=PASTA_DOWNLOADS, help="pasta onde salvar os .zip")
    parser.add_argument("--saida", type=Path, default=PASTA_RESULTADOS,
                        help="pasta de resultados do passo 2 (só para saber o que já foi processado)")
    args = parser.parse_args()

    capitais = selecionar_capitais(args)
    pasta = args.downloads
    pasta.mkdir(parents=True, exist_ok=True)
    pasta_parciais = args.saida / "parciais"

    sessao = nova_sessao()
    catalogo = baixar_catalogo(sessao)
    catalogo.to_csv(pasta / "catalogo_bdgd_aneel.csv", index=False,
                    sep=CSV_SEPARADOR, decimal=CSV_DECIMAL, encoding=CSV_CODIFICACAO)

    # Agrupa as capitais por distribuidora (uma distribuidora pode atender mais de uma capital)
    # distribuidoras[codigo_da_distribuidora] = [capital, capital, ...]
    distribuidoras = {}
    for capital in capitais:
        codigo = capital[3]
        if codigo not in distribuidoras:
            distribuidoras[codigo] = []
        distribuidoras[codigo].append(capital)

    # ----- Quais anos baixar
    anos = interpretar_anos(args.ano)
    if anos is None:
        # Nenhum ano pedido: usa o ano mais recente que TODAS as distribuidoras têm
        anos_de_cada_distribuidora = []
        for codigo in distribuidoras:
            anos_de_cada_distribuidora.append(anos_disponiveis(catalogo, codigo))

        # anos em comum = interseção dos conjuntos de anos de todas as distribuidoras
        anos_em_comum = None
        for anos_da_distribuidora in anos_de_cada_distribuidora:
            if anos_em_comum is None:
                anos_em_comum = set(anos_da_distribuidora)
            else:
                anos_em_comum = anos_em_comum.intersection(anos_da_distribuidora)

        if len(anos_em_comum) > 0:
            anos = [max(anos_em_comum)]
        else:
            # não há ano em comum: usa o ano mais recente entre todas elas
            maior_ano = None
            for anos_da_distribuidora in anos_de_cada_distribuidora:
                if len(anos_da_distribuidora) > 0:
                    mais_recente = max(anos_da_distribuidora)
                else:
                    mais_recente = 0
                if maior_ano is None or mais_recente > maior_ano:
                    maior_ano = mais_recente
            anos = [maior_ano]
            print("   aviso: não há um ano disponível para todas as distribuidoras ao mesmo tempo")

    textos_anos = []
    for ano in anos:
        textos_anos.append(str(ano))
    print("Ano(s) de referência: " + ", ".join(textos_anos))

    # ----- Plano: qual arquivo baixar para cada distribuidora e ano
    plano = []
    for codigo in distribuidoras:
        capitais_da_distribuidora = distribuidoras[codigo]
        for ano in anos:
            item = escolher_arquivo(catalogo, codigo, ano)
            if item is None:
                nome_distribuidora = capitais_da_distribuidora[0][4]
                nomes = nomes_das_capitais(capitais_da_distribuidora)
                anos_existentes = sorted(anos_disponiveis(catalogo, codigo))
                print(f"   aviso: {nome_distribuidora} ({nomes}) não tem BDGD de {ano}. "
                      f"Anos disponíveis: {anos_existentes}")
                continue
            tamanho = tamanho_item(sessao, item["item_id"])
            situacao = situacao_local(item, pasta, pasta_parciais, tamanho)
            tarefa = {
                "item": item,
                "capitais": capitais_da_distribuidora,
                "tamanho": tamanho,
                "situacao": situacao,
            }
            plano.append(tarefa)

    # ----- Mostra o plano na tela
    print(f"\nArquivos ({pasta}):")
    a_baixar = 0
    for tarefa in plano:
        item = tarefa["item"]
        tamanho = tarefa["tamanho"]
        situacao = tarefa["situacao"]

        if situacao == "baixado":
            texto = "já baixado"
        elif situacao == "processado":
            texto = "já processado no passo 2"
        elif tamanho:
            texto = formatar_bytes(tamanho)
        else:
            texto = "tamanho desconhecido"

        if situacao is None and tamanho:
            a_baixar = a_baixar + tamanho

        # ljust(16) completa o texto com espaços até 16 caracteres (para alinhar as colunas)
        nomes = nomes_das_capitais(tarefa["capitais"]).ljust(16)
        titulo = item["titulo"].ljust(58)
        print(f"   {item['ano']}  {nomes} {titulo} {texto}")

    livre = shutil.disk_usage(pasta).free
    print(f"   A baixar: {formatar_bytes(a_baixar)}   |   livre no disco: {formatar_bytes(livre)}")
    if a_baixar > livre:
        print("   ATENÇÃO: não há espaço para tudo. Baixe em partes (--cidades) e rode o passo 2 com "
              "--apagar-zips entre uma parte e outra.")
    if args.listar:
        print("\n(--listar: nada foi baixado)")
        return

    # ----- Baixa o que ainda não está no computador
    pendentes = []
    for tarefa in plano:
        if tarefa["situacao"] is None:
            pendentes.append(tarefa)

    erros = []
    numero = 0
    for tarefa in pendentes:
        numero = numero + 1
        item = tarefa["item"]
        nomes = nomes_das_capitais(tarefa["capitais"])
        print(f"\n[{numero}/{len(pendentes)}] {item['titulo']}  ->  {nomes}")
        try:
            baixar_arquivo(sessao, item["item_id"], pasta / item["arquivo"], tarefa["tamanho"])
            print("   OK")
        except Exception as erro:
            print(f"\n   ERRO: {erro}")
            erros.append(item["titulo"] + ": " + str(erro))

    print(f"\nDownloads concluídos em: {pasta}")
    if len(erros) > 0:
        print("Arquivos com erro (rode de novo para tentar só estes):")
        for erro in erros:
            print("   " + erro)
    print("\nPróximo passo:  python 2_unificar_bdgd.py")


# Só roda o main() quando o arquivo é executado diretamente (python 1_baixar_bdgd.py)
if __name__ == "__main__":
    main()
