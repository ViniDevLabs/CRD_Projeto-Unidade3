"""Configurações e utilitários compartilhados pelos scripts do pipeline.

Todos os caminhos são relativos à raiz do repositório, para que o pipeline rode igual em
qualquer computador (Linux, Windows ou Colab).
"""

import io
import sys
import time
import unicodedata
from pathlib import Path
from typing import NamedTuple

import pandas as pd
import requests

# =============================================================================
# Pastas e arquivos
# =============================================================================
RAIZ = Path(__file__).resolve().parent.parent
PASTA_DADOS = RAIZ / "data"
PASTA_BDGD_RAW = (
    PASTA_DADOS / "raw" / "bdgd"
)  # zips temporários e catálogo (fora do git)
PASTA_CLIMA_RAW = PASTA_DADOS / "raw" / "clima"  # clima diário por UF (Open-Meteo)
PASTA_INTERIM = PASTA_DADOS / "interim"
PASTA_BDGD_PARCIAIS = (
    PASTA_INTERIM / "bdgd_parciais"
)  # cache: um CSV por arquivo da BDGD (fora do git)
PASTA_PROCESSED = PASTA_DADOS / "processed"
PASTA_REPORTS = RAIZ / "reports"

ARQ_CATALOGO_BDGD = PASTA_BDGD_RAW / "catalogo_bdgd_aneel.csv"
ARQ_CONSUMO_BDGD = PASTA_INTERIM / "consumo_bdgd_cidades.csv"
ARQ_MANIFESTO_BDGD = PASTA_INTERIM / "bdgd_arquivos_usados.csv"
ARQ_CLIMA_MENSAL = PASTA_INTERIM / "clima_mensal.csv"
ARQ_ENERGIA_TRATADA = PASTA_INTERIM / "energia_mensal_tratada.csv"
ARQ_CLIMA_TRATADO = PASTA_INTERIM / "clima_mensal_tratado.csv"
ARQ_DATASET_FINAL = PASTA_PROCESSED / "energia_clima_cidade_mensal.csv"
ARQ_QUALIDADE = PASTA_REPORTS / "qualidade_dados.csv"

# =============================================================================
# Parâmetros da coleta e da análise
# =============================================================================
# Anos de referência da BDGD. Fixo (e não "o mais recente") para o resultado não mudar conforme
# novos anos são publicados. Começa em 2017: os arquivos de 2016 usam o modelo antigo da BDGD
# (versão "M6"), em que as tabelas de unidades consumidoras não informam o município.
ANOS_BDGD = list(range(2017, 2026))
# Período do clima diário coletado do Open-Meteo (fixo para a coleta ser reprodutível)
PERIODO_CLIMA = ("2016-01-01", "2026-11-23")
# Período do dataset integrado: meses em que há clima e energia (BDGD) ao mesmo tempo
PERIODO_ANALISE = ("2017-01", "2025-12")

FOLGA_DISCO_GB = 2  # espaço livre mínimo preservado além do arquivo a baixar/extrair
PAUSA_ENTRE_CONSULTAS = 0.5  # segundos entre consultas seguidas à API da ANEEL
PAUSA_OPEN_METEO = 1.5  # segundos entre consultas à API do Open-Meteo
USER_AGENT = "crd-projeto-unidade3/1.0 (python-requests)"
# Falhas esperadas ao consultar uma API: rede/HTTP (OSError, inclui requests), erro informado pela API
# (RuntimeError), JSON inválido (ValueError) ou campo ausente na resposta (KeyError)
ERROS_DE_API = (OSError, RuntimeError, ValueError, KeyError)

# Formato de todos os CSV do projeto
CSV_SEPARADOR = ","
CSV_DECIMAL = "."
CSV_CODIFICACAO = "utf-8-sig"


# =============================================================================
# Cidades (as mesmas da coleta de clima: capital + uma cidade do interior por UF)
# =============================================================================
class Cidade(NamedTuple):
    nome: str
    uf: str
    cod_ibge: str | None  # None = não é município (sem consumo próprio na BDGD)
    latitude: float
    longitude: float
    capital: bool
    regiao: str
    distribuidoras: (
        tuple  # códigos ANEEL das distribuidoras que atendem o município na BDGD
    )


DISTRIBUIDORAS = {
    26: "Energisa Acre",
    31: "CEA Equatorial",
    32: "Energisa Tocantins",
    37: "Equatorial Maranhão",
    38: "Equatorial Piauí",
    39: "Enel Distribuição Ceará",
    40: "Neoenergia Cosern",
    43: "Neoenergia Pernambuco",
    44: "Equatorial Alagoas",
    47: "Neoenergia Coelba",
    63: "CPFL Paulista",
    369: "Energisa Rondônia",
    370: "Roraima Energia",
    371: "Equatorial Pará",
    380: "EDP Espírito Santo",
    382: "Light",
    383: "Enel RJ",
    390: "Enel Distribuição São Paulo",
    396: "RGE (até 2018: RGE Sul)",
    397: "RGE (até 2018)",
    404: "Energisa MS",
    405: "Energisa MT",
    2866: "Copel Distribuição",
    4950: "Cemig Distribuição",
    5160: "Neoenergia Brasília",
    5697: "Celesc Distribuição",
    5707: "CEEE Equatorial",
    6072: "Equatorial Goiás",
    6587: "Energisa Sergipe",
    6600: "Energisa Paraíba",
    6611: "Energisa Borborema",
    7019: "Amazonas Energia",
}

# fmt: off
CIDADES = [
    Cidade("Rio Branco",              "AC", "1200401",  -9.9754, -67.8249, True,  "Norte",        (26,)),
    Cidade("Cruzeiro do Sul",         "AC", "1200203",  -7.6276, -72.6776, False, "Norte",        (26,)),
    Cidade("Maceió",                  "AL", "2704302",  -9.6658, -35.7353, True,  "Nordeste",     (44,)),
    Cidade("Arapiraca",               "AL", "2700300",  -9.7525, -36.6611, False, "Nordeste",     (44,)),
    Cidade("Macapá",                  "AP", "1600303",   0.0349, -51.0694, True,  "Norte",        (31,)),
    Cidade("Santana",                 "AP", "1600600",  -0.0454, -51.1729, False, "Norte",        (31,)),
    Cidade("Manaus",                  "AM", "1302603",  -3.1190, -60.0217, True,  "Norte",        (7019,)),
    Cidade("Parintins",               "AM", "1303403",  -2.6283, -56.7358, False, "Norte",        (7019,)),
    Cidade("Salvador",                "BA", "2927408", -12.9714, -38.5014, True,  "Nordeste",     (47,)),
    Cidade("Feira de Santana",        "BA", "2910800", -12.2664, -38.9663, False, "Nordeste",     (47,)),
    Cidade("Fortaleza",               "CE", "2304400",  -3.7172, -38.5433, True,  "Nordeste",     (39,)),
    Cidade("Juazeiro do Norte",       "CE", "2307304",  -7.2131, -39.3153, False, "Nordeste",     (39,)),
    Cidade("Brasília",                "DF", "5300108", -15.7939, -47.8828, True,  "Centro-Oeste", (5160,)),
    # Planaltina é uma região administrativa do DF, não um município: o DF inteiro tem um único código
    # IBGE (5300108), então o consumo de Planaltina está incluído no de Brasília na BDGD.
    Cidade("Planaltina",              "DF", None,      -15.6194, -47.6514, False, "Centro-Oeste", ()),
    Cidade("Vitória",                 "ES", "3205309", -20.3155, -40.3128, True,  "Sudeste",      (380,)),
    Cidade("Cachoeiro de Itapemirim", "ES", "3201209", -20.8489, -41.1128, False, "Sudeste",      (380,)),
    Cidade("Goiânia",                 "GO", "5208707", -16.6869, -49.2648, True,  "Centro-Oeste", (6072,)),
    Cidade("Anápolis",                "GO", "5201108", -16.3281, -48.9530, False, "Centro-Oeste", (6072,)),
    Cidade("São Luís",                "MA", "2111300",  -2.5307, -44.3068, True,  "Nordeste",     (37,)),
    Cidade("Imperatriz",              "MA", "2105302",  -5.5185, -47.4777, False, "Nordeste",     (37,)),
    Cidade("Cuiabá",                  "MT", "5103403", -15.6014, -56.0979, True,  "Centro-Oeste", (405,)),
    Cidade("Rondonópolis",            "MT", "5107602", -16.4673, -54.6372, False, "Centro-Oeste", (405,)),
    Cidade("Campo Grande",            "MS", "5002704", -20.4697, -54.6201, True,  "Centro-Oeste", (404,)),
    Cidade("Dourados",                "MS", "5003702", -22.2231, -54.8120, False, "Centro-Oeste", (404,)),
    Cidade("Belo Horizonte",          "MG", "3106200", -19.9167, -43.9345, True,  "Sudeste",      (4950,)),
    Cidade("Uberlândia",              "MG", "3170206", -18.9186, -48.2772, False, "Sudeste",      (4950,)),
    Cidade("Belém",                   "PA", "1501402",  -1.4558, -48.4902, True,  "Norte",        (371,)),
    Cidade("Santarém",                "PA", "1506807",  -2.4431, -54.7083, False, "Norte",        (371,)),
    Cidade("João Pessoa",             "PB", "2507507",  -7.1195, -34.8450, True,  "Nordeste",     (6600,)),
    # Campina Grande era atendida pela Energisa Borborema, incorporada à Energisa Paraíba (ver VIGENCIA)
    Cidade("Campina Grande",          "PB", "2504009",  -7.2306, -35.8811, False, "Nordeste",     (6611, 6600)),
    Cidade("Curitiba",                "PR", "4106902", -25.4284, -49.2733, True,  "Sul",          (2866,)),
    Cidade("Londrina",                "PR", "4113700", -23.3045, -51.1696, False, "Sul",          (2866,)),
    Cidade("Recife",                  "PE", "2611606",  -8.0476, -34.8770, True,  "Nordeste",     (43,)),
    Cidade("Caruaru",                 "PE", "2604106",  -8.2837, -35.9761, False, "Nordeste",     (43,)),
    Cidade("Teresina",                "PI", "2211001",  -5.0920, -42.8038, True,  "Nordeste",     (38,)),
    Cidade("Parnaíba",                "PI", "2207702",  -2.9055, -41.7754, False, "Nordeste",     (38,)),
    Cidade("Rio de Janeiro",          "RJ", "3304557", -22.9068, -43.1729, True,  "Sudeste",      (382,)),
    Cidade("Campos dos Goytacazes",   "RJ", "3301009", -21.7622, -41.3181, False, "Sudeste",      (383,)),
    Cidade("Natal",                   "RN", "2408102",  -5.7945, -35.2110, True,  "Nordeste",     (40,)),
    Cidade("Mossoró",                 "RN", "2408003",  -5.1875, -37.3442, False, "Nordeste",     (40,)),
    Cidade("Porto Alegre",            "RS", "4314902", -30.0346, -51.2177, True,  "Sul",          (5707,)),
    # Caxias do Sul era da RGE original (397) até a fusão com a RGE Sul (396) em 2019 (ver VIGENCIA)
    Cidade("Caxias do Sul",           "RS", "4305108", -29.1678, -51.1794, False, "Sul",          (397, 396)),
    Cidade("Porto Velho",             "RO", "1100205",  -8.7612, -63.9004, True,  "Norte",        (369,)),
    Cidade("Ji-Paraná",               "RO", "1100122", -10.8853, -61.9517, False, "Norte",        (369,)),
    Cidade("Boa Vista",               "RR", "1400100",   2.8235, -60.6758, True,  "Norte",        (370,)),
    Cidade("Rorainópolis",            "RR", "1400472",   0.9461, -60.4183, False, "Norte",        (370,)),
    Cidade("Florianópolis",           "SC", "4205407", -27.5954, -48.5480, True,  "Sul",          (5697,)),
    Cidade("Joinville",               "SC", "4209102", -26.3044, -48.8487, False, "Sul",          (5697,)),
    Cidade("São Paulo",               "SP", "3550308", -23.5505, -46.6333, True,  "Sudeste",      (390,)),
    Cidade("Campinas",                "SP", "3509502", -22.9099, -47.0626, False, "Sudeste",      (63,)),
    Cidade("Aracaju",                 "SE", "2800308", -10.9472, -37.0731, True,  "Nordeste",     (6587,)),
    Cidade("Itabaiana",               "SE", "2802908", -10.6850, -37.4253, False, "Nordeste",     (6587,)),
    Cidade("Palmas",                  "TO", "1721000", -10.1840, -48.3336, True,  "Norte",        (32,)),
    Cidade("Araguaína",               "TO", "1702109",  -7.1924, -48.2044, False, "Norte",        (32,)),
]
# fmt: on
CIDADES_POR_IBGE = {cidade.cod_ibge: cidade for cidade in CIDADES if cidade.cod_ibge}
UFS = list(dict.fromkeys(cidade.uf for cidade in CIDADES))

# Anos em que uma distribuidora atendeu a cidade, quando isso mudou no período (None = sem limite).
# Fora desses anos, o arquivo da distribuidora nem é baixado para a cidade, e qualquer consumo com o
# código da cidade nele é descartado (ex.: 1 UC de Campina Grande cadastrada na Energisa Paraíba).
VIGENCIA = {
    ("4305108", 397): (None, 2018),  # Caxias do Sul: RGE original
    ("4305108", 396): (2019, None),  # Caxias do Sul: RGE após a fusão
    ("2504009", 6611): (None, 2022),  # Campina Grande: Energisa Borborema
    ("2504009", 6600): (2023, None),  # Campina Grande: Energisa Paraíba
}


def atende(cidade: Cidade, cod_distribuidora: int, ano: int) -> bool:
    """True se a distribuidora atendia a cidade naquele ano (config.CIDADES + VIGENCIA)."""
    if cod_distribuidora not in cidade.distribuidoras:
        return False
    primeiro, ultimo = VIGENCIA.get(
        (cidade.cod_ibge or "", cod_distribuidora), (None, None)
    )
    return (primeiro is None or ano >= primeiro) and (ultimo is None or ano <= ultimo)


# =============================================================================
# Relatório de qualidade
# =============================================================================
class Relatorio:
    """Acumula métricas de qualidade (base, etapa, métrica, valor) para reports/qualidade_dados.csv."""

    def __init__(self):
        self.linhas = []

    def registrar(self, base, etapa, metrica, valor):
        self.linhas.append(
            {"base": base, "etapa": etapa, "metrica": metrica, "valor": valor}
        )
        print(f"   [{base}] {etapa}: {metrica} = {valor}")

    def tabela(self):
        return pd.DataFrame(self.linhas, columns=["base", "etapa", "metrica", "valor"])


# =============================================================================
# Utilitários
# =============================================================================
def configurar_saida():
    """Evita erro ao imprimir caracteres que o terminal não suporta e mostra o progresso na hora."""
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(errors="replace", line_buffering=True)


def sem_acento(texto):
    """Remove acentos, passa para minúsculas e tira espaços das pontas: ' São Paulo' -> 'sao paulo'."""
    decomposto = unicodedata.normalize("NFD", texto)
    return (
        "".join(c for c in decomposto if unicodedata.category(c) != "Mn")
        .lower()
        .strip()
    )


def br(numero, casas=0):
    """Formata um número no padrão brasileiro: br(1234.5, 1) -> '1.234,5'."""
    return f"{numero:,.{casas}f}".translate(str.maketrans(",.", ".,"))


def formatar_bytes(n):
    """Tamanho legível: 1536 -> '1,5 KB'."""
    for unidade in ("B", "KB", "MB", "GB"):
        if n < 1024 or unidade == "GB":
            return f"{br(n, 1)} {unidade}"
        n /= 1024


def nova_sessao():
    sessao = requests.Session()
    sessao.headers["User-Agent"] = USER_AGENT
    return sessao


def get_json(sessao, url, params=None, tentativas=4):
    """GET que devolve o JSON da resposta, com novas tentativas e espera crescente em caso de falha.
    Se a API avisar que o limite de requisições foi atingido (HTTP 429), espera o tempo pedido."""
    for tentativa in range(1, tentativas + 1):
        espera = 5 * tentativa
        try:
            resposta = sessao.get(url, params=params, timeout=60)
            if resposta.status_code == 429:
                retry_after = resposta.headers.get("Retry-After", "")
                espera = int(retry_after) if retry_after.isdigit() else 65
            resposta.raise_for_status()
            dados = resposta.json()
            if (
                isinstance(dados, dict) and "error" in dados
            ):  # o ArcGIS responde 200 com o erro no corpo
                raise RuntimeError(dados["error"])
            return dados
        except Exception as erro:
            if tentativa == tentativas:
                raise
            print(f"   (falha ao consultar {url}: {erro}; nova tentativa em {espera}s)")
            time.sleep(espera)
    raise RuntimeError(f"não foi possível consultar {url}")


def ler_csv(caminho, **kwargs):
    return pd.read_csv(
        caminho,
        sep=CSV_SEPARADOR,
        decimal=CSV_DECIMAL,
        encoding=CSV_CODIFICACAO,
        **kwargs,
    )


def salvar_csv(tabela, caminho):
    """Grava o CSV num arquivo temporário e só então o renomeia, para nunca deixar um CSV pela metade."""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    temporario = caminho.with_name(caminho.name + ".tmp")
    tabela.to_csv(
        temporario,
        index=False,
        sep=CSV_SEPARADOR,
        decimal=CSV_DECIMAL,
        encoding=CSV_CODIFICACAO,
    )
    temporario.replace(caminho)
