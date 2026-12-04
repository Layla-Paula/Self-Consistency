"""
Auditoria dos enunciados e alternativas do GSM8K e do AQuA-RAT

Uso na raiz do projeto:

    python -m codigo.preparacao.auditar_traducoes gerar
    
    python -m codigo.preparacao.auditar_traducoes revisao

    python -m codigo.preparacao.auditar_traducoes calcular
"""

# Utilizo json para ler os datasets e os resultados dos experimentos.
import json

# Utilizo csv para gerar e ler os arquivos da revisão humana.
import csv

# Utilizo random para selecionar as questões aleatoriamente.
import random

# Utilizo argparse para escolher a operação pelo terminal.
import argparse

# Utilizo Path para trabalhar com os caminhos dos arquivos.
from pathlib import Path

# Utilizo Counter para contar as classificações da revisão.
from collections import Counter


# CONFIGURAÇÕES


# Identifico a raiz do projeto a partir da localização deste arquivo.
RAIZ = Path(__file__).resolve().parents[2]

# Defino os caminhos dos datasets traduzidos.
DATASETS = {
    "gsm8k": (
        RAIZ / "dados/gsm8k/final/gsm8k_ptbr.json"
    ),

    "aqua_rat": (
        RAIZ / "dados/aqua_rat/final/aqua_rat_ptbr_argos.json"
    ),
}

# Defino as três técnicas utilizadas nos experimentos.
TECNICAS = [
    "few_shot",
    "chain_of_thought",
    "self_consistency",
]

# Defino a pasta onde estão os resultados dos experimentos.
PASTA_RESULTADOS = RAIZ / "resultados"

# Defino a pasta do experimento principal (200 questões e 10 exemplos).
# Considero apenas ela, pois as demais execuções são exploratórias,
# com mais questões, e não fazem parte da análise do artigo.
PASTA_PRINCIPAL = "limite_200_exemplos_10"

# Defino uma pasta separada para os resultados da auditoria.
PASTA_AUDITORIA = (
    PASTA_RESULTADOS / "metricas/auditoria_traducoes"
)

# Defino a quantidade de questões que desejo revisar por dataset.
QUANTIDADE_AMOSTRA = 50

# Utilizo uma semente fixa para reproduzir a seleção das questões.
SEMENTE = 42

# Defino as classificações permitidas durante a revisão humana.
CLASSIFICACOES = [
    "correta",
    "leve",
    "grave",
]

# Defino os campos que serão armazenados nos arquivos CSV.
CAMPOS = [
    "dataset",
    "id",
    "split",
    "enunciado_original",
    "enunciado_traduzido",
    "alternativas_originais",
    "alternativas_traduzidas",
    "classificacao",
    "justificativa",
]


# Questões que devem ser vistas primeiro na interface de revisão:
# todas as classificadas como graves e as de fronteira entre classes.
REVISAR_PRIMEIRO = {
    # GSM8K
    "train_195", "train_134", "train_177", "train_186", "train_178",
    "train_121", "train_180", "train_58",
    # AQuA-RAT
    "aqua_rat_train_00070", "aqua_rat_train_00008",
    "aqua_rat_train_00191", "aqua_rat_train_00071",
    "aqua_rat_train_00168", "aqua_rat_train_00181",
    "aqua_rat_train_00190", "aqua_rat_train_00182",
    "aqua_rat_train_00197", "aqua_rat_train_00087",
    "aqua_rat_train_00011", "aqua_rat_train_00129",
}


def proximo_indice(lista, atual, passo):
    # Retorno o índice vizinho dentro da lista de índices visíveis.
    if passo > 0:
        seguintes = [i for i in lista if i > atual]
        return seguintes[0] if seguintes else atual
    if passo < 0:
        anteriores = [i for i in lista if i < atual]
        return anteriores[-1] if anteriores else atual
    return atual


# LEITURA DOS ARQUIVOS JSON


def carregar_json(caminho):

    # Verifico se o arquivo existe antes de tentar abri-lo.
    if not caminho.is_file():

        # Interrompo a operação se o arquivo não for encontrado.
        raise FileNotFoundError(
            f"Arquivo não encontrado: {caminho}"
        )

    # Abro o arquivo somente para leitura, preservando seu conteúdo.
    with caminho.open("r", encoding="utf-8") as arquivo:

        # Converto o conteúdo JSON em uma estrutura do Python.
        return json.load(arquivo)


# IDENTIFICAÇÃO DAS QUESTÕES UTILIZADAS


def identificar_questoes_utilizadas(dataset):

    # Utilizo um conjunto para impedir a repetição de identificadores.
    ids_utilizados = set()

    # Contabilizo os arquivos de execução considerados.
    arquivos_utilizados = 0

    # Percorro as três técnicas utilizadas no trabalho.
    for tecnica in TECNICAS:

        # Identifico a pasta de resultados da técnica e do dataset.
        pasta = PASTA_RESULTADOS / tecnica / dataset / PASTA_PRINCIPAL

        # Verifico se a pasta existe.
        if not pasta.exists():

            # Informo que não encontrei resultados nessa pasta.
            print(f"Pasta não encontrada: {pasta}")

            # Continuo procurando nas demais técnicas.
            continue

        # Procuro os arquivos JSON, incluindo os das subpastas.
        for caminho in sorted(pasta.rglob("*.json")):

            # Ignoro arquivos de progresso e avaliações derivadas.
            if caminho.name.endswith((
                ".progresso.json",
                ".auditado.json",
                ".revisoes.json",
            )):

                # Passo para o próximo arquivo.
                continue

            # Carrego o conteúdo do arquivo de resultados.
            dados = carregar_json(caminho)

            # Verifico se o conteúdo possui a estrutura esperada.
            if not isinstance(dados, dict):

                # Ignoro arquivos que não representam uma execução.
                continue

            # Confiro se o resultado pertence ao dataset desejado.
            if dados.get("dataset") != dataset:

                # Evito utilizar resultados de outros conjuntos.
                continue

            # Considero apenas as execuções finalizadas.
            if dados.get("status") not in (
                "concluido",
                "concluido_com_falhas",
            ):

                # Ignoro execuções ainda em andamento.
                continue

            # Recupero a lista de resultados individuais.
            resultados = dados.get("resultados", [])

            # Verifico se os resultados estão organizados em uma lista.
            if not isinstance(resultados, list):

                # Ignoro arquivos com estrutura incompatível.
                continue

            # Contabilizo o arquivo de execução considerado.
            arquivos_utilizados += 1

            # Percorro os resultados individuais das questões.
            for resultado in resultados:

                # Excluo as questões utilizadas como exemplos.
                if resultado.get("usada_como_exemplo", False):
                    continue

                # Excluo os registros com falhas técnicas.
                if resultado.get("falha_tecnica", False):
                    continue

                # Considero apenas questões com avaliação definida.
                if not isinstance(resultado.get("acertou"), bool):
                    continue

                # Recupero o identificador da questão.
                identificador = resultado.get("id")

                # Verifico se o identificador está disponível.
                if identificador is not None:

                    # Padronizo o identificador como texto.
                    # O conjunto impede que o mesmo ID seja repetido.
                    ids_utilizados.add(str(identificador))

    # Apresento a quantidade de arquivos considerados.
    print(f"Arquivos considerados: {arquivos_utilizados}")

    # Apresento a quantidade de questões diferentes encontradas.
    print(f"Questões únicas utilizadas: {len(ids_utilizados)}")

    # Retorno os identificadores encontrados.
    return ids_utilizados


# ORGANIZAÇÃO DAS ALTERNATIVAS


def formatar_alternativas(alternativas):

    # Verifico se as alternativas estão organizadas em um dicionário.
    if isinstance(alternativas, dict):

        # Organizo cada alternativa com sua letra e seu conteúdo.
        return "\n".join(
            f"{letra}) {texto}"
            for letra, texto in sorted(alternativas.items())
        )

    # Verifico se as alternativas estão organizadas em uma lista.
    if isinstance(alternativas, list):

        # Uno os elementos da lista, separando-os por linhas.
        return "\n".join(str(item) for item in alternativas)

    # Retorno um texto vazio quando não existem alternativas.
    return ""


# PREPARAÇÃO DOS REGISTROS PARA REVISÃO


def montar_registro(dataset, questao):

    # Organizo os campos necessários para a comparação humana.
    return {

        # Identifico o conjunto de dados.
        "dataset": dataset,

        # Preservo o identificador original da questão.
        "id": str(questao["id"]),

        # Registro a partição original da questão.
        "split": questao.get("split", ""),

        # Registro o enunciado em inglês.
        "enunciado_original": questao.get("question_en", ""),

        # Registro o enunciado em português.
        "enunciado_traduzido": questao.get("question_pt", ""),

        # Organizo as alternativas originais, quando existentes.
        "alternativas_originais": formatar_alternativas(
            questao.get("options_en")
        ),

        # Organizo as alternativas traduzidas, quando existentes.
        "alternativas_traduzidas": formatar_alternativas(
            questao.get("options_pt")
        ),

        # Deixo a classificação vazia para preenchimento humano.
        "classificacao": "",

        # Deixo a justificativa vazia para preenchimento humano.
        "justificativa": "",
    }


# SELEÇÃO DA AMOSTRA


def selecionar_amostra(dataset):

    # Apresento o nome do dataset que será processado.
    print(f"\nDataset: {dataset.upper()}")

    # Identifico as questões efetivamente avaliadas nos experimentos.
    ids_utilizados = identificar_questoes_utilizadas(dataset)

    # Confiro a população esperada antes de realizar o sorteio.
    if len(ids_utilizados) != 200:
        raise ValueError(
            f"{dataset}: esperava 200 questões avaliadas, encontrei "
            f"{len(ids_utilizados)}. Confira os resultados do experimento principal."
        )

    # Carrego o arquivo JSON do dataset traduzido.
    dados = carregar_json(DATASETS[dataset])

    # Recupero a lista completa de questões do dataset.
    questoes = dados["problemas"]

    # Organizo as questões por identificador para facilitar a busca.
    questoes_por_id = {
        str(questao["id"]): questao
        for questao in questoes
    }

    # Verifico se existem IDs dos resultados ausentes no dataset.
    ids_ausentes = ids_utilizados - set(questoes_por_id)

    # Interrompo a seleção se houver questões sem correspondência.
    if ids_ausentes:

        raise ValueError(
            f"{len(ids_ausentes)} IDs não encontrados no dataset."
        )

    # Ordeno os IDs para garantir uma seleção reproduzível.
    ids_disponiveis = sorted(ids_utilizados)

    # Verifico se existem questões suficientes para a amostra.
    if len(ids_disponiveis) < QUANTIDADE_AMOSTRA:

        # Evito gerar uma amostra menor sem informar o problema.
        raise ValueError(
            f"{dataset}: quantidade insuficiente de questões."
        )

    # Crio um gerador aleatório com a semente definida.
    gerador = random.Random(SEMENTE)

    # Seleciono as questões aleatoriamente e sem repetição.
    ids_selecionados = gerador.sample(
        ids_disponiveis,
        QUANTIDADE_AMOSTRA
    )

    # Recupero os textos das questões selecionadas.
    amostra = [
        montar_registro(dataset, questoes_por_id[identificador])
        for identificador in ids_selecionados
    ]

    # Registro os dados necessários para reproduzir a seleção.
    metadados = {
        "dataset": dataset,
        "semente": SEMENTE,
        "escopo": "enunciado_e_alternativas",
        "total_dataset": len(questoes),
        "total_questoes_utilizadas": len(ids_disponiveis),
        "quantidade_amostra": len(amostra),
        "ids_selecionados": ids_selecionados,
    }

    # Verifico se o dataset possui sinalizações automáticas salvas.
    if dataset == "aqua_rat":

        # Conto todas as questões sinalizadas no dataset.
        total_sinalizadas = sum(
            questao.get("revisao_necessaria") is True
            for questao in questoes
        )

        # Conto as questões sinalizadas entre as utilizadas.
        utilizadas_sinalizadas = sum(
            questoes_por_id[identificador].get(
                "revisao_necessaria"
            ) is True
            for identificador in ids_disponiveis
        )

        # Conto as questões sinalizadas dentro da amostra.
        amostra_sinalizadas = sum(
            questoes_por_id[identificador].get(
                "revisao_necessaria"
            ) is True
            for identificador in ids_selecionados
        )

        # Armazeno os totais de sinalizações separadamente.
        metadados.update({
            "total_sinalizadas": total_sinalizadas,
            "utilizadas_sinalizadas": utilizadas_sinalizadas,
            "amostra_sinalizadas": amostra_sinalizadas,
        })

    else:

        # O GSM8K não possui o histórico de sinalizações no JSON.
        # Utilizo None para indicar que essa informação é desconhecida.
        metadados.update({
            "total_sinalizadas": None,
            "utilizadas_sinalizadas": None,
            "amostra_sinalizadas": None,
        })

    # Retorno a amostra e as informações sobre sua seleção.
    return amostra, metadados


# SALVAMENTO DOS ARQUIVOS


def salvar_json(caminho, dados):

    # Abro o arquivo para escrita, sem sobrescrever arquivos existentes.
    with caminho.open("x", encoding="utf-8") as arquivo:

        # Salvo os dados com acentos e indentação para facilitar a leitura.
        json.dump(
            dados,
            arquivo,
            ensure_ascii=False,
            indent=4
        )


def salvar_csv(caminho, registros):

    # Abro o CSV sem permitir a substituição de uma revisão existente.
    # Utilizo utf-8-sig para facilitar a leitura dos acentos no Excel.
    with caminho.open(
        "x",
        encoding="utf-8-sig",
        newline=""
    ) as arquivo:

        # Defino as colunas e utilizo ponto e vírgula como separador.
        escritor = csv.DictWriter(
            arquivo,
            fieldnames=CAMPOS,
            delimiter=";"
        )

        # Escrevo os nomes das colunas.
        escritor.writeheader()

        # Escrevo os registros das questões selecionadas.
        escritor.writerows(registros)


# GERAÇÃO DOS ARQUIVOS PARA REVISÃO


def gerar_auditoria():

    # Crio a pasta da auditoria, caso ela ainda não exista.
    PASTA_AUDITORIA.mkdir(
        parents=True,
        exist_ok=True
    )

    # Verifico previamente se já existem arquivos de revisão.
    for dataset in DATASETS:

        # Defino os caminhos dos arquivos que serão gerados.
        caminho_csv = PASTA_AUDITORIA / f"revisao_{dataset}.csv"

        caminho_json = PASTA_AUDITORIA / f"amostra_{dataset}.json"

        # Impedo a substituição de uma amostra ou revisão existente.
        if caminho_csv.exists() or caminho_json.exists():

            raise FileExistsError(
                f"Já existem arquivos de auditoria para {dataset}."
            )

    # Preparo as amostras antes de começar a salvar os arquivos.
    auditorias = {
        dataset: selecionar_amostra(dataset)
        for dataset in DATASETS
    }

    # Percorro os conjuntos de dados preparados.
    for dataset, (amostra, metadados) in auditorias.items():

        # Defino o caminho do CSV destinado à revisão humana.
        caminho_csv = PASTA_AUDITORIA / f"revisao_{dataset}.csv"

        # Defino o caminho do JSON que registra a amostra original.
        caminho_json = PASTA_AUDITORIA / f"amostra_{dataset}.json"

        # Salvo o CSV que será preenchido durante a revisão.
        salvar_csv(caminho_csv, amostra)

        # Preservo a amostra original e seus metadados em JSON.
        salvar_json(
            caminho_json,
            {
                "metadados": metadados,
                "questoes": amostra,
            }
        )

        # Apresento a quantidade de questões selecionadas.
        print(f"Questões selecionadas: {len(amostra)}")

        # Apresento a localização do arquivo de revisão.
        print(f"Arquivo de revisão: {caminho_csv}")

    # Informo que a geração dos arquivos foi concluída.
    print("\nArquivos preparados para revisão humana.")


# CÁLCULO DAS TAXAS


def calcular_porcentagem(quantidade, total):

    # Evito uma divisão por zero quando não existem questões.
    if total == 0:

        # Retorno None porque não existe uma taxa calculável.
        return None

    # Divido a quantidade pelo total e multiplico por 100.
    return round((quantidade / total) * 100, 2)


def calcular_resultados(dataset):

    # Defino o caminho do arquivo preenchido durante a revisão.
    caminho_csv = PASTA_AUDITORIA / f"revisao_{dataset}.csv"

    # Defino o caminho do registro original da amostra.
    caminho_json = PASTA_AUDITORIA / f"amostra_{dataset}.json"

    # Recupero a amostra original para verificar os identificadores.
    amostra_original = carregar_json(caminho_json)

    # Recupero os metadados da seleção.
    metadados = amostra_original["metadados"]

    # Organizo os registros originais por identificador.
    originais = {
        questao["id"]: questao
        for questao in amostra_original["questoes"]
    }

    # Abro o CSV preenchido para leitura.
    with caminho_csv.open(
        "r",
        encoding="utf-8-sig",
        newline=""
    ) as arquivo:

        # Converto cada linha do CSV em um dicionário.
        registros = list(
            csv.DictReader(arquivo, delimiter=";")
        )

    # Recupero os identificadores presentes no CSV.
    ids_csv = [registro["id"] for registro in registros]

    # Verifico se existem questões duplicadas.
    if len(ids_csv) != len(set(ids_csv)):

        raise ValueError(
            f"{dataset}: existem questões duplicadas no CSV."
        )

    # Verifico se todas as questões pertencem à amostra original.
    if set(ids_csv) != set(originais):

        raise ValueError(
            f"{dataset}: os IDs da amostra foram alterados."
        )

    # Crio um contador para armazenar as classificações.
    contagem = Counter()

    # Crio uma lista para registrar as questões ainda não revisadas.
    pendentes = []

    # Percorro as questões presentes no arquivo CSV.
    for registro in registros:

        # Recupero a questão original pelo identificador.
        original = originais[registro["id"]]

        # Confiro se os textos e demais dados foram preservados.
        for campo in CAMPOS:

            # Permito alterações apenas nos campos da revisão.
            if campo in ("classificacao", "justificativa"):
                continue

            # Verifico se algum campo original foi modificado.
            if registro[campo] != str(original[campo]):

                raise ValueError(
                    f"Campo alterado: {registro['id']} / {campo}"
                )

        # Padronizo a classificação para evitar diferenças de escrita.
        classificacao = registro["classificacao"].strip().lower()

        # Recupero a justificativa fornecida durante a revisão.
        justificativa = registro["justificativa"].strip()

        # Verifico se a questão ainda não foi classificada.
        if not classificacao:

            # Registro o identificador como pendente.
            pendentes.append(registro["id"])

            # Não contabilizo questões que ainda não foram revisadas.
            continue

        # Verifico se a classificação está entre as permitidas.
        if classificacao not in CLASSIFICACOES:

            raise ValueError(
                f"Classificação inválida em {registro['id']}: "
                f"{classificacao}"
            )

        # Exijo uma justificativa quando existe problema de tradução.
        if classificacao in ("leve", "grave") and not justificativa:

            raise ValueError(
                f"Justificativa ausente em {registro['id']}."
            )

        # Incremento a quantidade da classificação encontrada.
        contagem[classificacao] += 1

    # Calculo o total de questões efetivamente revisadas.
    revisadas = sum(contagem.values())

    # Recupero a quantidade de questões corretas.
    corretas = contagem["correta"]

    # Recupero a quantidade de problemas leves.
    leves = contagem["leve"]

    # Recupero a quantidade de problemas graves.
    graves = contagem["grave"]

    # Somo as duas categorias de problemas de tradução.
    total_problemas = leves + graves

    # Organizo os resultados quantitativos da auditoria.
    resultado = {

        # Preservo os dados utilizados na seleção da amostra.
        "metadados": metadados,

        # Registro se todas as questões foram revisadas.
        "revisao_concluida": len(pendentes) == 0,

        # Registro o total de questões revisadas.
        "questoes_revisadas": revisadas,

        # Registro a quantidade de questões ainda pendentes.
        "questoes_pendentes": len(pendentes),

        # Registro as questões sem problemas de tradução.
        "questoes_corretas": corretas,

        # Registro as questões com problemas leves.
        "problemas_leves": leves,

        # Registro as questões com problemas graves.
        "problemas_graves": graves,

        # Registro o total de questões com problemas.
        "total_problemas": total_problemas,

        # Calculo a porcentagem de traduções corretas.
        "taxa_corretas": calcular_porcentagem(
            corretas, revisadas
        ),

        # Calculo a porcentagem de problemas leves.
        "taxa_problemas_leves": calcular_porcentagem(
            leves, revisadas
        ),

        # Calculo a porcentagem de problemas graves.
        "taxa_problemas_graves": calcular_porcentagem(
            graves, revisadas
        ),

        # Calculo a porcentagem total de problemas.
        "taxa_total_problemas": calcular_porcentagem(
            total_problemas, revisadas
        ),

        # Preservo os identificadores ainda pendentes.
        "ids_pendentes": pendentes,
    }

    # Apresento os resultados no terminal.
    print(f"\n{dataset.upper()}")
    print(f"Questões revisadas: {revisadas}")
    print(f"Questões pendentes: {len(pendentes)}")
    print(f"Corretas: {corretas}")
    print(f"Problemas leves: {leves}")
    print(f"Problemas graves: {graves}")
    print(f"Total de problemas: {total_problemas}")
    print(f"Taxa de problemas: {resultado['taxa_total_problemas']}%")

    # Informo quando os resultados ainda são parciais.
    if pendentes:

        print("ATENÇÃO: revisão ainda não concluída.")

    # Retorno os resultados calculados.
    return resultado


# RELATÓRIO GERAL


def gerar_relatorio():

    # Crio um dicionário para armazenar os resultados dos datasets.
    resultados = {}

    # Percorro os dois conjuntos de dados traduzidos.
    for dataset in DATASETS:

        # Calculo os indicadores de cada conjunto separadamente.
        resultados[dataset] = calcular_resultados(dataset)

    # Defino o caminho do relatório geral da auditoria.
    caminho = PASTA_AUDITORIA / "relatorio_auditoria.json"

    # Abro somente o relatório derivado para escrita.
    # Posso atualizá-lo à medida que concluo a revisão.
    with caminho.open("w", encoding="utf-8") as arquivo:

        # Salvo os indicadores calculados em formato JSON.
        json.dump(
            resultados,
            arquivo,
            ensure_ascii=False,
            indent=4
        )

    # Informo onde o relatório foi armazenado.
    print(f"\nRelatório salvo em: {caminho}")


# INTERFACE DE REVISÃO HUMANA


def revisao():
    # Importo a interface apenas quando solicito a revisão.
    import tkinter as tk
    from tkinter import ttk, messagebox
    from tkinter.scrolledtext import ScrolledText
    import tempfile
    import os

    # Carrego os CSVs existentes e confiro os textos com as amostras JSON.
    dados = {}
    for dataset in DATASETS:
        caminho = PASTA_AUDITORIA / f"revisao_{dataset}.csv"
        amostra = carregar_json(PASTA_AUDITORIA / f"amostra_{dataset}.json")
        with caminho.open("r", encoding="utf-8-sig", newline="") as arquivo:
            registros = list(csv.DictReader(arquivo, delimiter=";"))
        originais = {q["id"]: q for q in amostra["questoes"]}
        if len(registros) != len(originais) or {q["id"] for q in registros} != set(originais):
            raise ValueError(f"IDs incompatíveis: {dataset}")
        for q in registros:
            for campo in CAMPOS:
                if campo not in ("classificacao", "justificativa") and q[campo] != str(originais[q["id"]][campo]):
                    raise ValueError(f"Campo alterado: {q['id']} / {campo}")
        dados[dataset] = registros

    janela = tk.Tk()
    janela.title("Auditoria das traduções — revisão humana")
    janela.geometry("1100x760")
    janela.minsize(760, 480)
    try:
        janela.state("zoomed")
    except tk.TclError:
        pass
    dataset_var = tk.StringVar(value="gsm8k")
    classe = tk.StringVar()
    filtro = tk.BooleanVar(value=False)
    estado = {"dataset": "gsm8k", "indice": 0}
    topo = ttk.Frame(janela, padding=12)
    topo.pack(fill="x")
    ttk.Label(topo, text="Dataset:").pack(side="left")
    seletor = ttk.Combobox(topo, textvariable=dataset_var, values=list(DATASETS), state="readonly", width=15)
    seletor.pack(side="left", padx=8)
    ttk.Checkbutton(topo, text="Só graves e dúvidas", variable=filtro, command=lambda: alternar_filtro()).pack(side="left", padx=8)
    progresso = ttk.Label(topo)
    progresso.pack(side="left", padx=12)
    identificador = ttk.Label(janela, padding=8)
    identificador.pack(fill="x")
    painel = ttk.Frame(janela, padding=10)
    # Reservo primeiro o espaço dos controles inferiores.
    painel.columnconfigure((0, 1), weight=1, uniform="texto")
    painel.rowconfigure(1, weight=1)
    caixas = []
    for coluna, titulo in enumerate(("Original — inglês", "Tradução — português")):
        ttk.Label(painel, text=titulo).grid(row=0, column=coluna, sticky="w")
        caixa = ScrolledText(painel, height=5, width=30, wrap="word", font=("Segoe UI", 12), padx=10, pady=10)
        caixa.grid(row=1, column=coluna, sticky="nsew", padx=4)
        caixas.append(caixa)
    rodape = ttk.Frame(janela, padding=12)
    rodape.pack(side="bottom", fill="x")
    painel.pack(fill="both", expand=True)
    ttk.Label(rodape, text="Correta: fiel | Leve: sentido preservado | Grave: sentido comprometido").pack(anchor="w")
    opcoes = ttk.Frame(rodape)
    opcoes.pack(fill="x", pady=6)
    for valor in CLASSIFICACOES:
        ttk.Radiobutton(opcoes, text=valor.capitalize(), value=valor, variable=classe).pack(side="left", padx=12)
    ttk.Label(rodape, text="Justificativa (obrigatória para leve ou grave):").pack(anchor="w")
    justificativa = tk.Text(rodape, height=3, wrap="word", font=("Segoe UI", 11))
    justificativa.pack(fill="x")
    ttk.Label(rodape, text="Ctrl+Enter: confirmar e avançar").pack(anchor="w")

    def atual():
        return dados[estado["dataset"]][estado["indice"]]

    def visiveis():
        # Indices exibidos: todos ou somente graves e questões de fronteira.
        registros = dados[estado["dataset"]]
        if not filtro.get():
            return list(range(len(registros)))
        return [i for i, q in enumerate(registros) if q["id"] in REVISAR_PRIMEIRO]

    def mostrar():
        # Exibo somente os dados enviados ao modelo na questão avaliada.
        q = atual()
        registros = dados[estado["dataset"]]
        n = sum(r["classificacao"] in CLASSIFICACOES for r in registros)
        progresso.config(text=f"Revisadas: {n}/{len(registros)} | Pendentes: {len(registros)-n}")
        lista = visiveis()
        extra = ""
        if filtro.get() and estado["indice"] in lista:
            extra = f" | Filtro: {lista.index(estado['indice'])+1}/{len(lista)}"
        identificador.config(text=f"Questão {estado['indice']+1}/{len(registros)} — {q['id']}{extra}")
        for caixa, sufixo, alternativas in zip(caixas, ("original", "traduzido"), ("alternativas_originais", "alternativas_traduzidas")):
            texto = q[f"enunciado_{sufixo}"]
            if q[alternativas] or estado["dataset"] == "aqua_rat":
                texto += "\n\nALTERNATIVAS\n\n" + (q[alternativas] or "[Ausentes]")
            caixa.config(state="normal")
            caixa.delete("1.0", "end")
            caixa.insert("1.0", texto)
            caixa.config(state="disabled")
        classe.set(q["classificacao"])
        justificativa.delete("1.0", "end")
        justificativa.insert("1.0", q["justificativa"])

    def salvar():
        # Salvo somente a classificação e a justificativa, sem alterar os textos.
        q = atual()
        valor = classe.get()
        motivo = justificativa.get("1.0", "end-1c").strip()
        if (valor, motivo) == (q["classificacao"], q["justificativa"]):
            return True
        if valor not in CLASSIFICACOES or (valor != "correta" and not motivo):
            messagebox.showwarning("Revisão", "Selecione uma classificação e justifique problemas leves ou graves.", parent=janela)
            return False
        caminho = PASTA_AUDITORIA / f"revisao_{estado['dataset']}.csv"
        anterior = q.copy()
        q.update(classificacao=valor, justificativa=motivo)
        temporario = None
        try:
            # Escrevo primeiro em arquivo temporário para proteger o CSV original.
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8-sig", newline="", dir=caminho.parent, delete=False) as arquivo:
                temporario = Path(arquivo.name)
                escritor = csv.DictWriter(arquivo, fieldnames=CAMPOS, delimiter=";")
                escritor.writeheader()
                escritor.writerows(dados[estado["dataset"]])
            os.replace(temporario, caminho)
        except OSError as erro:
            q.update(anterior)
            if temporario is not None:
                temporario.unlink(missing_ok=True)
            messagebox.showerror("Erro ao salvar", str(erro))
            return False
        return True

    def navegar(passo):
        if passo == 1 and classe.get() not in CLASSIFICACOES:
            messagebox.showwarning("Revisão", "Selecione Correta, Leve ou Grave antes de confirmar.", parent=janela)
            return
        if salvar():
            registros = dados[estado["dataset"]]
            estado["indice"] = proximo_indice(visiveis(), estado["indice"], passo)
            mostrar()
            if passo == 1 and all(q["classificacao"] in CLASSIFICACOES for q in registros):
                messagebox.showinfo("Revisão concluída", "Todas as questões deste dataset foram revisadas.", parent=janela)

    def pendente():
        if salvar():
            registros = dados[estado["dataset"]]
            estado["indice"] = next((i for i,q in enumerate(registros) if not q["classificacao"]), 0)
            mostrar()

    def trocar(evento=None):
        destino = dataset_var.get()
        if not salvar():
            dataset_var.set(estado["dataset"])
            return
        estado.update(dataset=destino, indice=0)
        estado["indice"] = next((i for i,q in enumerate(dados[destino]) if not q["classificacao"]), 0)
        lista = visiveis()
        if estado["indice"] not in lista:
            estado["indice"] = lista[0]
        mostrar()

    def alternar_filtro():
        if not salvar():
            filtro.set(not filtro.get())
            return
        lista = visiveis()
        if estado["indice"] not in lista:
            estado["indice"] = lista[0]
        mostrar()

    def fechar():
        if salvar():
            janela.destroy()

    botoes = ttk.Frame(rodape)
    botoes.pack(fill="x", pady=8)
    for titulo, acao in (("Anterior", lambda: navegar(-1)), ("Salvar", lambda: navegar(0)), ("Confirmar e avançar", lambda: navegar(1)), ("Próxima pendente", pendente), ("Fechar", fechar)):
        ttk.Button(botoes, text=titulo, command=acao).pack(side="left", padx=4)
    janela.bind("<Control-Return>", lambda evento: navegar(1))
    seletor.bind("<<ComboboxSelected>>", trocar)
    janela.protocol("WM_DELETE_WINDOW", fechar)
    estado["indice"] = next((i for i,q in enumerate(dados["gsm8k"]) if not q["classificacao"]), 0)
    mostrar()
    janela.mainloop()


# EXECUÇÃO PRINCIPAL


def main():

    # Crio o interpretador dos argumentos recebidos pelo terminal.
    parser = argparse.ArgumentParser(
        description="Auditoria das traduções dos datasets."
    )

    # Defino as três operações disponíveis.
    parser.add_argument(
        "operacao",
        choices=["gerar", "revisao", "calcular"],
        help="Gerar a amostra, revisar ou calcular os resultados."
    )

    # Recupero a operação informada pelo usuário.
    argumentos = parser.parse_args()

    # Verifico se desejo preparar os arquivos para revisão.
    if argumentos.operacao == "gerar":

        # Executo a seleção das questões e o salvamento dos arquivos.
        gerar_auditoria()

    elif argumentos.operacao == "revisao":
        revisao()

    # Caso contrário, desejo calcular os resultados da revisão.
    else:

        # Executo o cálculo e gero o relatório geral.
        gerar_relatorio()



if __name__ == "__main__":
    main()