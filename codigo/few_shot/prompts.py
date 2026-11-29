"""Prompts Few-shot: exemplos reais lidos do JSON em tempo de execução."""
from codigo.utils import montar_questao_gsm8k, montar_questao_aqua_rat, montar_questao_censo, extrair_gabarito_gsm8k, extrair_gabarito_aqua_rat




# DEMONSTRAÇÕES NUMÉRICAS — GSM8K

def _demonstracoes_gsm8k(exemplos):
    # Crio uma lista para guardar cada demonstração formatada.
    # Inicio uma lista vazia para montar os blocos de texto individualmente.
    blocos = []
    # Numero os exemplos a partir de 1, sem alterar seus IDs originais.
    # Percorro os registros e numero a apresentação a partir de 1.
    for i, exemplo in enumerate(exemplos, 1):
        # Uso o enunciado e o gabarito do exemplo, sem acrescentar sua resolução.
        blocos.append(f"Exemplo {i}:\nProblema:\n{montar_questao_gsm8k(exemplo)}\nResposta: {extrair_gabarito_gsm8k(exemplo)}")
    # Uno os blocos com uma linha em branco entre eles.
    return '\n\n'.join(blocos)




# DEMONSTRAÇÕES DE MÚLTIPLA ESCOLHA — AQUA-RAT

def _demonstracoes_aqua_rat(exemplos):
    # Armazeno as demonstrações de múltipla escolha.
    # Inicio uma lista vazia para montar os blocos de texto individualmente.
    blocos = []
    # Percorro os registros e numero a apresentação a partir de 1.
    for i, exemplo in enumerate(exemplos, 1):
        # Incluo a questão, suas alternativas e a letra correta do exemplo.
        blocos.append(f"Exemplo {i}:\nQuestão:\n{montar_questao_aqua_rat(exemplo)}\nResposta: {extrair_gabarito_aqua_rat(exemplo)}")
    return '\n\n'.join(blocos)




# PROMPT COMPLETO — GSM8K

def prompt_few_shot_gsm8k(problema, exemplos):
    """Recebo exemplos do train selecionados pelo protocolo e uma questão fora das demonstrações."""
    # Impede que a técnica seja executada sem demonstrações.
    # Valido a presença de demonstrações; sem elas não aplico Few-Shot.
    if not exemplos:
        raise ValueError('Few-shot GSM8K precisa de exemplos do train.')
    # Intercalo instruções, demonstrações e o novo enunciado, sem seu gabarito.
    return f'''Você resolve problemas matemáticos. Observe os exemplos de problemas e respostas:

{_demonstracoes_gsm8k(exemplos)}

Agora resolva este NOVO problema sem consultar respostas de referência:
Problema:
{montar_questao_gsm8k(problema)}

Responda somente no formato: Resposta: número'''.strip()




# PROMPT COMPLETO — AQUA-RAT

def prompt_few_shot_aqua_rat(problema, exemplos):
    """Não envia rationale_pt nem correct da questão atual ao modelo."""
    # Valido a presença de demonstrações; sem elas não aplico Few-Shot.
    if not exemplos:
        raise ValueError('Few-shot AQuA-RAT precisa de exemplos do train.')
    # Solicito uma única letra para facilitar a extração e comparação automática.
    return f'''Você resolve questões matemáticas de múltipla escolha. Observe exemplos reais de questões e suas respostas:

{_demonstracoes_aqua_rat(exemplos)}

Agora resolva esta NOVA questão:
{montar_questao_aqua_rat(problema)}

Escolha a alternativa correta considerando apenas o enunciado e as cinco opções.
Responda exclusivamente no formato: Resposta: X
Substitua X por uma única letra entre A e E.'''.strip()


# Censo: uso demonstrações selecionadas por blocos temáticos, sem split train.
# Incluo consultas e resultados reais quando fornecidos pelo executor.


# PROMPT COMPLETO — CENSO ESCOLAR

def prompt_few_shot_censo(questao, contexto, exemplos, contextos, consultas_exemplos=None):
    """consultas_exemplos: {id: texto} com as consultas SQL e os resultados de cada demonstração."""
    # Valido a presença de demonstrações; sem elas não aplico Few-Shot.
    if not exemplos:
        raise ValueError('Few-shot Censo precisa de demonstrações.')
    # Inicio uma lista vazia para montar os blocos de texto individualmente.
    blocos = []
    # Percorro os registros e numero a apresentação a partir de 1.
    for i, exemplo in enumerate(exemplos, 1):
        # Recupero apenas a resposta esperada da demonstração e removo espaços externos.
        resposta = str(exemplo.get('resposta_esperada') or '').strip()
        if not resposta:
            raise ValueError(f'Exemplo do Censo sem gabarito: {exemplo["id"]}')
        # Inicio sem texto de consulta; o argumento opcional define se devo preenchê-lo.
        consultas = ''
        # Quando recebo o mapa de consultas, exijo uma entrada preenchida para cada exemplo.
        if consultas_exemplos is not None:
            consultas = str(consultas_exemplos.get(str(exemplo['id'])) or '').strip()
            if not consultas:
                raise ValueError(f'Demonstração do Censo sem consultas SQL: {exemplo["id"]}')
            # Acrescento uma quebra de linha para separar a consulta da resposta.
            consultas += '\n'
        # Combino a pergunta, seu contexto, as consultas e a resposta do exemplo.
        blocos.append(
            f'Exemplo {i}:\n'
            f'{montar_questao_censo(exemplo, contextos[exemplo["id"]])}\n'
            f'{consultas}'
            f'Resposta: {resposta}'
        )
    # Uno os blocos com uma linha em branco para delimitar cada demonstração.
    demonstracoes = '\n\n'.join(blocos)
    # Apresento a nova questão com seu contexto, sem inserir sua resposta esperada.
    return f'''Você analisa dados do Censo Escolar 2025. Observe as demonstrações com consultas reais ao CSV. Não invente valores.

{demonstracoes}

Agora responda uma nova questão consultando diretamente os microdados por SQL:
{montar_questao_censo(questao, contexto)}

Resposta:'''.strip()
