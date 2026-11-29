"""Utilitários compartilhados """

# Uso JSON para ler e gravar dados estruturados.
import json
# Uso funções matemáticas para comparar valores numéricos.
import math
# Uso expressões regulares para reconhecer padrões nas respostas.
import re
# Uso relógio monotônico de alta resolução e pausas entre tentativas.
import time
# Uso Path para manipular caminhos.
from pathlib import Path

# Uso expressões regulares para reconhecer padrões nas respostas.
import requests
# Importo o monitor de recursos desenvolvido no projeto.
from codigo.monitor_ollama import MonitorOllama

# Defino o identificador do modelo local.
MODELO_OLLAMA = "llama3.2:3b"
# Defino a semente padrão da geração, distinta da seleção dos exemplos.
SEMENTE_OLLAMA = 42
# Defino o endereço HTTP do serviço local.
URL_OLLAMA = "http://localhost:11434/api/generate"
# Defino o caminho do conjunto preparado.
DATASET_GSM8K = Path("dados/gsm8k/final/gsm8k_ptbr.json")
# Defino o caminho do conjunto preparado.
DATASET_AQUA_RAT = Path("dados/aqua_rat/final/aqua_rat_ptbr_argos.json")
# Defino o caminho do conjunto preparado.
DATASET_CENSO = Path("dados/censo_escolar/final/censo_escolar_2025.json")


# Abro o arquivo em UTF-8 e converto o JSON em objetos Python.
def carregar_json(caminho):
    with open(caminho, "r", encoding="utf-8") as arquivo:
        return json.load(arquivo)


# Crio as pastas necessárias e salvo os dados com acentos e indentação.
def salvar_json(caminho, dados):
    caminho = Path(caminho)
    # Crio as pastas anteriores que faltam; não falho se já existirem.
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with caminho.open("w", encoding="utf-8") as arquivo:
        # Salvo caracteres Unicode diretamente e uso dois espaços de indentação.
        json.dump(dados, arquivo, ensure_ascii=False, indent=2)


# Aceito uma lista direta ou uma lista dentro de um dicionário com chaves conhecidas.
def carregar_registros(caminho):
    dados = carregar_json(caminho)
    if isinstance(dados, list):
        return dados
    if isinstance(dados, dict):
        for chave in ("problemas", "questoes", "questions"):
            if isinstance(dados.get(chave), list):
                return dados[chave]
    raise ValueError(f"Estrutura de questões não reconhecida: {caminho}")


# Retorno todos os registros se não houver filtro; caso contrário, seleciono o split solicitado.
def filtrar_split(registros, split=None):
    if split is None:
        return registros
    return [item for item in registros if item.get("split") == split]


# Carrego o GSM8K e aplico o filtro de split.
def carregar_gsm8k(split=None):
    return filtrar_split(carregar_registros(DATASET_GSM8K), split)


# Carrego o AQuA-RAT e aplico o filtro de split.
def carregar_aqua_rat(split=None):
    return filtrar_split(carregar_registros(DATASET_AQUA_RAT), split)


# Carrego o Censo e rejeito filtros de split, pois ele não possui essa divisão.
def carregar_censo(split=None):
    registros = carregar_registros(DATASET_CENSO)
    if split is not None:
        raise ValueError("O Censo Escolar não possui splits definidos no JSON atual.")
    return registros


# Organizo cinco alternativas A–E e verifico se os prefixos correspondem à ordem esperada.
def formatar_alternativas(alternativas):
    """Aceita dict A-E ou lista de cinco textos, com ou sem prefixo A)."""
    if isinstance(alternativas, list):
        if len(alternativas) != 5:
            raise ValueError("AQuA-RAT precisa de exatamente cinco alternativas.")
        convertidas = {}
        # Associo cada posição da lista à letra correspondente.
        for letra, texto in zip("ABCDE", alternativas):
            texto = str(texto).strip()
            # Reconheço um prefixo de alternativa no início do texto.
            prefixo = re.match(r"^\s*([A-E])\s*[).:\-]\s*(.+)$", texto, re.I | re.S)
            if prefixo:
                # Converto a letra capturada para maiúscula.
                letra_encontrada = prefixo.group(1).upper()
                if letra_encontrada != letra:
                    raise ValueError(
                        f"Alternativa fora de ordem: esperado {letra}, "
                        f"recebido {letra_encontrada}."
                    )
                texto = prefixo.group(2).strip()
            convertidas[letra] = texto
        alternativas = convertidas
    if not isinstance(alternativas, dict):
        raise ValueError("Alternativas devem ser uma lista ou dicionário.")
    alternativas = {str(chave).upper(): valor for chave, valor in alternativas.items()}
    linhas = []
    for letra in "ABCDE":
        valor = alternativas.get(letra)
        if valor is None or not str(valor).strip():
            raise ValueError(f"Alternativa {letra} ausente.")
        # Acrescento a alternativa formatada à lista.
        linhas.append(f"{letra}) {str(valor).strip()}")
    return "\n".join(linhas)


# Recupero somente o enunciado, priorizando o português.
def montar_questao_gsm8k(problema):
    enunciado = str(
        problema.get("question_pt")
        or problema.get("problema")
        or problema.get("question")
        or ""
    ).strip()
    if not enunciado:
        raise ValueError("GSM8K sem enunciado.")
    return enunciado


# Combino o enunciado e as cinco alternativas, sem acrescentar o gabarito.
def montar_questao_aqua_rat(problema):
    enunciado = str(
        problema.get("question_pt")
        or problema.get("pergunta")
        or problema.get("question")
        or ""
    ).strip()
    alternativas = (
        problema.get("options_pt")
        or problema.get("alternativas")
        or problema.get("options")
    )
    if not enunciado or alternativas is None:
        raise ValueError("AQuA-RAT sem enunciado ou alternativas.")
    return f"{enunciado}\n\nAlternativas:\n{formatar_alternativas(alternativas)}"


# Combino a pergunta e o contexto externo; não leio resposta_esperada.
def montar_questao_censo(questao, contexto=None):
    """Recebe contexto calculado externamente; nunca utiliza resposta_esperada."""
    enunciado = str(questao.get("pergunta") or questao.get("enunciado") or "").strip()
    if not enunciado:
        raise ValueError("Censo Escolar sem pergunta.")
    if contexto is None:
        contexto = questao.get("contexto")
    contexto = str(contexto or "").strip()
    if not contexto:
        raise ValueError(
            f"Questão {questao.get('id', '?')} sem contexto dos microdados. "
            "Prepare a consulta antes de executar."
        )
    return f"Dados do Censo Escolar 2025:\n{contexto}\n\nPergunta:\n{enunciado}"


# Procuro a última declaração explícita de alternativa ou uma letra isolada na última linha.
def extrair_letra_resposta(texto):
    """Extrai apenas letras A-E em declaracoes explicitas ou linha isolada.

    Aceita 'Resposta: a', 'a)' e 'Alternativa: A'.
    Rejeita 'A resposta e a mais simples' e outras frases com artigo.
    """
    if not texto:
        return ""
    texto = str(texto).strip()
    # Depois da letra so pontuacao ou fim de linha; nunca outra palavra.
    padrao = re.compile(
        r"(?im)\b(?:resposta(?:\s+final|\s+correta)?|alternativa(?:\s+correta)?|"
        r"op[cç][aã]o(?:\s+correta)?|answer|ans)\s*(?:(?:e|é|seria)\s+)?"
        r"[:=]?\s*\**\(?([A-E])\)?\**(?=\s*(?:$|[).,;!]))", re.I)
    # Reúno todas as declarações reconhecidas para usar a última.
    achados = list(padrao.finditer(texto))
    if achados:
        return achados[-1].group(1).upper()
    # "... é C) 12." : verbo "é" seguido de letra com parêntese de fechamento.
    # Exige o ")" para não confundir com o artigo "a" ("é a mais simples").
    conclusao = list(re.finditer(r"(?<![\w])[eé]\s+\(?([A-E])\)(?=\s|$)", texto))
    if conclusao:
        return conclusao[-1].group(1).upper()
    # Percorro as linhas de trás para frente até encontrar uma não vazia.
    ultima = next((l.strip() for l in reversed(texto.splitlines()) if l.strip()), "")
    m = re.fullmatch(r"(?:\*\*)?\(?([A-E])\)?[.)]?(?:\*\*)?", ultima, re.I)
    return m.group(1).upper() if m else ""

# Defino o padrão reutilizável de números inteiros e decimais.
NUMERO = r"-?(?:\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?)"


# Converto separadores decimais e de milhares para um formato aceito por float.
def normalizar_numero(texto):
    # Removo espaços antes de interpretar o número.
    valor = str(texto).strip().replace(" ", "")
    # Quando há dois separadores, considero o último como decimal.
    if "," in valor and "." in valor:
        valor = (
            valor.replace(".", "").replace(",", ".")
            if valor.rfind(",") > valor.rfind(".")
            else valor.replace(",", "")
        )
    # Interpreto a vírgula isolada como separador decimal.
    elif "," in valor:
        valor = valor.replace(",", ".")
    # Interpreto grupos de três dígitos separados por ponto como milhares.
    elif re.fullmatch(r"-?\d{1,3}(?:\.\d{3})+", valor):
        valor = valor.replace(".", "")
    return float(valor)


# Procuro o último marcador de resposta ou uma conclusão reconhecida, evitando expressões aritméticas.
def extrair_resposta_numerica(texto):
    """Recupera números finais declarados, inclusive 'Resposta: 72' do Few-shot.

    Não usa números soltos de cálculos intermediários como resposta final.
    """
    if not texto:
        return ""
    texto = str(texto).strip()
    # Localizo declarações de resposta e o marcador do GSM8K.
    marcadores = list(re.finditer(r"(?:\bresposta\s+final\b|\bresposta\b|####)\s*[:=\-]?\s*", texto, re.I))
    if not marcadores:
        linhas = [linha.strip() for linha in texto.splitlines() if linha.strip()]
        if not linhas:
            return ""
        ultima = " ".join(linhas[-2:])
        conclusao = re.search(
            rf"(?:portanto|assim|logo|resultado|total|pagou|ganhou|sobrou|restam|precisa de)"
            rf"[^\n]*?({NUMERO})\s*(?:\w+)?[.!]?\s*$", ultima, re.I)
        if not conclusao or re.search(r"[a-zA-Z]\s*[/+*^]\s*\d", ultima):
            return ""
        return conclusao.group(1)
    # Uso somente a primeira linha após o último marcador.
    trecho = (texto[marcadores[-1].end():].splitlines() or [""])[0].strip()
    # Retiro o símbolo monetário inicial.
    trecho = re.sub(r"^(?:R\$|US\$|\$)\s*", "", trecho, flags=re.I)
    numero = re.match(rf"({NUMERO})(?![\w/])", trecho)
    if not numero:
        return ""
    # Inspeciono o texto após o número para rejeitar operações.
    resto = trecho[numero.end():].lstrip()
    if re.match(r"[+*/^=]|-(?=\s*\d)|[xX]\s*(?:/|\d)", resto):
        return ""
    return numero.group(1)

# Recupero o número após #### ou o número no fim da resolução.
def extrair_gabarito_gsm8k(problema):
    resposta = str(
        problema.get("resposta")
        or problema.get("answer_en")
        or problema.get("answer")
        or problema.get("answer_pt")
        or ""
    )
    # Busco o número no formato esperado.
    encontrado = re.search(rf"####\s*({NUMERO})", resposta)
    if encontrado:
        return encontrado.group(1)
    # Busco o número no formato esperado.
    encontrado = re.search(rf"({NUMERO})\s*$", resposta)
    return encontrado.group(1) if encontrado else ""


# Valido se o gabarito é uma única letra de A a E.
def extrair_gabarito_aqua_rat(problema):
    letra = str(problema.get("correct") or problema.get("gabarito") or "").upper().strip()
    if len(letra) != 1 or letra not in "ABCDE":
        raise ValueError(f"Gabarito AQuA-RAT inválido: {letra!r}")
    return letra


# Recupero a resposta esperada usando os nomes de campos disponíveis.
def extrair_gabarito_censo(questao):
    return questao.get("resposta_esperada") or questao.get("gabarito") or questao.get("resposta") or ""


# Normalizo os valores e comparo números finitos com tolerância absoluta de 1e-9.
def comparar_numeros(a, b):
    try:
        # Converto ambos os valores antes de comparar.
        valor_a, valor_b = normalizar_numero(a), normalizar_numero(b)
        return (
            math.isfinite(valor_a)
            and math.isfinite(valor_b)
            and math.isclose(valor_a, valor_b, rel_tol=0, abs_tol=1e-9)
        )
    except (ValueError, TypeError, OverflowError):
        return False


# Tempos de espera do Ollama (segundos). Com stream=True o limite de leitura vale ENTRE um
# pedaço de texto e o seguinte, e não para a resposta inteira: uma geração longa que está
# avançando não estoura mais; só falha se o Ollama parar de responder de verdade.
TIMEOUT_CONEXAO_OLLAMA = 10
TIMEOUT_SEM_DADOS_OLLAMA = 420


# Leio os objetos JSON recebidos em streaming, junto os fragmentos e preservo os metadados finais.
def _ler_resposta_ollama(resposta):
    """Junta os pedaços (JSON por linha) da resposta em streaming num único dicionário,
    com os mesmos campos da resposta sem streaming (response, eval_count, done_reason...)."""
    partes = []
    final = None
    # Recebo uma linha de cada vez, sem esperar o texto completo.
    for linha in resposta.iter_lines():
        if not linha:
            continue
        # Converto a linha JSON em objeto Python.
        pedaco = json.loads(linha)
        if not isinstance(pedaco, dict):
            raise ValueError("O Ollama retornou um pedaço de resposta que não é um objeto.")
        if pedaco.get("error"):
            raise ValueError(f"Erro informado pelo Ollama: {pedaco['error']}")
        texto = pedaco.get("response", "")
        if texto is not None and not isinstance(texto, str):
            raise ValueError("O Ollama retornou um campo 'response' inválido.")
        # Acumulo o fragmento textual, usando vazio se necessário.
        partes.append(texto or "")
        # Guardo o objeto que sinaliza a conclusão da geração.
        if pedaco.get("done"):
            final = pedaco
    if final is None:
        raise ValueError("A resposta do Ollama terminou antes do pedaço final (done).")
    # Copio os metadados finais para não modificar o objeto original.
    dados = dict(final)
    # Uno os fragmentos sem inserir separadores extras.
    dados["response"] = "".join(partes)
    return dados


# Envio o prompt pela API local, monitoro recursos e tento novamente em caso de falha tratada.
def consultar_ollama(
    prompt,
    temperature=0.0,
    num_predict=512,
    retornar_metricas=False,
    num_ctx=8192,
    top_k=40,
    top_p=0.9,
    seed=SEMENTE_OLLAMA,
):
    """Consulta o Ollama até 3 vezes; falhas retornam metadados, não acerto/erro.

    Mantém retornar_metricas como quarto argumento para compatibilidade com
    chamadas posicionais antigas. O chamador decide como registrar a falha.
    """
    # Monto o corpo JSON da requisição com prompt e opções.
    payload = {
        "model": MODELO_OLLAMA,
        "prompt": prompt,
        "stream": True,
        "options": {
            "temperature": temperature,
            "num_predict": num_predict,
            "num_ctx": num_ctx,
            "top_k": top_k,
            "top_p": top_p,
            "seed": seed,
        },
    }

    ultimo_erro = None
    # Inicio a medição antes das tentativas, incluindo possíveis esperas.
    inicio_total = time.perf_counter()

    # Permito até três tentativas.
    for tentativa in range(1, 4):
        try:
            # Inicio o monitoramento durante esta tentativa.
            with MonitorOllama() as monitor:
                # Envio o JSON por HTTP POST e abro a resposta em streaming.
                with requests.post(
                    URL_OLLAMA, json=payload, stream=True,
                    timeout=(TIMEOUT_CONEXAO_OLLAMA, TIMEOUT_SEM_DADOS_OLLAMA),
                ) as resposta:
                    # Transformo códigos HTTP de erro em exceções.
                    resposta.raise_for_status()
                    # Reconstruo a resposta completa a partir dos fragmentos.
                    dados = _ler_resposta_ollama(resposta)

            texto = dados.get("response", "")
            if texto is None or not isinstance(texto, str):
                raise ValueError("O Ollama retornou um campo 'response' inválido.")

            # Calculo o tempo decorrido desde o início da primeira tentativa.
            duracao = time.perf_counter() - inicio_total
            # Escolho se devolvo um dicionário de métricas ou apenas o texto.
            if retornar_metricas:
                return {
                    "resposta": texto,
                    "tempo_total_segundos": duracao,
                    "total_duration_ns": dados.get("total_duration"),
                    "prompt_eval_count": dados.get("prompt_eval_count"),
                    "prompt_eval_duration_ns": dados.get("prompt_eval_duration"),
                    "eval_count": dados.get("eval_count"),
                    "eval_duration_ns": dados.get("eval_duration"),
                    "done_reason": dados.get("done_reason"),
                    "done": dados.get("done"),
                    "tentativas": tentativa,
                    "erro_detalhado": None,
                    **monitor.resultado(),
                }
            return texto

        except (requests.RequestException, ValueError) as erro:
            # Registro o tipo e a mensagem da exceção.
            ultimo_erro = f"{type(erro).__name__}: {erro}"
            if isinstance(erro, requests.HTTPError) and erro.response is not None:
                try:
                    detalhe_servidor = erro.response.text.strip()[:1000]
                except (requests.RequestException, RuntimeError):
                    detalhe_servidor = ""  # corpo já fechado (streaming)
                if detalhe_servidor:
                    ultimo_erro += f" | Resposta do Ollama: {detalhe_servidor}"

            print(f"Erro no Ollama (tentativa {tentativa}/3): {ultimo_erro}")
            if tentativa < 3:
                # Espero cinco segundos antes de tentar novamente.
                time.sleep(5)

    print("Falha técnica após 3 tentativas. A execução pode avançar para a próxima questão.")
    # Escolho se devolvo um dicionário de métricas ou apenas o texto.
    if retornar_metricas:
        return {
            "resposta": None,
            "tempo_total_segundos": time.perf_counter() - inicio_total,
            "total_duration_ns": None,
            "prompt_eval_count": None,
            "prompt_eval_duration_ns": None,
            "eval_count": None,
            "eval_duration_ns": None,
            "done_reason": None,
            "done": None,
            "tentativas": 3,
            "erro_detalhado": ultimo_erro,
            "cpu_ollama_percentual": None,
            "ram_ollama_pico_mib": None,
            "ram_ollama_media_mib": None,
            "amostras_monitoramento": 0,
        }
    # Sinalizo que não consegui obter uma resposta válida.
    return None
