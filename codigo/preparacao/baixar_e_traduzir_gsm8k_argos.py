"""
GSM8K 
"""

from datasets import load_dataset # pip install datasets, carregamento e manipulação de conjuntos de dados
from argostranslate import package, translate # pip install argostranslate, tradução automática offline
# package: localiza, baixa e instala modelos; translate: acessa os modelos instalados e traduz os textos
# biblioteca padrão para ler e gravar dados no formato JSON.
import json
import os # interagir com arquivos e diretórios
import re # identifica padroes em textos, permite identificar números, proteger expressões matemáticas e validar gabaritos
# registra a data e a hora de criação do arquivo final
from datetime import datetime


# PASTAS
# pasta principal onde ficam os arquivos do GSM8K.
PASTA_BASE = "dados/gsm8k"
# os.path.join monta o caminho da subpasta sem precisar concatenar barras manualmente.
PASTA_ORIGINAIS = os.path.join(PASTA_BASE, "originais")
# pasta onde guardo o progresso das traduções.
PASTA_TRADUCOES = os.path.join(PASTA_BASE, "traducoes")
# pasta destinada ao conjunto de dados final.
PASTA_FINAL = os.path.join(PASTA_BASE, "final")

# caminho do JSON que preserva as questões originais em inglês.
ARQ_ORIGINAL = os.path.join(PASTA_ORIGINAIS, "gsm8k_original.json")
# caminho do arquivo que permite retomar a tradução sem começar do zero.
ARQ_PROGRESSO = os.path.join(PASTA_TRADUCOES, "progresso_traducao_argos.json")
# caminho do dataset traduzido utilizado posteriormente.
ARQ_FINAL = os.path.join(PASTA_FINAL, "gsm8k_ptbr.json")


# caminhos antigos que verifico para reaproveitar arquivos de versões anteriores.
ORIGINAIS_ANTIGOS = [
    os.path.join(PASTA_BASE, "gsm8k_original.json"),
    os.path.join(PASTA_ORIGINAIS, "gsm8k_todos_original.json"),
]
# local antigo do progresso, mantido para não perder traduções já feitas.
PROGRESSOS_ANTIGOS = [
    os.path.join(PASTA_BASE, "progresso_traducao_argos.json"),
]


# CRIAR PASTAS
# percorro as três subpastas que precisam existir antes de gravar os arquivos.
for pasta in (PASTA_ORIGINAIS, PASTA_TRADUCOES, PASTA_FINAL):
    # cria a pasta da vez e seus diretórios intermediários; exist_ok=True evita erro se ela já existir.
    os.makedirs(pasta, exist_ok=True)


# BAIXAR DATASET GSM8K
# baixa e organiza as questões originais, sem traduzir ou selecionar exemplos.
def baixar_gsm8k():
    print("Baixando GSM8K...")
    dataset = load_dataset("openai/gsm8k", "main") # carrega o dataset disponibilizado pela Hugging Face Hub, primeiro identifica o dataset e depois sua configuração, main é a principal
    dados = [] #lista vazia que vai armazenar os dados do dataset
    for split in ("train", "test"): # percorre as divisões
        for i, item in enumerate(dataset[split]): # percorre cada item do dataset, enumerate retorna o índice e o item
            dados.append({ #adiciona um elemento á lista
                # f-string cria um ID único dentro do dataset, como train_0 ou test_0.
                "id": f"{split}_{i}",
                # guarda a divisão original para separar os conjuntos posteriormente.
                "split": split,
                # copia o enunciado em inglês sem modificações.
                "question": item["question"],
                # copia a resolução e o gabarito originais.
                "answer": item["answer"]
            })
    # len conta quantos registros foram adicionados à lista.
    print(f"Total: {len(dados)}")
    # devolve a lista completa para quem chamou a função.
    return dados


# SALVAR ORIGINAL
# centraliza a gravação de JSON; sobrescreve diretamente o arquivo, sem gravação atômica.
def salvar_json_seguro(caminho, dados):
    # dirname extrai a pasta do caminho do arquivo; makedirs cria essa pasta e as intermediárias se necessário; exist_ok=True aceita pasta existente.
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    with open(caminho, "w", encoding="utf-8") as arquivo: # Abre e gerencia o fechamento do arquivo, o w é o modo de escrita, depois o utf-8 é o suporte a caracteres acentuados
        json.dump(dados, arquivo, ensure_ascii=False, indent=2) #grava os dados em json, ensure_ascii=False preserva os caracteres originais, indent=2 organiza visualmente o json


# salva os dados originais no caminho definido anteriormente.
def salvar_original(dados):
    salvar_json_seguro(ARQ_ORIGINAL, dados)


def carregar_original():
    # procura primeiro o arquivo atual e depois os caminhos antigos.
    for caminho in [ARQ_ORIGINAL] + ORIGINAIS_ANTIGOS:
        if not os.path.isfile(caminho): # verifica se o orquivo existe
            # pula o caminho inexistente e passa para o próximo.
            continue
        # abre para leitura (r), usando UTF-8; with fecha o arquivo automaticamente.
        with open(caminho, "r", encoding="utf-8") as arquivo:
            # json.load converte o conteúdo JSON em objetos Python.
            conteudo = json.load(arquivo)
        # isinstance verifica se o conteúdo é um dicionário.
        if isinstance(conteudo, dict):
            # get procura a lista em problemas ou, se a chave não existir, em dados.
            conteudo = conteudo.get("problemas", conteudo.get("dados"))
        # se o conteúdo recuperado não for uma lista, interrompo com erro de estrutura.
        if not isinstance(conteudo, list):
            raise ValueError(f"Estrutura inesperada no original: {caminho}")
        # lista que receberá os registros padronizados.
        dados = []
        for registro in conteudo:
            # verifica se o registro usa os nomes originais dos campos.
            if "question" in registro and "answer" in registro:
                # compreensão de dicionário: copia somente os quatro campos necessários.
                dados.append({k: registro[k] for k in ("id", "split", "question", "answer")})
            # aceita também arquivos antigos que usam os sufixos _en.
            elif "question_en" in registro and "answer_en" in registro:
                dados.append({
                    "id": registro["id"], "split": registro["split"],
                    "question": registro["question_en"], "answer": registro["answer_en"]
                })
            else:
                # raise interrompe a função quando os campos não são reconhecidos.
                raise ValueError(f"Campos desconhecidos no original: {caminho}")
        print(f"Usando dataset original já existente: {caminho}")
        # retorna imediatamente os dados encontrados, evitando novo download.
        return dados
    # se nenhum caminho existir, baixa o dataset.
    dados = baixar_gsm8k()
    # guarda a versão original para reutilizar nas próximas execuções.
    salvar_original(dados)
    return dados


# CARREGAR PROGRESSO
def carregar_progresso():
    """Recupera o progresso do Argos, inclusive do caminho usado anteriormente."""
    # dicionário indexado pelo ID para localizar traduções diretamente.
    por_id = {}
    # carrega o progresso antigo primeiro; o atual tem prioridade em IDs repetidos.
    for caminho in PROGRESSOS_ANTIGOS + [ARQ_PROGRESSO]:
        if not os.path.isfile(caminho):
            continue
        with open(caminho, "r", encoding="utf-8") as arquivo:
            registros = json.load(arquivo)
        if isinstance(registros, dict):
            # get recupera a lista problemas ou usa uma lista vazia se a chave não existir.
            registros = registros.get("problemas", [])
        if not isinstance(registros, list):
            raise ValueError(f"Progresso inválido: {caminho}")
        for registro in registros:
            # aceita somente dicionários com ID não vazio.
            if isinstance(registro, dict) and registro.get("id"):
                # associa cada ID ao registro; um ID repetido substitui o anterior.
                por_id[registro["id"]] = registro
    return por_id


# SALVAR PROGRESSO
# grava as traduções já realizadas no arquivo de progresso.
def salvar_progresso(registros):
    salvar_json_seguro(ARQ_PROGRESSO, registros)


# CONFIGURAÇÃO DO TRADUTOR ARGOS
def configurar_tradutor():
    """Reutiliza o modelo inglês -> português já instalado no Argos."""
    # consulta os idiomas dos modelos instalados localmente.
    idiomas = translate.get_installed_languages()
    ingles = next((i for i in idiomas if i.code == "en"), None) #procura o primeiro idioma cujo código seja en, se não encontrar retorna None
    # procura o idioma português (pt); None indica que não foi encontrado.
    portugues = next((i for i in idiomas if i.code == "pt"), None)
    tradutor = ingles.get_translation(portugues) if ingles and portugues else None #solicita ao Argos um tradutor do inglês para o português
    if tradutor is None:
        print("Modelo en -> pt não instalado; baixando somente o modelo necessário...")
        # atualiza pela internet o índice de pacotes de tradução disponíveis.
        package.update_package_index()
        # next seleciona o primeiro pacote que atende ao filtro, ou None.
        candidato = next(
            # get_available_packages lista os pacotes disponíveis para instalação.
            (p for p in package.get_available_packages()
             # filtra a direção inglês para português, sem baixar outros modelos.
             if p.from_code == "en" and p.to_code == "pt"), None
        )
        if candidato is None:
            raise RuntimeError("Modelo Argos en -> pt não encontrado.")
        # download baixa o pacote; install_from_path instala o arquivo baixado.
        package.install_from_path(candidato.download())
        # consulta novamente os idiomas após instalar o modelo.
        idiomas = translate.get_installed_languages()
        ingles = next((i for i in idiomas if i.code == "en"), None)
        portugues = next((i for i in idiomas if i.code == "pt"), None)
        tradutor = ingles.get_translation(portugues) if ingles and portugues else None
    if tradutor is None:
        raise RuntimeError("Não foi possível carregar o tradutor en -> pt.")
    # devolve o tradutor pronto para ser reutilizado.
    return tradutor


# PRESERVAR NÚMEROS E MARCADORES MATEMÁTICOS

# compile prepara a regex; reconhece cálculos entre << >> e gabaritos #### número; re.S inclui quebras de linha.
PADRAO_MARCADOR = re.compile(r"<<.*?>>|####\s*[-+]?\d[\d.,]*", re.S)
# Protege apenas os algarismos e seus separadores decimais. Sinais, frações,
# Sinais, frações, porcentagens e ordinais ficam fora do token:
# a comparação não garante que esses símbolos sejam preservados.
# reconhece sequências de algarismos com pontos ou vírgulas entre eles.
PADRAO_NUMERO = re.compile(r"\d+(?:[.,]\d+)*")
# captura o número com sinal opcional após #### no final do texto.
PADRAO_GABARITO = re.compile(r"####\s*([-+]?\d[\d.,]*)\s*$")


def numeros(texto):
    """Obtém todos os valores escritos com algarismos, na ordem original."""
    # sub remove os marcadores da análise; findall retorna os números restantes em ordem.
    return PADRAO_NUMERO.findall(PADRAO_MARCADOR.sub("", texto))


# extrai a resposta final sem modificar sua representação original.
def gabarito(texto):
    # search procura o padrão do gabarito no texto.
    encontrado = PADRAO_GABARITO.search(texto)
    if not encontrado:
        raise ValueError("Gabarito ausente: esperado '#### número'.")
    # group(1) devolve apenas o número capturado, como string.
    return encontrado.group(1)


# traduz o texto mantendo os espaços das extremidades.
def traduzir_livre(texto, tradutor):
    # strip remove espaços das extremidades; se não sobrar texto, não preciso traduzir.
    if not texto.strip():
        return texto
    # lstrip remove espaços iniciais; a diferença de tamanhos indica quantos devo guardar.
    inicio = texto[:len(texto) - len(texto.lstrip())]
    # rstrip remove espaços finais; o fatiamento recupera esses espaços do original.
    fim = texto[len(texto.rstrip()):]
    # envia ao Argos somente o texto sem espaços externos.
    resultado = tradutor.translate(texto.strip())
    # rejeita resultados que não sejam texto ou que estejam vazios.
    if not isinstance(resultado, str) or not resultado.strip():
        raise ValueError("O Argos retornou uma tradução vazia.")
    # recoloca os espaços originais ao redor da tradução.
    return inicio + resultado.strip() + fim


def traduzir_bloco_sem_numeros(texto, tradutor):
    """Traduz sem aceitar algarismos novos; reduz os trechos quando necessário."""
    if not texto.strip():
        return texto

    # Tradução integral preserva melhor o contexto e tem prioridade.
    tentativa = traduzir_livre(texto, tradutor)
    # search verifica se o tradutor introduziu algum algarismo.
    if not PADRAO_NUMERO.search(tentativa):
        return tentativa

    # O Argos pode criar algarismos (ex.: 'first' -> '1º'). Traduz frases
    # menores; quando necessário, grupos de palavras, sem inventar valores.
    # split divide após pontuação seguida de espaço; lookahead e lookbehind não removem a pontuação.
    pedacos = re.split(r"(?<=[.!?;:])(?=\s)|(?<=,)(?=\s)", texto)
    if len(pedacos) == 1:
        # findall separa palavras e espaços, mantendo os espaços para reconstrução.
        pedacos = re.findall(r"\S+\s*|\s+", texto)
        # limito os grupos a cinco fragmentos para tentar traduzir trechos menores.
        tamanho = 5
        # join reúne os fragmentos de cada grupo sem acrescentar separadores.
        pedacos = ["".join(pedacos[i:i + tamanho])
                   # range avança de cinco em cinco até o final da lista.
                   for i in range(0, len(pedacos), tamanho)]

    # lista que guarda os pedaços traduzidos ou preservados.
    saida = []
    for bloco in pedacos:
        if not bloco.strip():
            # mantém os espaços sem enviá-los ao tradutor.
            saida.append(bloco)
            continue
        versao = traduzir_livre(bloco, tradutor)
        if not PADRAO_NUMERO.search(versao):
            # aceita o bloco se não foram introduzidos algarismos.
            saida.append(versao)
            continue
        # Última tentativa: palavras individuais. Se ainda houver algarismos
        # introduzidos pelo tradutor, conserva somente aquela palavra original.
        # se o bloco falhar, tenta cada palavra separadamente.
        for palavra in re.findall(r"\S+\s*|\s+", bloco):
            if not palavra.strip():
                saida.append(palavra)
                continue
            alternativa = traduzir_livre(palavra, tradutor)
            # usa a tradução somente se ela não introduzir algarismos; senão mantém a palavra original.
            saida.append(alternativa if not PADRAO_NUMERO.search(alternativa)
                         else palavra)

    # reúne todos os pedaços na ordem original.
    resultado = "".join(saida)
    # confere novamente se a reconstrução introduziu algarismos.
    if PADRAO_NUMERO.search(resultado):
        raise ValueError("O Argos introduziu algarismos em um trecho sem números.")
    return resultado


def juntar_sem_fundir_numeros(fragmentos):
    """Evita que números vizinhos se fundam ao recompor trechos traduzidos.

    Exemplo: '12' + '. ' + '5' pode virar '12.5' quando o Argos
    elimina um espaço. A reconstrução testa os limites sem mexer nos dígitos.
    """
    # começo com uma string vazia para reconstruir o texto.
    resultado = ""
    for fragmento in fragmentos:
        if not fragmento:
            continue
        # testa a concatenação antes de aceitar o fragmento.
        candidato = resultado + fragmento
        # Se a junção fundir dois números (inclusive 1. + 5 -> 1.5),
        # insere um separador entre os fragmentos.
        # compara os números da junção com os números dos fragmentos separados.
        if resultado and numeros(candidato) != (
            numeros(resultado) + numeros(fragmento)
        ):
            # insere um espaço para tentar impedir a fusão de números vizinhos.
            candidato = resultado + " " + fragmento
        # atualiza o texto reconstruído com o candidato.
        resultado = candidato
    return resultado


def traduzir_com_numeros_protegidos(texto, tradutor):
    """Traduz somente trechos sem algarismos e recompõe sem fundir números."""
    # guarda alternadamente trechos traduzidos e números originais.
    fragmentos = []
    # marca a posição a partir da qual ainda preciso processar o texto.
    anterior = 0
    # finditer encontra cada número e fornece suas posições no texto.
    for encontrado in PADRAO_NUMERO.finditer(texto):
        # start indica onde começa o número; o fatiamento pega o texto anterior a ele.
        trecho = texto[anterior:encontrado.start()]
        if trecho:
            # traduz apenas o trecho que não contém algarismos.
            fragmentos.append(traduzir_bloco_sem_numeros(trecho, tradutor))
        # group(0) copia o número completo exatamente como estava.
        fragmentos.append(encontrado.group(0))
        # end indica a posição logo após o número; avanço até ela.
        anterior = encontrado.end()
    # recupera o texto que sobrou depois do último número.
    restante = texto[anterior:]
    if restante:
        fragmentos.append(traduzir_bloco_sem_numeros(restante, tradutor))
    # reconstrói o texto tentando evitar a fusão de números.
    resultado = juntar_sem_fundir_numeros(fragmentos)
    # compara as listas de números, incluindo ordem e repetições.
    if numeros(texto) != numeros(resultado):
        raise ValueError(
            # !r mostra a representação do valor para facilitar a identificação do erro.
            f"Números diferentes: original={numeros(texto)!r} | "
            f"tradução={numeros(resultado)!r} | "
            # [:180] limita o trecho exibido no diagnóstico a 180 caracteres.
            f"trecho={texto[:180]!r} | saída={resultado[:180]!r}"
        )
    return resultado



def traduzir_blindado(texto, tradutor):
    """Último recurso: nunca deixa o tradutor tocar nos algarismos.

    Cada sequência numérica é copiada literalmente do original. Os textos
    entre números são traduzidos separadamente. Se o Argos introduzir um
    algarismo em um desses textos, mantém SOMENTE o trecho original.
    Se a recomposição alterar a leitura numérica, mantém a linha original.
    Isso evita corrupção de dados, mas pode deixar trechos em inglês.
    """
    if not texto.strip():
        return texto

    # lista para reconstruir a linha sem modificar os números.
    partes = []
    # posição inicial do trecho ainda não processado.
    posicao = 0
    for achado in PADRAO_NUMERO.finditer(texto):
        texto_livre = texto[posicao:achado.start()]
        if texto_livre:
            try:
                # tenta traduzir o texto entre os números.
                traducao = traduzir_livre(texto_livre, tradutor)
                if PADRAO_NUMERO.search(traducao):
                    # se aparecer um algarismo novo, mantém o trecho em inglês.
                    traducao = texto_livre
            except Exception:
                # se a tradução lançar uma exceção, também preserva o trecho original.
                traducao = texto_livre
            partes.append(traducao)
        partes.append(achado.group(0))  # número: cópia literal
        # avança para depois do número encontrado.
        posicao = achado.end()

    # recupera o texto após o último número.
    texto_livre = texto[posicao:]
    if texto_livre:
        try:
            traducao = traduzir_livre(texto_livre, tradutor)
            if PADRAO_NUMERO.search(traducao):
                traducao = texto_livre
        except Exception:
            traducao = texto_livre
        partes.append(traducao)

    # junta os fragmentos tentando manter os números separados.
    resultado = juntar_sem_fundir_numeros(partes)
    # Falha fechada: nunca aceita uma linha com números modificados.
    if numeros(resultado) != numeros(texto):
        # se a sequência numérica mudar, devolve o texto original inteiro.
        return texto
    return resultado



def traduzir_por_partes(texto, tradutor):
    """Divide frases preservando os algarismos originais em cada trecho."""
    # divide o texto em partes menores sem retirar a pontuação.
    pedacos = re.split(r"(?<=[.!?;:])(?=\s)|(?<=,)(?=\s)", texto)
    saida = []
    for pedaco in pedacos:
        if not pedaco.strip():
            saida.append(pedaco)
        else:
            # aplica a proteção numérica separadamente em cada parte.
            saida.append(traduzir_com_numeros_protegidos(pedaco, tradutor))
    # reúne as partes e evita fusão de números nas junções.
    resultado = juntar_sem_fundir_numeros(saida)
    if numeros(texto) != numeros(resultado):
        raise ValueError(
            f"Diferença após divisão: original={numeros(texto)!r} | "
            f"tradução={numeros(resultado)!r}"
        )
    return resultado


# coordena os modos de tradução; normal é o modo padrão.
def traduzir(texto, tradutor, modo="normal"):
    """Traduz preservando os números, marcadores e o gabarito original."""
    # separa os trechos textuais dos marcadores que não devem ser traduzidos.
    partes = PADRAO_MARCADOR.split(texto)
    # guarda os marcadores originais na ordem em que aparecem.
    marcadores = PADRAO_MARCADOR.findall(texto)
    saida = []
    # enumerate fornece a posição e o trecho para recolocar cada marcador.
    for indice, parte in enumerate(partes):
        if parte:
            # splitlines separa as linhas; keepends=True mantém suas quebras.
            for linha in parte.splitlines(keepends=True):
                # retira apenas os caracteres de quebra de linha do final.
                conteudo = linha.rstrip("\r\n")
                # guarda a quebra retirada para recolocá-la depois.
                quebra = linha[len(conteudo):]
                if not conteudo.strip():
                    # preserva linhas vazias sem traduzir.
                    saida.append(linha)
                    continue
                if modo == "blindado":
                    # último recurso: aceita manter texto em inglês para preservar os números.
                    tentativa = traduzir_blindado(conteudo, tradutor)
                elif modo == "partes":
                    # traduz segmentos menores com proteção numérica.
                    tentativa = traduzir_por_partes(conteudo, tradutor)
                elif modo == "protegido":
                    # separa os números e traduz apenas o texto ao redor deles.
                    tentativa = traduzir_com_numeros_protegidos(conteudo, tradutor)
                else:
                    # tenta traduzir a linha inteira para preservar melhor o contexto.
                    tentativa = traduzir_livre(conteudo, tradutor)
                    # se a sequência de números mudar, tenta a tradução protegida.
                    if numeros(conteudo) != numeros(tentativa):
                        tentativa = traduzir_com_numeros_protegidos(conteudo, tradutor)
                # rejeita a linha se os números ainda estiverem diferentes.
                if numeros(conteudo) != numeros(tentativa):
                    raise ValueError(
                        f"Números diferentes: original={numeros(conteudo)!r} | "
                        f"tradução={numeros(tentativa)!r}"
                    )
                # guarda a tradução com a quebra de linha original.
                saida.append(tentativa + quebra)
        if indice < len(marcadores):
            # reinsere o marcador original sem enviá-lo ao tradutor.
            saida.append(marcadores[indice])
    # join reconstrói o texto completo na ordem dos fragmentos.
    resultado = "".join(saida)
    # confere os números novamente após juntar todas as linhas.
    if numeros(texto) != numeros(resultado):
        raise ValueError(
            f"Números diferentes no texto completo: "
            f"original={numeros(texto)!r} | tradução={numeros(resultado)!r}"
        )
    # compara os marcadores matemáticos literalmente e na mesma ordem.
    if PADRAO_MARCADOR.findall(texto) != PADRAO_MARCADOR.findall(resultado):
        raise ValueError("A tradução alterou marcadores matemáticos.")
    return resultado


def montar_registro(item, tradutor, modo="normal"):
    """Mantém exatamente os seis campos definidos para cada problema."""
    registro = {
        # mantém o identificador original.
        "id": item["id"],
        # mantém a divisão train ou test.
        "split": item["split"],
        # preserva o enunciado original para conferência.
        "question_en": item["question"],
        # traduz somente a versão destinada ao português.
        "question_pt": traduzir(item["question"], tradutor, modo),
        # preserva a resolução original e seu gabarito.
        "answer_en": item["answer"],
        # traduz a resolução para preparar exemplos, mantendo os marcadores.
        "answer_pt": traduzir(item["answer"], tradutor, modo),
    }
    # só aceita o registro se passar pelos critérios automáticos.
    if not registro_valido(registro, item):
        raise ValueError("Tradução não passou na validação.")
    return registro


def registro_valido(registro, item):
    """Verifica estrutura e números, sem prometer equivalência semântica."""
    # rejeita registros que não sejam dicionários, inclusive None.
    if not isinstance(registro, dict):
        return False
    # confere se ID e divisão correspondem à questão original.
    if registro.get("id") != item["id"] or registro.get("split") != item["split"]:
        return False
    # confere se o enunciado em inglês permaneceu idêntico.
    if registro.get("question_en") != item["question"]:
        return False
    # confere se a resolução em inglês permaneceu idêntica.
    if registro.get("answer_en") != item["answer"]:
        return False
    # verifica se o enunciado traduzido é uma string não vazia.
    if not isinstance(registro.get("question_pt"), str) or not registro["question_pt"].strip():
        return False
    # verifica se a resolução traduzida é uma string não vazia.
    if not isinstance(registro.get("answer_pt"), str) or not registro["answer_pt"].strip():
        return False
    try:
        return (
            # compara a sequência numérica dos enunciados.
            numeros(item["question"]) == numeros(registro["question_pt"])
            # compara a sequência numérica das resoluções.
            and numeros(item["answer"]) == numeros(registro["answer_pt"])
            # confere os marcadores matemáticos da resolução.
            and PADRAO_MARCADOR.findall(item["answer"]) == PADRAO_MARCADOR.findall(registro["answer_pt"])
            # confere se o gabarito foi preservado literalmente.
            and gabarito(item["answer"]) == gabarito(registro["answer_pt"])
        )
    # se a extração do gabarito falhar, considera o registro inválido.
    except ValueError:
        return False


# TRADUÇÃO


# coordena a tradução completa, a recuperação do progresso e as novas tentativas.
def traduzir_dataset(dados, tradutor):
    # recupera os registros já salvos para evitar retrabalho.
    progresso = carregar_progresso()
    print(f"Registros Argos recuperados: {len(progresso)}")
    # lista de questões que falharam na primeira tentativa.
    pendentes = []
    # lista de questões recuperadas pelo modo blindado nesta execução.
    revisao_humana = []
    # quantidade de questões originais que preciso processar.
    total = len(dados)
    validos = 0  # Contador incremental: evita revalidar milhares de questões a cada atualização.
    alterado = False  # Só grava o progresso se alguma tradução realmente mudou.

    try:
        # PRIMEIRA PASSAGEM: reaproveita traduções válidas já salvas.
        # enumera as questões a partir de 1 para mostrar o progresso no terminal.
        for indice, item in enumerate(dados, 1):
            # get procura a tradução pelo ID; se não existir, retorna None.
            anterior = progresso.get(item["id"])
            # reutiliza somente traduções que ainda passam na validação.
            if registro_valido(anterior, item):
                validos += 1
            else:
                print(f"[{indice}/{total}] Traduzindo {item['id']}")
                try:
                    # O Argos só é carregado quando realmente existe questão para traduzir.
                    if tradutor is None:
                        print("Preparando o tradutor Argos...")
                        tradutor = configurar_tradutor()
                    # traduz a questão e guarda o registro validado pelo ID.
                    progresso[item["id"]] = montar_registro(item, tradutor)
                    validos += 1
                    # marca que há alterações ainda não salvas.
                    alterado = True
                except Exception as erro:
                    # guarda a questão para tentar novamente depois, sem interromper as demais.
                    pendentes.append(item)
                    print(f"  ATENÇÃO: {item['id']} pendente: {erro}")
            # o resto da divisão por 500 é zero a cada 500 questões; também salvo no final.
            if indice % 500 == 0 or indice == total:
                # Evita regravar o JSON inteiro a cada questão; salva a cada 500.
                if alterado:
                    # values recupera os registros do dicionário; list converte para lista antes de gravar.
                    salvar_progresso(list(progresso.values()))
                    # reinicia o indicador porque o progresso já foi salvo.
                    alterado = False
                print(f"Processados: {indice}/{total} | válidos: "
                      f"{validos} | pendentes: {len(pendentes)}")

        # REVISÃO FINAL DAS PENDENTES
        # Tenta os modos protegido, por partes e blindado, nessa ordem.
        if pendentes:
            print(f"\nRevisando {len(pendentes)} questões pendentes...")
        for indice, item in enumerate(pendentes, 1):
            # pula a questão se ela já tiver um registro válido.
            if registro_valido(progresso.get(item["id"]), item):
                continue
            print(f"[Revisão {indice}/{len(pendentes)}] {item['id']}")
            # tenta os três modos alternativos na ordem, deixando o blindado por último.
            for modo in ("protegido", "partes", "blindado"):
                try:
                    # monta e valida o registro usando o modo atual.
                    registro = montar_registro(item, tradutor, modo)
                    progresso[item["id"]] = registro
                    alterado = True
                    print(f"  Recuperada com método: {modo}")
                    # se precisou do modo blindado, sinaliza a necessidade de revisão humana.
                    if modo == "blindado":
                        revisao_humana.append({
                            "id": item["id"],
                            "motivo": "Tradução blindada: conferir trechos mantidos em inglês e sentido matemático.",
                            "question_en": item["question"],
                            "question_pt": registro["question_pt"],
                            "answer_en": item["answer"],
                            "answer_pt": registro["answer_pt"]
                        })
                    # break encerra as tentativas assim que um modo funciona.
                    break
                except Exception as erro:
                    print(f"  Tentativa '{modo}' falhou: {erro}")
                    if modo == "blindado":
                        # mostra até 220 caracteres da questão original para ajudar na revisão.
                        print(f"  Questão original: {item['question'][:220]!r}")
            # na revisão, salva a cada 50 pendências processadas se houve mudanças.
            if indice % 50 == 0 and alterado:
                salvar_progresso(list(progresso.values()))
                alterado = False
    finally:
        # Salva inclusive quando a execução é interrompida com Ctrl+C,
        # mas somente se houver traduções novas; preserva o progresso existente.
        if alterado:
            salvar_progresso(list(progresso.values()))

    # Informa a necessidade de revisão no terminal, sem criar outro arquivo.
    if revisao_humana:
        print(f"\nATENÇÃO: {len(revisao_humana)} questões exigem revisão humana:")
        for registro in revisao_humana:
            print(f"  - {registro['id']}: {registro['motivo']}")

    # lista os IDs que ainda não passaram na validação automática.
    faltantes = [item["id"] for item in dados
                if not registro_valido(progresso.get(item["id"]), item)]
    if faltantes:
        print(f"\nATENÇÃO: {len(faltantes)} questões ainda pendentes.")
        print("IDs para revisão manual:", ", ".join(faltantes))
        print("O JSON final existente NÃO será substituído por um dataset incompleto.")
        # None indica que não há um conjunto completo válido para atualizar o JSON final.
        return None
    # retorna os registros na mesma ordem das questões originais.
    return [progresso[item["id"]] for item in dados]


# JSON FINAL


# organiza os metadados e atualiza o arquivo final já existente.
def gerar_json_final(traduzidos):
    resultado = {
        "dataset_info": {
            # nome atribuído à versão traduzida.
            "nome": "GSM8K PT-BR",
            # now obtém a data local; strftime formata ano, mês, dia, hora, minuto e segundo.
            "data_criacao": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            # registra a quantidade de questões traduzidas.
            "total": len(traduzidos)
        },
        # guarda a lista completa de problemas.
        "problemas": traduzidos
    }

    # Esta função só é chamada se traduzir_dataset retornar todas as questões válidas.
    # Só atualiza o JSON final existente após todas as questões estarem válidas.
    # Não cria backups, arquivos temporários nem um novo JSON final.
    # verifica se o arquivo final já existe; esta versão não cria um novo.
    if not os.path.isfile(ARQ_FINAL):
        print(f"ATENÇÃO: JSON final não encontrado: {ARQ_FINAL}")
        print("Nenhum JSON final será criado. Verifique o caminho existente.")
        return
    # sobrescreve o arquivo final com os registros validados.
    salvar_json_seguro(ARQ_FINAL, resultado)

    # Confirma que o JSON final foi gravado corretamente antes de remover backups.
    with open(ARQ_FINAL, "r", encoding="utf-8") as arquivo:
        # reabre e interpreta o JSON para conferir se a gravação pode ser lida.
        conferido = json.load(arquivo)
    # confere o tipo do objeto, a lista de problemas e a quantidade esperada.
    if (not isinstance(conferido, dict)
            or not isinstance(conferido.get("problemas"), list)
            or len(conferido["problemas"]) != len(traduzidos)):
        raise ValueError("JSON final não passou na conferência; backup preservado.")

    # Procura backups antigos nas subpastas do GSM8K, não apenas em dois caminhos.
    # Só remove .bak dos três nomes permitidos após conferir a estrutura do JSON correspondente.
    # set com os nomes dos três arquivos cujos backups podem ser removidos.
    nomes_permitidos = {
        # basename extrai somente o nome do arquivo, sem o caminho das pastas.
        os.path.basename(ARQ_ORIGINAL),
        os.path.basename(ARQ_PROGRESSO),
        os.path.basename(ARQ_FINAL),
    }
    # contador de backups excluídos.
    removidos = 0
    # walk percorre a pasta base e suas subpastas; _ ignora a lista de diretórios.
    for pasta_atual, _, arquivos in os.walk(PASTA_BASE):
        for nome in arquivos:
            # endswith verifica se o nome termina em .json.bak.
            if not nome.endswith(".json.bak"):
                continue
            nome_json = nome[:-4]  # retira somente o sufixo .bak
            if nome_json not in nomes_permitidos:
                continue  # nunca apaga backups de outros arquivos
            # monta o caminho completo do backup.
            backup = os.path.join(pasta_atual, nome)
            # monta o caminho do JSON correspondente ao backup.
            principal = os.path.join(pasta_atual, nome_json)
            try:
                # Nunca apaga o backup se o JSON correspondente estiver ausente
                # ou inválido. Confere a estrutura, não apenas a sintaxe.
                with open(principal, "r", encoding="utf-8") as arquivo:
                    # carrega o JSON principal para verificar se é legível.
                    conteudo = json.load(arquivo)
                # aplica uma conferência específica ao arquivo final.
                if nome_json == os.path.basename(ARQ_FINAL):
                    if not isinstance(conteudo, dict) or not isinstance(conteudo.get("problemas"), list) or len(conteudo["problemas"]) != len(traduzidos):
                        raise ValueError("JSON final incompleto")
                # aplica uma conferência de estrutura ao arquivo de progresso.
                elif nome_json == os.path.basename(ARQ_PROGRESSO):
                    if not isinstance(conteudo, list) and not (isinstance(conteudo, dict) and isinstance(conteudo.get("problemas"), list)):
                        raise ValueError("Estrutura de progresso inválida")
                # para o original, verifica apenas se é lista ou dicionário.
                elif not isinstance(conteudo, (list, dict)):
                    raise ValueError("Estrutura do original inválida")
                # remove o backup após as verificações; elas não garantem integridade semântica.
                os.remove(backup)
                # incrementa o contador de backups removidos.
                removidos += 1
                print(f"Backup removido: {backup}")
            # captura erros de arquivo, estrutura ou leitura JSON e preserva o backup.
            except (OSError, ValueError, json.JSONDecodeError) as erro:
                print(f"Backup preservado: {backup} ({erro})")
    print(f"Limpeza concluída: {removidos} backup(s) removido(s).")


# MAIN


# função principal que coordena as etapas do script.
def main():
    # repete o caractere = 60 vezes para organizar a saída no terminal.
    print("=" * 60)
    print("GSM8K PT-BR (Argos Translate)")
    print("=" * 60)

    # carrega o original existente ou baixa se necessário.
    dados = carregar_original()
    print(f"Total de questões originais: {len(dados)}")
    # Carregamento sob demanda: não ocupa memória com Argos quando tudo já está traduzido.
    # passa None para carregar o tradutor somente se houver questões a traduzir.
    traduzidos = traduzir_dataset(dados, None)
    # se ainda houver pendências, encerra sem atualizar o JSON final.
    if traduzidos is None:
        print("Tradução parcial salva em:", ARQ_PROGRESSO)
        return
    # envia os registros validados para a função que atualiza o arquivo final.
    gerar_json_final(traduzidos)
    print("\nConcluído!")
    print(f"Total traduzido: {len(traduzidos)}")
    print(f"JSON final: {ARQ_FINAL}")
  


if __name__ == "__main__":
    main()
