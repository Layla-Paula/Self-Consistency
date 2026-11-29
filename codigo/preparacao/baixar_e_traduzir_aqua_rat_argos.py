"""AQuA-RAT 
"""
# argparse interpreta os argumentos passados pelo terminal; permite configurar a execução sem editar o código
import argparse
# Counter, da biblioteca padrão collections, conta ocorrências de elementos e permite comparar frequências
from collections import Counter

import json
# os permite operações com o sistema de arquivos e sincronização da escrita em disco
import os
# Path representa caminhos de arquivos como objetos; permite juntar pastas com /.
from pathlib import Path
# re identifica padrões em textos por expressões regulares.
import re
# tempfile cria arquivos temporários para não escrever diretamente sobre o arquivo definitivo.
import tempfile
# hashlib calcula assinaturas digitais dos textos para detectar alterações.
import hashlib
# time permite aguardar entre tentativas de tradução.
import time

from datetime import datetime


# PASTAS  

PASTA_AQUA_RAT = Path('dados/aqua_rat')
ARQUIVO_ORIGINAL = PASTA_AQUA_RAT / 'originais/aqua_rat_original.json'
ARQUIVO_TRADUCOES_EM_ANDAMENTO = PASTA_AQUA_RAT / 'traducoes/aqua_rat_em_processo.jsonl'
ARQUIVO_FINAL = PASTA_AQUA_RAT / 'final/aqua_rat_ptbr_argos.json'
# Histórico de erros de tradução, separado dos registros válidos.
ARQUIVO_FALHAS = PASTA_AQUA_RAT / 'traducoes/falhas_traducao.jsonl'
# Preservo as três divisões fornecidas pelo dataset
DIVISOES_DATASET = ('train', 'validation', 'test')
# Letras das cinco alternativas, na ordem original
LETRAS_ALTERNATIVAS = 'ABCDE'
# Define os dez campos e sua ordem no registro traduzido
ORDEM_CAMPOS = ('id','split','question_en','options_en','rationale_en','correct',
         'question_pt','options_pt','rationale_pt','revisao_necessaria')


# aqui detecto alguns sinais de texto com codificação corrompida.
PADRAO_CARACTERES_CORROMPIDOS = re.compile(r'â[€€“]|Ã[£©]|\ufffd')
# Procuro expressões comuns que podem indicar inglês não traduzido; re.I ignora maiúsculas e minúsculas.
PADRAO_INGLES_NAO_TRADUZIDO = re.compile(r'\b(?:the\s+answer\s+is|then\s+\w+\s+will|'
                          r'when\s+\w+\s*=|hence\s+the|therefore\s+the|'
                          r'with\s+a\s+remainder|friend\s+[PQ]|'
                          r'only\s+[Ii]\s+and\s+[Ii]{2}|'
                          r'how\s+many|how\s+much|eqautions)\b', re.I)
# Símbolos cuja quantidade será comparada antes e depois da tradução.
SIMBOLOS_MATEMATICOS = '≠≤≥√∑∫∞±≈∴'
# Linhas essencialmente matemáticas são copiadas literalmente; o modelo não as altera.
# Reconhece linhas formadas apenas pelos caracteres permitidos; sozinho não garante que sejam fórmulas.
PADRAO_LINHA_MATEMATICA = re.compile(r'^[\s\dA-Za-z_.,()\[\]{}+\-*/^=<>!%$€@|:;≠≤≥√∑∫∞±≈∴→⇒]+$')
# Identifica operadores de igualdade e comparação.
PADRAO_OPERADORES = re.compile(r'(?:<=|>=|!=|==|[=≠≤≥])')



# DOWNLOAD DO DATASET 

# Garante a existência do original: só baixa se o arquivo ainda não existir.
def baixar_aqua_rat_se_necessario():
  
    # exists verifica se o caminho já existe; evita substituir a cópia original.
    if ARQUIVO_ORIGINAL.exists():
        print(f"Dataset AQuA-RAT original já existe: {ARQUIVO_ORIGINAL}", flush=True)
        print("O original será reutilizado sem nenhuma alteração.", flush=True)
        return "já existia; preservado"

    try:
        # Importação sob demanda: datasets é necessário apenas para baixar os dados (pip install datasets).
        from datasets import load_dataset
    except ImportError as erro:
        # Transforma a falta da biblioteca em uma mensagem clara, mantendo a causa do erro com from.
        raise RuntimeError("Instale o downloader: pip install datasets") from erro

    # parent obtém a pasta do arquivo; mkdir cria essa pasta; parents=True cria também as intermediárias e exist_ok=True aceita pasta existente.
    ARQUIVO_ORIGINAL.parent.mkdir(parents=True, exist_ok=True)
    print("Dataset original ausente. Baixando deepmind/aqua_rat (raw)...", flush=True)
    arquivo_temporario = None
    try:
        # Crio um arquivo temporário na mesma pasta do original; delete=False mantém o arquivo após fechar para poder renomeá-lo.
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=ARQUIVO_ORIGINAL.parent,
            prefix=".aqua_original_", suffix=".tmp", delete=False
        ) as arquivo:
            # name fornece o caminho do temporário, convertido para Path.
            arquivo_temporario = Path(arquivo.name)
            # Abro manualmente a lista JSON para escrever um registro por vez.
            arquivo.write("[\n")
            # Controla a vírgula entre registros, pois o primeiro não precisa dela.
            primeira_questao = True
            total_baixado = 0
            # Percorre train, validation e test sem misturar suas identificações.
            for divisao in DIVISOES_DATASET:
                print(f"Baixando split {divisao}...", flush=True)
                # Iteração streaming evita carregar todo o dataset em RAM.
                # load_dataset vem da biblioteca datasets; raw seleciona a configuração e streaming=True permite ler registros aos poucos.
                conjunto = load_dataset("deepmind/aqua_rat", "raw", split=divisao, streaming=True)
                # enumerate fornece o índice e a questão em cada divisão.
                for indice, item in enumerate(conjunto):
                    questao = {
                        # Crio um ID com divisão e índice preenchido com zeros até cinco dígitos.
                        "id": f"aqua_rat_{divisao}_{indice:05d}",
                        # Guardo a divisão original para uso posterior.
                        "split": divisao,
                        # Copio o enunciado original sem traduzir nesta etapa.
                        "question_en": item["question"],
                        # Padronizo a estrutura das alternativas, mantendo seus textos.
                        "options_en": organizar_alternativas(item["options"]),
                        # get retorna a resolução ou texto vazio se o campo não existir.
                        "rationale_en": item.get("rationale", ""),
                        # Copio a letra correta, sem tradução.
                        "correct": item["correct"],
                    }
                    # Escrevo vírgula somente a partir da segunda questão.
                    if not primeira_questao:
                        arquivo.write(",\n")
                    # dump grava o dicionário no arquivo; ensure_ascii=False mantém caracteres Unicode legíveis.
                    json.dump(questao, arquivo, ensure_ascii=False)
                    primeira_questao = False
                    total_baixado += 1
            # Fecho a lista JSON depois do último registro.
            arquivo.write("\n]\n")
            # flush envia os dados do buffer do Python ao sistema operacional.
            arquivo.flush()
            # fileno obtém o descritor do arquivo; fsync solicita que o sistema sincronize os dados em disco.
            os.fsync(arquivo.fileno())
        # Confiro o total esperado antes de publicar o original.
        if total_baixado != 97975:
            raise ValueError(f"Esperadas 97.975 questões; recebidas {total_baixado}.")
        # replace troca o destino pelo temporário completo, evitando publicar um original escrito pela metade.
        os.replace(arquivo_temporario, ARQUIVO_ORIGINAL)
        print(f"Download concluído: {total_baixado:,} questões. Original salvo.", flush=True)
        return "baixado nesta execução"
    # finally executa a limpeza mesmo quando ocorre uma exceção.
    finally:
        if arquivo_temporario and arquivo_temporario.exists():
            # unlink remove o temporário se ainda existir.
            arquivo_temporario.unlink()


# Fornece as questões uma a uma para as outras funções.
def percorrer_questoes_originais():
    """Usa ijson se disponível (streaming); sem ele, carrega o original uma vez."""
    if not ARQUIVO_ORIGINAL.exists():
        raise FileNotFoundError(f"Dataset original não encontrado: {ARQUIVO_ORIGINAL}")
    try:
        # ijson é uma biblioteca externa de leitura incremental de JSON (pip install ijson).
        import ijson
    except ImportError:
        with ARQUIVO_ORIGINAL.open(encoding='utf-8') as f:
            # Sem ijson, json.load carrega todo o conteúdo em memória.
            obj = json.load(f)
        # yield from entrega cada questão ao chamador sem precisar retornar uma nova lista.
        yield from (obj['problemas'] if isinstance(obj, dict) else obj)
    else:
        # rb abre em modo binário, adequado à leitura incremental.
        with ARQUIVO_ORIGINAL.open('rb') as f:
            # Leio até 128 bytes, removo espaços iniciais e observo o primeiro caractere.
            primeiro = f.read(128).lstrip()[:1]
        # Escolho o caminho dos itens conforme o JSON comece por objeto ou lista.
        prefixo = 'problemas.item' if primeiro == b'{' else 'item'
        with ARQUIVO_ORIGINAL.open('rb') as f:
            # items percorre os registros no caminho escolhido, um por vez.
            yield from ijson.items(f, prefixo)



# ORGANIZAR AS ALTERNATIVAS 

# Converte as alternativas para um dicionário ordenado de A até E.
def organizar_alternativas(opcoes):
    if isinstance(opcoes, dict):
        # Se já for dicionário, seleciono as cinco letras e converto seus valores em texto.
        return {k: str(opcoes[k]) for k in LETRAS_ALTERNATIVAS}
    saida = {}
    for item in opcoes:
        # match procura no início: letra A–E, separador e texto; re.S permite que o ponto inclua quebras de linha.
        m = re.match(r'^\s*([A-E])\s*[).:\-]\s*(.*)$', item, re.S)
        if not m:
            raise ValueError(f'Alternativa inválida: {item!r}')
        # group(1) recupera a letra; group(2) recupera o texto; strip remove espaços externos.
        saida[m.group(1)] = m.group(2).strip()
    # set compara as letras presentes sem considerar a ordem.
    if set(saida) != set(LETRAS_ALTERNATIVAS):
        raise ValueError('Alternativas A–E incompletas')
    # Reconstruo o dicionário na ordem A, B, C, D, E.
    return {k: saida[k] for k in LETRAS_ALTERNATIVAS}



#  CARREGAR OU INSTALAR O MODELO DE TRADUÇÃO 

# Carrega o tradutor local Argos e instala o pacote en-pt quando os idiomas estão ausentes.
def carregar_tradutor_argos():
    try:
        # Importo o módulo de tradução da biblioteca externa argostranslate.
        import argostranslate.translate as biblioteca_argos
    except ImportError as e:
        raise RuntimeError('Instale: pip install argostranslate') from e
    # Consulta os idiomas já instalados no computador.
    idiomas = biblioteca_argos.get_installed_languages()
    # next retorna o primeiro idioma com código en, ou None se não encontrar.
    idioma_ingles = next((i for i in idiomas if i.code == 'en'), None)
    # Faço a mesma busca pelo português (pt).
    idioma_portugues = next((i for i in idiomas if i.code == 'pt'), None)
    if idioma_ingles is None or idioma_portugues is None:
        # O módulo package gerencia os pacotes de tradução.
        import argostranslate.package as pacotes_argos
        print("Pacote Argos inglês → português ausente. Instalando...", flush=True)
        # Atualiza o índice de pacotes disponíveis; essa etapa pode precisar de internet.
        pacotes_argos.update_package_index()
        # Obtém a lista de pacotes que podem ser instalados.
        pacotes = pacotes_argos.get_available_packages()
        # Seleciona somente o pacote inglês para português.
        pacote = next((item for item in pacotes if item.from_code == "en" and item.to_code == "pt"), None)
        if pacote is None:
            raise RuntimeError("Modelo Argos en→pt indisponível para download.")
        # download baixa o pacote; install_from_path instala o arquivo baixado.
        pacotes_argos.install_from_path(pacote.download())
        # Consulto novamente os idiomas após a instalação.
        idiomas = biblioteca_argos.get_installed_languages()
        idioma_ingles = next((idioma for idioma in idiomas if idioma.code == "en"), None)
        idioma_portugues = next((idioma for idioma in idiomas if idioma.code == "pt"), None)
    if idioma_ingles is None or idioma_portugues is None:
        raise RuntimeError("Não foi possível carregar o modelo Argos en→pt.")
    # get_translation obtém o objeto tradutor que será reutilizado nas questões.
    return idioma_ingles.get_translation(idioma_portugues)


# Heurística para identificar linhas essencialmente matemáticas e copiá-las sem tradução.
def linha_eh_formula(linha):
    # strip remove espaços externos para facilitar a análise.
    t = linha.strip()
    # fullmatch exige que a linha inteira corresponda ao padrão permitido.
    if not t or not PADRAO_LINHA_MATEMATICA.fullmatch(t):
        return False
    # Rejeito linhas com palavras comuns em inglês, pois provavelmente contêm texto explicativo.
    if re.search(r'\b(?:and|or|when|then|the|with|answer|is|are|will|if|for|of|to)\b', t, re.I):
        return False
    # Aceito como fórmula se houver operador de comparação ou operação entre algarismos; bool converte o resultado em verdadeiro/falso.
    return bool(PADRAO_OPERADORES.search(t) or re.search(r'\d\s*[/+*^]\s*\d', t))



# PROTEGER NÚMEROS, MOEDAS E EXPRESSÕES MATEMÁTICAS 

# Combino padrões com | (ou) para localizar moedas, fórmulas, raízes, números e símbolos que não quero enviar ao tradutor.
PADRAO_TRECHOS_PROTEGIDOS = re.compile(
    r"(?<![\w])(?:[$€£₹]|Rs\.?)\s*\d[\d.,]*(?:\s*[%])?"  # Moedas.
    r"|(?<![\w])(?:[A-Za-z]{1,3}|\d+(?:[.,]\d+)?)\s*(?:≠|≤|≥|!=|<=|>=|==|=|@|[+*/^]|(?<!\s)-(?!\s))\s*(?:√\s*)?[A-Za-z0-9]+(?:[.,]\d+)?(?:\s*(?:[+*/^=≠≤≥-])\s*[A-Za-z0-9]+)*"  # Fórmulas.
    r"|√\s*(?:\([^)]+\)|[A-Za-z0-9]+)(?:\s*[+*/^-]\s*[A-Za-z0-9]+)*"  # Raízes.
    r"|(?<![\w])\d+(?:[.,]\d+)*(?:[A-Za-z](?![A-Za-z])|\s*%|-(?:km|m|cm|kg|g|mile|year|digit)s?)?"  # Números.
    r"|[≠≤≥√∑∫∞±≈∴⇒→]"  # Símbolos individuais.
)


# Traduz somente o trecho textual que ficou fora das proteções matemáticas.
def traduzir_parte_sem_matematica(tradutor, parte):
    """Traduz apenas palavras; conserva espaços externos do trecho."""
    # Se não houver texto ou letras latinas, devolvo o trecho como estava.
    if not parte.strip() or not re.search(r'[A-Za-z]', parte):
        return parte
    # Diferença de comprimentos antes e depois de lstrip conta os espaços iniciais.
    inicio = len(parte) - len(parte.lstrip())
    # rstrip faz o mesmo no final do trecho.
    fim = len(parte) - len(parte.rstrip())
    # Removo espaços externos antes de enviar o texto ao Argos.
    texto = parte.strip()
    # translate executa a tradução local do trecho.
    traducao = tradutor.translate(texto)
    # Confiro se o resultado é uma string não vazia.
    if not isinstance(traducao, str) or not traducao.strip():
        raise ValueError('Tradutor retornou texto vazio')
    # Recoloco os espaços originais em volta do texto traduzido.
    return parte[:inicio] + traducao.strip() + (parte[len(parte)-fim:] if fim else '')


# TERMOS MATEMÁTICOS E FINANCEIROS IMPORTANTES 

# Estas substituições pontuais não dependem da escolha de palavras do Argos.
# A proteção é aplicada antes da tradução; os termos abaixo não são enviados ao modelo.
# Reconhece qualificadores entre "odd/even" e "integer/number", inclusive
# quando a ordem muda: "positive even integer" e "even positive integer".
# Nunca traduz "even" isoladamente: fora da matemática pode significar "até".
# Reconheço expressões de paridade completas para não traduzir even isoladamente de forma incorreta.
PADRAO_PARIDADE = re.compile(
    r"\b(?:(?:positive|negative|nonnegative|non-negative|nonpositive|non-positive)\s+)?"
    r"(?:odd|even)\s+"
    r"(?:(?:positive|negative|nonnegative|non-negative|nonpositive|non-positive)\s+)?"
    r"(?:integers?|numbers?|whole\s+numbers?)\b",
    re.I,
)
# Identifico termos que podem exigir tradução controlada pelo contexto.
PADRAO_TERMOS_IMPORTANTES = re.compile(r"\b(?:tip|value\s+of\s+a)\b", re.I)


# Aplica traduções definidas no código para termos matemáticos e financeiros específicos.
def traduzir_termo_importante(termo, linha_original):
    """Retorna PT apenas quando o contexto permite uma tradução segura."""
    # lower converte para minúsculas; sub reduz sequências de espaços a um único espaço.
    normalizado = re.sub(r'\s+', ' ', termo.lower())
    # fullmatch verifica se todo o termo corresponde à expressão de paridade.
    if PADRAO_PARIDADE.fullmatch(termo):
        # findall extrai as palavras, inclusive qualificadores com hífen.
        palavras = re.findall(r'[a-z]+(?:-[a-z]+)?', normalizado)
        # Escolho ímpar se houver odd; caso contrário, par.
        paridade = 'ímpar' if 'odd' in palavras else 'par'
        # Dicionário com traduções fixas dos qualificadores de sinal.
        qualificadores = {
            'positive': 'positivo', 'negative': 'negativo',
            'nonnegative': 'não negativo', 'non-negative': 'não negativo',
            'nonpositive': 'não positivo', 'non-positive': 'não positivo',
        }
        # next encontra o primeiro qualificador conhecido ou retorna texto vazio.
        qualificacao = next((qualificadores[p] for p in palavras if p in qualificadores), '')
        # "whole number" significa número inteiro; evita "número todo".
        base = 'número inteiro' if 'whole' in palavras else (
            'número' if 'number' in palavras or 'numbers' in palavras else 'inteiro'
        )
        # join une apenas as partes não vazias com espaços.
        return ' '.join(x for x in (base, qualificacao, paridade) if x)
    # Tradução fixa para preservar a variável a.
    if normalizado == 'value of a':
        return 'valor de a'
    # "tip" só vira gorjeta em um contexto claramente financeiro.
    # Só traduzo tip como gorjeta se houver indícios de contexto financeiro.
    if normalizado == 'tip' and re.search(
        r'\b(?:lunch|restaurant|waiter|bill|paid|pay|spend|meal|dinner)\b|[$€£₹]|\d\s*%',
        linha_original, re.I
    ):
        return 'gorjeta'
    # None indica que não há tradução fixa segura para o termo.
    return None


# Protege os elementos matemáticos e traduz apenas os intervalos de texto restantes.
def traduzir_linha_protegida(tradutor, linha):
 
    # Linhas vazias, fórmulas reconhecidas ou sem letras são devolvidas literalmente.
    if not linha.strip() or linha_eh_formula(linha) or not re.search(r'[A-Za-z]', linha):
        return linha

    # Enumerações romanas de questões (I., II., III.) não são palavras.
    # Reconheço enumerações romanas no início da linha para não tratá-las como palavras.
    marcador_romano = re.match(r'^(\s*)(I|II|III|IV|V|VI|VII|VIII|IX|X)(\.\s+)', linha)
    # group(0) recupera todo o marcador encontrado, incluindo espaços.
    prefixo = marcador_romano.group(0) if marcador_romano else ''
    # Retiro temporariamente o prefixo para trabalhar no restante da linha.
    conteudo = linha[len(prefixo):]

    # Mescla termos de domínio e trechos matemáticos sem sobrepor intervalos.
    # finditer fornece posição inicial, final e texto de cada trecho protegido; None indica cópia literal.
    protegidos = [(m.start(), m.end(), m.group(), None)
                  for m in PADRAO_TRECHOS_PROTEGIDOS.finditer(conteudo)]
    # Reúno as ocorrências dos termos que podem receber tradução fixa.
    for m in list(PADRAO_PARIDADE.finditer(conteudo)) + list(PADRAO_TERMOS_IMPORTANTES.finditer(conteudo)):
        # Verifico se existe tradução controlada adequada ao contexto.
        traducao_fixa = traduzir_termo_importante(m.group(), conteudo)
        # any verifica se algum intervalo já protegido se sobrepõe ao novo termo.
        if traducao_fixa is not None and not any(
            m.start() < fim and m.end() > inicio
            for inicio, fim, _, _ in protegidos
        ):
            # Adiciono apenas termos com tradução fixa e sem sobreposição.
            protegidos.append((m.start(), m.end(), m.group(), traducao_fixa))
    # sort ordena os intervalos pela posição inicial; lambda extrai essa posição.
    protegidos.sort(key=lambda item: item[0])

    partes = []
    # Marca até onde já percorri o texto.
    ultima_posicao = 0
    for inicio, fim, original, traducao_fixa in protegidos:
        # Traduzo o texto entre o fim do intervalo anterior e o início do atual.
        partes.append(traduzir_parte_sem_matematica(
            tradutor, conteudo[ultima_posicao:inicio]))
        # Fórmulas são copiadas; termos importantes recebem tradução controlada.
        # Uso tradução fixa quando disponível; caso contrário copio o trecho original.
        partes.append(traducao_fixa if traducao_fixa is not None else original)
        # Avanço até o fim do intervalo protegido.
        ultima_posicao = fim
    # Traduzo o texto que restou após o último intervalo.
    partes.append(traduzir_parte_sem_matematica(tradutor, conteudo[ultima_posicao:]))
    # join recompõe os fragmentos e devolve o prefixo romano original.
    return prefixo + ''.join(partes)


# TRADUZIR TEXTO SEM MODIFICAR LINHAS MATEMÁTICAS 

# Aplica a tradução protegida linha por linha.
def traduzir_texto(tradutor, texto):
    """Traduz cada linha, mantendo fórmulas, números e moedas literalmente."""
    # Campos vazios ou que não sejam strings retornam texto vazio.
    if not isinstance(texto, str) or not texto.strip():
        return ''
    # split separa pelas quebras de linha; join recoloca as quebras após traduzir.
    return '\n'.join(traduzir_linha_protegida(tradutor, linha)
                     for linha in texto.split('\n'))


# VERIFICAR POSSÍVEIS PROBLEMAS NA TRADUÇÃO 

# Sinaliza indícios de problemas; não comprova equivalência semântica.
def traducao_precisa_revisao(orig, idioma_portugues):
    """Somente problemas fortes; não equivale a revisão semântica."""
    # Se havia texto original e a tradução está vazia, marco para revisão.
    if orig.strip() and not idioma_portugues.strip():
        return True
    # Detecto caracteres corrompidos que não estavam presentes no original.
    if PADRAO_CARACTERES_CORROMPIDOS.search(idioma_portugues) and not PADRAO_CARACTERES_CORROMPIDOS.search(orig):
        return True
    # Procuro expressões específicas que podem ter permanecido em inglês.
    if PADRAO_INGLES_NAO_TRADUZIDO.search(idioma_portugues):
        return True
    # Confere símbolos matemáticos inequívocos, não espaços ou pontuação.
    # count conta ocorrências de cada símbolo; any indica se alguma quantidade mudou.
    if any(orig.count(s) != idioma_portugues.count(s) for s in SIMBOLOS_MATEMATICOS):
        return True
    # Compara valores exatamente: 60.00 e 60,00 são diferentes.
    # Função interna para extrair e contar os trechos protegidos.
    def extrair_numeros(s):
        # Counter compara frequências dos trechos completos, não a ordem em que aparecem.
        return Counter(PADRAO_TRECHOS_PROTEGIDOS.findall(s))
    # Qualquer diferença na contagem dos trechos protegidos gera sinalização.
    if extrair_numeros(orig) != extrair_numeros(idioma_portugues):
        return True
    # False significa que nenhuma das verificações encontrou problema, não que a tradução seja perfeita.
    return False



# TRADUZIR UMA QUESTÃO COMPLETA 

# Monta a versão bilíngue de uma questão, mantendo a letra correta original.
def traduzir_questao(questao_original, tradutor):
    # Copio os campos originais selecionados sem alterar seus valores.
    questao_traduzida = {k: questao_original[k] for k in ('id','split','question_en','rationale_en','correct')}
    # Padronizo as alternativas em inglês.
    questao_traduzida['options_en'] = organizar_alternativas(questao_original['options_en'])
    # Traduzo o enunciado.
    questao_traduzida['question_pt'] = traduzir_texto(tradutor, questao_traduzida['question_en'])
    # Traduzo separadamente o texto de cada alternativa, mantendo a letra.
    questao_traduzida['options_pt'] = {k: traduzir_texto(tradutor, questao_traduzida['options_en'][k]) for k in LETRAS_ALTERNATIVAS}
    # Traduzo a resolução para uso posterior nos exemplos de raciocínio.
    questao_traduzida['rationale_pt'] = traduzir_texto(tradutor, questao_traduzida['rationale_en'])
    # Marco revisão se qualquer um dos campos traduzidos apresentar indícios de problema.
    questao_traduzida['revisao_necessaria'] = (traducao_precisa_revisao(questao_traduzida['question_en'], questao_traduzida['question_pt'])
        or traducao_precisa_revisao(questao_traduzida['rationale_en'], questao_traduzida['rationale_pt'])
        or any(traducao_precisa_revisao(questao_traduzida['options_en'][k], questao_traduzida['options_pt'][k]) for k in LETRAS_ALTERNATIVAS))
    # Retorno os dez campos na ordem padronizada.
    return {k: questao_traduzida[k] for k in ORDEM_CAMPOS}



# RETOMAR PROGRESSO APÓS INTERRUPÇÃO 

# Recupera os IDs já gravados para não repetir traduções após interrupção.
def carregar_ids_ja_traduzidos():
   
    # set armazena IDs únicos e permite consultas rápidas de pertencimento.
    ids_traduzidos = set()
    if not ARQUIVO_TRADUCOES_EM_ANDAMENTO.exists():
        return ids_traduzidos
    # rb+ permite ler e modificar o arquivo binário existente.
    with ARQUIVO_TRADUCOES_EM_ANDAMENTO.open('rb+') as f:
        # Guarda a posição em bytes após a última linha válida.
        pos = 0
        while True:
            # readline lê uma linha do JSONL por vez.
            linha = f.readline()
            if not linha:
                break
            try:
                # loads interpreta a linha JSON como objeto Python.
                questao_original = json.loads(linha)
                # Confiro inclusive a ordem dos campos para detectar formatos antigos.
                if tuple(questao_original.keys()) != ORDEM_CAMPOS:
                    raise RuntimeError('Processo no formato antigo; reinicie com --refazer-tudo --confirmar-reinicio.')
                # add registra o ID no conjunto de questões já processadas.
                ids_traduzidos.add(questao_original['id'])
                # tell informa a posição atual do arquivo em bytes.
                pos = f.tell()
            except (ValueError, KeyError, UnicodeDecodeError):
                # truncate corta o arquivo a partir da última posição válida; descarta também eventual conteúdo posterior.
                f.truncate(pos)
                print('Última linha incompleta do processo descartada.', flush=True)
                break
    return ids_traduzidos



# GERAR O JSON FINAL

# Consolida o JSONL em um JSON com metadados, completo ou explicitamente parcial.
def atualizar_json_final(total_esperado, parcial=False):
    """Publica snapshot atômico do JSONL, inclusive em testes limitados."""
    # parent obtém a pasta final; mkdir cria a pasta e intermediárias (parents=True), aceitando as existentes (exist_ok=True).
    ARQUIVO_FINAL.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    # Counter inicia contadores em zero para total, divisões e revisão.
    contadores = Counter()
    with ARQUIVO_TRADUCOES_EM_ANDAMENTO.open(encoding='utf-8') as entrada:
        for linha in entrada:
            questao_original = json.loads(linha)
            # all verifica se todos os campos esperados existem.
            if not all(k in questao_original for k in ORDEM_CAMPOS):
                raise ValueError(f'Campos incompletos: {questao_original.get("id")}')
            contadores['total'] += 1
            contadores[questao_original['split']] += 1
            # bool vira 1 ou 0 na soma das questões sinalizadas.
            contadores['revisao'] += bool(questao_original['revisao_necessaria'])
    # Impede publicar progresso com mais registros que o original.
    if contadores['total'] > total_esperado:
        raise ValueError('O arquivo de progresso possui mais questões que o original.')
    # Exige o total completo quando parcial=False.
    if not parcial and contadores['total'] != total_esperado:
        raise ValueError('A tradução não está completa.')
    # Organizo os metadados para identificar origem, método e situação da tradução.
    info = {
        'nome': 'AQuA-RAT traduzido para português' if not parcial else 'AQuA-RAT - tradução parcial',
        'fonte_original': 'deepmind/aqua_rat',
        'configuracao': 'raw',
        'metodo_traducao': 'Argos Translate (en-pt)',
        'total_registros': total_esperado,
        # Uso as quantidades conhecidas das divisões quando o total é 97.975; senão uso os contadores disponíveis.
        'splits': {'train': 97467, 'validation': 254, 'test': 254} if total_esperado == 97975
                  else {s: contadores[s] for s in DIVISOES_DATASET},
        'registros_traduzidos': contadores['total'],
        'registros_pendentes': total_esperado - contadores['total'],
        'traducao_concluida': not parcial,
        'questoes_com_revisao_necessaria': contadores['revisao'],
    }
    try:
        # Escrevo primeiro em temporário na pasta final para preservar o destino até a conclusão da escrita.
        with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=ARQUIVO_FINAL.parent,
                                         prefix='.aqua_final_', suffix='.tmp', delete=False) as f:
            tmp = Path(f.name)
            f.write('{\n  "dataset_info": ')
            # dump escreve os metadados com indentação de dois espaços.
            json.dump(info, f, ensure_ascii=False, indent=2)
            f.write(',\n  "problemas": [\n')
            with ARQUIVO_TRADUCOES_EM_ANDAMENTO.open(encoding='utf-8') as entrada:
                # enumerate fornece índice para controlar vírgulas entre registros.
                for indice, linha in enumerate(entrada):
                    if indice:
                        f.write(',\n')
                    # loads lê a linha; dumps gera uma string JSON formatada.
                    questao_formatada = json.dumps(json.loads(linha), ensure_ascii=False, indent=2)
                    # Acrescento quatro espaços a cada linha para alinhar os registros no arquivo final.
                    f.write('\n'.join('    ' + trecho for trecho in questao_formatada.splitlines()))
            f.write('\n  ]\n}\n')
            # flush esvazia o buffer do Python; fsync solicita persistência em disco.
            f.flush()
            os.fsync(f.fileno())
        # replace publica o temporário completo no caminho final, por substituição atômica quando suportada.
        os.replace(tmp, ARQUIVO_FINAL)
    finally:
        if tmp and tmp.exists():
            tmp.unlink()
    return contadores


# Calcula assinaturas dos textos em português do JSON anterior para comparar versões.
def carregar_assinaturas_json_anterior():
    """Lê só os campos PT do JSON anterior, para contabilizar alterações reais."""
    if not ARQUIVO_FINAL.exists():
        return {}
    try:
        import ijson
    except ImportError:
        # Sem ijson, desativo a comparação em vez de carregar o arquivo grande inteiro.
        print('Comparação com o JSON anterior indisponível (instale ijson).', flush=True)
        return {}
    assinaturas = {}
    with ARQUIVO_FINAL.open('rb') as f:
        # Percorro apenas os itens da lista problemas de forma incremental.
        for questao_traduzida in ijson.items(f, 'problemas.item'):
            # Seleciono somente enunciado, alternativas e resolução em português.
            dados = (questao_traduzida.get('question_pt'), questao_traduzida.get('options_pt'), questao_traduzida.get('rationale_pt'))
            # dumps serializa com chaves ordenadas; encode converte para bytes; sha256 calcula o hash e digest retorna seus bytes.
            resumo = hashlib.sha256(json.dumps(dados, sort_keys=True, ensure_ascii=False).encode()).digest()
            # Associo a assinatura ao ID para comparar a mesma questão depois.
            assinaturas[questao_traduzida['id']] = resumo
    return assinaturas



# EXECUTAR A TRADUÇÃO E MOSTRAR O PROGRESSO 

# Coordena download, retomada, tradução, registro de falhas e publicação do resultado.
def executar_traducao(argumentos):
    # O original é garantido antes de qualquer descarte do progresso anterior.
    situacao_original = baixar_aqua_rat_se_necessario()
    # O reinício só ocorre se o usuário solicitar explicitamente.
    if argumentos.refazer_tudo:
        # Exijo uma segunda confirmação para evitar apagar o progresso por engano.
        if not argumentos.confirmar_reinicio:
            raise SystemExit('Para reiniciar, informe --refazer-tudo --confirmar-reinicio.')
        if ARQUIVO_TRADUCOES_EM_ANDAMENTO.exists():
            # unlink apaga o JSONL de progresso, não o original nem diretamente o JSON final.
            ARQUIVO_TRADUCOES_EM_ANDAMENTO.unlink()
            print('Progresso antigo descartado; todas as questões serão retraduzidas.')

    # Recupero assinaturas antigas antes de publicar uma nova versão.
    assinaturas_antigas = carregar_assinaturas_json_anterior()
    ids_traduzidos = carregar_ids_ja_traduzidos()
    # Crio a pasta de progresso e suas intermediárias; se já existirem, não gera erro.
    ARQUIVO_TRADUCOES_EM_ANDAMENTO.parent.mkdir(parents=True, exist_ok=True)

    # Conta os registros antes de carregar o modelo, permitindo barra com total real.
    # sum conta um por registro do gerador sem criar uma lista adicional.
    total_esperado = sum(1 for _ in percorrer_questoes_originais())
    pendentes = total_esperado - len(ids_traduzidos)
    # min limita a quantidade de novas tentativas ao menor valor entre pendentes e limite informado.
    quantidade_a_traduzir = min(pendentes, argumentos.limite) if argumentos.limite is not None else pendentes
    print(f'Total no original: {total_esperado:,}; já traduzidas: {len(ids_traduzidos):,}; '
          f'a traduzir nesta execução: {quantidade_a_traduzir:,}.'.replace(',', '.'), flush=True)

    # tqdm é uma biblioteca externa que mostra uma barra de progresso (pip install tqdm).
    from tqdm.auto import tqdm
    import warnings
    import logging
    # Reduzo mensagens informativas da biblioteca stanza, mantendo erros.
    logging.getLogger('stanza').setLevel(logging.ERROR)
    logging.getLogger('stanza.pipeline').setLevel(logging.ERROR)
    logging.getLogger('stanza.pipeline.core').setLevel(logging.ERROR)
    # Limito a supressão de avisos ao bloco de carregamento do tradutor.
    with warnings.catch_warnings():
        warnings.filterwarnings('ignore', message="Can't initialize NVML")
        # Só carrego o Argos se houver questões a tentar traduzir.
        tradutor = carregar_tradutor_argos() if quantidade_a_traduzir else None

    # Inicializo os contadores desta execução em zero.
    questoes_traduzidas = questoes_alteradas = questoes_iguais = questoes_para_revisao = quantidade_falhas = 0
    interrompido = False
    questoes_tentadas = 0
    # Crio a pasta do histórico de falhas e suas intermediárias, aceitando pasta existente.
    ARQUIVO_FALHAS.parent.mkdir(parents=True, exist_ok=True)
    # Modo a acrescenta novas linhas ao fim do JSONL sem apagar as anteriores.
    with ARQUIVO_TRADUCOES_EM_ANDAMENTO.open('a', encoding='utf-8') as saida:
        # Configuro total, unidade, largura dinâmica, intervalo mínimo de atualização e suavização da velocidade.
        barra = tqdm(total=quantidade_a_traduzir, desc='Traduzindo AQuA-RAT', unit='questão',
                     dynamic_ncols=True, mininterval=1, smoothing=0.15)
        try:
            for questao_original in percorrer_questoes_originais():
                # Se o ID já foi gravado, continue pula para a próxima questão.
                if questao_original['id'] in ids_traduzidos:
                    continue
                # O limite conta tentativas, inclusive falhas, para evitar loops.
                if questoes_tentadas >= quantidade_a_traduzir:
                    break
                # Conto a tentativa da questão mesmo se ela falhar.
                questoes_tentadas += 1
                # Mostro o ID atual na barra sem forçar atualização imediata.
                barra.set_postfix_str(f'ID: {questao_original["id"]}', refresh=False)
                traducao = None
                # range começa em 1 e termina no número de tentativas configurado, inclusive.
                for tentativa in range(1, argumentos.tentativas + 1):
                    try:
                        # Tento montar o registro bilíngue; break encerra as tentativas se não houver exceção.
                        traducao = traduzir_questao(questao_original, tradutor)
                        break
                    except Exception as erro:
                        if tentativa < argumentos.tentativas:
                            # tqdm.write mostra mensagens sem desorganizar a barra de progresso.
                            tqdm.write(f'Tentativa {tentativa}/{argumentos.tentativas} falhou em '
                                       f'{questao_original["id"]}: {erro}')
                            # sleep aguarda meio segundo antes de tentar novamente.
                            time.sleep(0.5)
                        else:
                            # Após esgotar as tentativas, conto a falha e registro seus detalhes.
                            quantidade_falhas += 1
                            registro_falha = {
                                'id': questao_original['id'],
                                'split': questao_original['split'],
                                'erro': str(erro),
                                # type(erro).__name__ identifica a classe da exceção.
                                'tipo_erro': type(erro).__name__,
                                'tentativas': argumentos.tentativas,
                                # isoformat registra data e hora até os segundos.
                                'data': datetime.now().isoformat(timespec='seconds'),
                            }
                            # Abro o histórico em modo append para não apagar falhas anteriores.
                            with ARQUIVO_FALHAS.open('a', encoding='utf-8') as arquivo_falhas:
                                # dumps gera uma linha JSON; acrescento quebra de linha para o formato JSONL.
                                arquivo_falhas.write(json.dumps(registro_falha, ensure_ascii=False) + '\n')
                                # Sincronizo o registro de falha para reduzir risco de perda.
                                arquivo_falhas.flush()
                                os.fsync(arquivo_falhas.fileno())
                            tqdm.write(f'Falha registrada em {questao_original["id"]}: {erro}. '
                                       'Prosseguindo para a próxima questão.')
                # Sem tradução, avanço a barra e sigo sem gravar a questão como traduzida.
                if traducao is None:
                    barra.update(1)
                    continue
                # Acrescento a questão traduzida ao progresso, mesmo se estiver sinalizada para revisão.
                saida.write(json.dumps(traducao, ensure_ascii=False) + '\n')
                questoes_traduzidas += 1
                questoes_para_revisao += bool(traducao['revisao_necessaria'])
                # Busco a assinatura anterior da mesma questão, se existir.
                antigo = assinaturas_antigas.get(questao_original['id'])
                if antigo is not None:
                    dados = (traducao['question_pt'], traducao['options_pt'], traducao['rationale_pt'])
                    # Calculo o hash atual com o mesmo método usado no arquivo anterior.
                    atual = hashlib.sha256(json.dumps(dados, sort_keys=True, ensure_ascii=False).encode()).digest()
                    # Comparo hashes para contar alterações textuais, não qualidade da tradução.
                    if atual != antigo:
                        questoes_alteradas += 1
                    else:
                        questoes_iguais += 1
                # update avança a barra em uma questão processada
                barra.update(1)
                # O operador % verifica se o contador é múltiplo do intervalo de salvamento
                if questoes_traduzidas % argumentos.salvar_cada == 0:
                    saida.flush()
                    os.fsync(saida.fileno())
        # KeyboardInterrupt trata a interrupção por Ctrl+C.
        except KeyboardInterrupt:
            interrompido = True
            tqdm.write('Interrompido pelo usuário; salvando o progresso.')
        # finally tenta sincronizar a escrita e fechar a barra mesmo após interrupção ou erro
        finally:
            saida.flush()
            os.fsync(saida.fileno())
            barra.close()

    # Releio os IDs efetivamente gravados para obter o total acumulado
    total_ja_gravado = len(carregar_ids_ja_traduzidos())
    # Considero concluído se todos os IDs esperados em quantidade foram gravados e não houve falhas nesta execução
    traducao_concluida = total_ja_gravado == total_esperado and not quantidade_falhas
    if total_ja_gravado:
        # Só publica após persistir o progresso; evita arquivo final incompleto.
        # Publico um JSON completo ou marcado como parcial, conforme a situação.
        contadores = atualizar_json_final(total_esperado, parcial=not traducao_concluida)
        situacao_json = 'COMPLETO' if traducao_concluida else 'PARCIAL (atualizado)'
    else:
        contadores = Counter()
        situacao_json = 'NÃO GERADO (nenhuma questão gravada)'

    # Imprimo um separador visual e o resumo da execução
    print('\n' + '=' * 52)
    print('RESUMO DA EXECUÇÃO')
    print('=' * 52)
    print(f'Original: {situacao_original}.')
    print(f'Questões traduzidas nesta execução: {questoes_traduzidas:,}'.replace(',', '.'))
    print(f'Questões acumuladas no progresso: {total_ja_gravado:,}'.replace(',', '.'))
    print(f'Questões pendentes: {total_esperado - total_ja_gravado:,}'.replace(',', '.'))
    print(f'Questões alteradas em relação ao JSON anterior: {questoes_alteradas:,}'.replace(',', '.'))
    print(f'Questões sem alteração em relação ao JSON anterior: {questoes_iguais:,}'.replace(',', '.'))
    # Subtraio as questões comparadas para contar as que não tinham assinatura anterior disponível
    print(f'Questões sem registro no JSON anterior: {questoes_traduzidas - questoes_alteradas - questoes_iguais:,}'.replace(',', '.'))
    print(f'Questões sinalizadas para revisão nesta execução: {questoes_para_revisao:,}'.replace(',', '.'))
    print(f'Total sinalizado no arquivo publicado: {contadores["revisao"]:,}'.replace(',', '.'))
    print(f'Falhas nesta execução: {quantidade_falhas}')
    print(f'Registro de falhas (histórico): {ARQUIVO_FALHAS}')
    print('Questões com falha não foram marcadas como traduzidas; serão tentadas novamente em futuras execuções.')
    print(f'JSON final: {situacao_json} — {ARQUIVO_FINAL}')
    print(f'Progresso para retomada: {ARQUIVO_TRADUCOES_EM_ANDAMENTO}')
    if interrompido:
        print('Execução interrompida; dados salvos.')
    if not traducao_concluida:
        print('Para continuar: python -m codigo.preparacao.baixar_e_traduzir_aqua_rat_argos --continuar')




# Define os argumentos aceitos no terminal e valida seus valores antes de executar
def main():
    # ArgumentParser cria o analisador de opções da linha de comando
    analisador = argparse.ArgumentParser(description='Traduz AQuA-RAT com barra, retomada e JSON parcial atualizado.')
    # Grupo mutuamente exclusivo: impede usar continuar e refazer-tudo juntos
    grupo_modos = analisador.add_mutually_exclusive_group()
    # store_true transforma a presença da opção em True; ausência em False.
    grupo_modos.add_argument('--refazer-tudo', action='store_true', help='Inicia nova tradução, preservando final antigo.')
    grupo_modos.add_argument('--continuar', action='store_true', help='Retoma do arquivo em traducoes/.')
    # Confirmação adicional para descartar o progresso antigo
    analisador.add_argument('--confirmar-reinicio', action='store_true', help='Descarta processo anterior ao refazer tudo.')
    # type=int converte o argumento recebido em número inteiro
    analisador.add_argument('--limite', type=int, help='Traduz no máximo N novas questões para teste.')
    # Por padrão, faço até três tentativas por questão.
    analisador.add_argument('--tentativas', type=int, default=3, help='Tentativas por questão antes de registrar falha e continuar.')
    # Por padrão, sincronizo o progresso a cada vinte traduções gravadas
    analisador.add_argument('--salvar-cada', type=int, default=20, help='Sincroniza o progresso em disco a cada N questões.')
    # parse_args lê os argumentos informados no terminal.
    argumentos = analisador.parse_args()
    # Valido se o limite informado é positivo; None significa ausência de limite
    if argumentos.limite is not None and argumentos.limite <= 0:
        analisador.error('--limite deve ser positivo')
    # Não permito zero ou número negativo de tentativas
    if argumentos.tentativas <= 0:
        analisador.error('--tentativas deve ser positivo')
    # Não permito intervalo de salvamento zero ou negativo
    if argumentos.salvar_cada <= 0:
        analisador.error('--salvar-cada deve ser positivo')
    # Inicio o fluxo com as configurações validadas
    executar_traducao(argumentos)


if __name__ == '__main__':
    main()
