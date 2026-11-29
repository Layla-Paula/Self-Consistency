"""Prompts Chain-of-Thought"""
import re
from codigo.utils import (
    montar_questao_gsm8k, montar_questao_aqua_rat, montar_questao_censo,
    extrair_gabarito_gsm8k, extrair_gabarito_aqua_rat,
)

# DEMONSTRAÇÕES — GSM8K

def _demonstracoes_gsm8k(exemplos):
    # Organizo cada demonstração em um bloco de texto independente.
    blocos = []
    for indice, exemplo in enumerate(exemplos, 1):
        # Priorizo a tradução; uso a resolução original se estiver indisponível.
        resolucao = str(exemplo.get('answer_pt') or exemplo.get('answer_en') or exemplo.get('answer') or '')
        # Retiro as anotações de cálculo e o marcador final do GSM8K.
        resolucao = re.sub(r'<<[^>]*>>', '', resolucao)
        resolucao = re.sub(r'\s*####\s*[-\d.,]+\s*$', '', resolucao).strip()
        # Impedo demonstrações sem raciocínio textual.
        if not resolucao:
            raise ValueError(f'Exemplo GSM8K sem resolução: {exemplo.get("id")}')
        # Incluo o gabarito apenas na demonstração, em formato padronizado.
        blocos.append(
            f'Exemplo {indice}:\nProblema:\n{montar_questao_gsm8k(exemplo)}\n'
            f'Resolução:\n{resolucao}\nResposta final: {extrair_gabarito_gsm8k(exemplo)}'
        )
    return '\n\n'.join(blocos)


# DEMONSTRAÇÕES — AQUA-RAT

def _demonstracoes_aqua_rat(exemplos):
    blocos = []
    for indice, exemplo in enumerate(exemplos, 1):
        # Recupero a justificativa traduzida, sem recorrer ao inglês.
        justificativa = str(exemplo.get('rationale_pt') or '').strip()
        if not justificativa:
            raise ValueError(f'Exemplo AQuA-RAT sem rationale_pt: {exemplo.get("id")}')
        # Apresento enunciado, alternativas, resolução e letra correta do exemplo.
        blocos.append(
            f'Exemplo {indice}:\nQuestão:\n{montar_questao_aqua_rat(exemplo)}\n'
            f'Resolução:\n{justificativa}\nResposta final: {extrair_gabarito_aqua_rat(exemplo)}'
        )
    return '\n\n'.join(blocos)


# PROMPTS MATEMÁTICOS

def prompt_cot_gsm8k(problema, exemplos):
    """CoT com demonstrações reais do train e problema atual de qualquer split."""
    if not exemplos:
        raise ValueError('CoT GSM8K precisa de exemplos do train.')
    # Solicito cálculos intermediários e padronizo a última linha para extração.
    return f'''Você resolve problemas matemáticos. Observe os exemplos com resoluções intermediárias.

{_demonstracoes_gsm8k(exemplos)}

Agora resolva um NOVO problema. Explique os cálculos necessários, verifique as unidades e apresente o resultado.

Problema:
{montar_questao_gsm8k(problema)}

Termine obrigatoriamente com uma linha no formato:
Resposta final: número'''.strip()


def prompt_cot_aqua_rat(problema, exemplos):
    """CoT objetivo para AQuA-RAT; compartilhado com Self-Consistency.

    O gabarito da questão avaliada nunca é enviado ao modelo.
    """
    if not exemplos:
        raise ValueError('CoT AQuA-RAT precisa de exemplos do train.')
    # Oriento uma resolução breve para reduzir repetições e tentativas improdutivas.
    # Mantenho as regras originais, pois fazem parte da configuração experimental.
    return f'''Você resolve questões matemáticas de múltipla escolha.
Observe as demonstrações resolvidas e use-as apenas como exemplos do método.

{_demonstracoes_aqua_rat(exemplos)}

Resolva a NOVA questão abaixo de modo objetivo.

REGRAS DE RESOLUÇÃO:
1. Identifique os dados relevantes e escolha UMA estratégia matemática adequada.
2. Mostre somente as operações necessárias, sem repetir cálculos já feitos.
3. Se uma tentativa não avançar, não recomece a mesma conta nem teste valores indefinidamente: use uma relação matemática mais direta ou verifique as alternativas.
4. Compare o resultado com as opções A, B, C, D e E e encerre com uma única alternativa.
5. Evite copiar o enunciado, listar hipóteses repetidas, abrir novas tentativas após obter um resultado ou continuar explicando depois da conclusão.
6. Se não conseguir resolver integralmente, escolha a alternativa mais sustentada pelos cálculos disponíveis; não invente operações ou valores.

Questão:
{montar_questao_aqua_rat(problema)}

Apresente a resolução de forma breve e finalize OBRIGATORIAMENTE com:
Resposta final: X

Substitua X por uma única letra de A a E. Não escreva nada após a resposta final.'''.strip()


# PROMPT — CENSO ESCOLAR

def prompt_cot_censo(questao, contexto, exemplos, contextos_exemplos, raciocinios_exemplos,
                     consultas_exemplos=None):
    # Exijo demonstrações e verifico novamente a separação da questão avaliada.
    if not exemplos:
        raise ValueError('CoT Censo precisa de demonstrações.')
    ids_exemplos = {str(e['id']) for e in exemplos}
    if str(questao['id']) in ids_exemplos:
        raise ValueError('Uma demonstração do Censo não pode ser avaliada.')
    blocos = []
    for indice, exemplo in enumerate(exemplos, 1):
        # Padronizo o ID como texto para acessar os dicionários auxiliares.
        identificador = str(exemplo['id'])
        resposta = str(exemplo.get('resposta_esperada') or '').strip()
        raciocinio = str(raciocinios_exemplos.get(identificador) or '').strip()
        # Exijo tanto o gabarito quanto o raciocínio previamente elaborado.
        if not resposta or not raciocinio:
            raise ValueError(f'Demonstração incompleta: {identificador}')
        consultas = ''
        # Quando recebo consultas, exijo evidências para cada demonstração.
        if consultas_exemplos is not None:
            consultas = str(consultas_exemplos.get(identificador) or '').strip()
            if not consultas:
                raise ValueError(f'Demonstração do Censo sem consultas SQL: {identificador}')
            consultas += '\n'
        # Reúno contexto, consultas executadas, raciocínio e resposta do exemplo.
        blocos.append(
            f'Exemplo {indice}:\n'
            f'{montar_questao_censo(exemplo, contextos_exemplos[identificador])}\n'
            f'{consultas}'
            f'Resolução passo a passo:\n{raciocinio}\n'
            f'Resposta final: {resposta}'
        )
    demonstracoes = '\n\n'.join(blocos)
    # Envio somente a pergunta e o contexto da nova questão, sem seu gabarito.
    return f"""Você analisa os microdados do Censo Escolar 2025.
Observe os exemplos resolvidos passo a passo, com consultas reais ao CSV.
Não invente valores nem use respostas de referência de outras questões.

{demonstracoes}

Agora resolva uma NOVA questão, formulando consultas SQL sobre os microdados, sem receber somas prontas.
Explique as etapas relevantes e apresente o resultado solicitado.

{montar_questao_censo(questao, contexto)}

Termine com uma linha iniciada por:
Resposta final:""".strip()
