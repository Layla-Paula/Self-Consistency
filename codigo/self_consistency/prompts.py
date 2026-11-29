"""Self-Consistency reutiliza os prompts CoT"""
from codigo.chain_of_thought.prompts import (
    prompt_cot_gsm8k, prompt_cot_aqua_rat, prompt_cot_censo,
)

# PROMPTS COMPARTILHADOS — GSM8K E AQUA-RAT

def prompt_self_consistency_gsm8k(problema, exemplos):
    # Encaminho a questão e os exemplos para a mesma função da CoT
    return prompt_cot_gsm8k(problema, exemplos)


def prompt_self_consistency_aqua_rat(problema, exemplos):
    # Reutilizo as instruções e demonstrações, sem criar outro texto
    return prompt_cot_aqua_rat(problema, exemplos)

# PROMPT COMPARTILHADO — CENSO ESCOLAR

def prompt_self_consistency_censo(
    questao, contexto, exemplos, contextos_exemplos, raciocinios_exemplos,
    consultas_exemplos=None,
):
    # Encaminho também os contextos, raciocínios e consultas opcionais
    return prompt_cot_censo(
        questao, contexto, exemplos, contextos_exemplos, raciocinios_exemplos,
        consultas_exemplos,
    )
