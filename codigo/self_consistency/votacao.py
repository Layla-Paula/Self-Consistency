"""Votação por frequência e normalização determinística para o Censo"""
from collections import Counter
import json
import re
import unicodedata

# VOTAÇÃO POR FREQUÊNCIA — GSM8K E AQUA-RAT

def voto_majoritario(respostas, normalizar_voto=None):
    # Descarto valores ausentes e textos vazios, preservando a ordem
    validas = [str(r).strip() for r in respostas if r is not None and str(r).strip()]
    if not validas:
        # Retorno a estrutura padrão mesmo quando não há votos
        return {"vencedora": "", "votos": 0, "distribuicao": {},
                "houve_empate": False, "total_respostas_validas": 0,
                "metodo_votacao": "frequencia_primeira_geracao"}
    # Construo as chaves que serão contadas, com normalização opcional
    chaves = []
    for resposta in validas:
        if normalizar_voto is None:
            chave = resposta
        else:
            try:
                chave = str(normalizar_voto(resposta)).strip()
            except (ValueError, TypeError, OverflowError):
                # Preservo a resposta quando não consigo normalizá-la
                chave = resposta
        chaves.append(chave)
    # Conto as ocorrências e identifico todas as respostas líderes
    contagem = Counter(chaves)
    maior = max(contagem.values())
    vencedoras = [chave for chave, votos in contagem.items() if votos == maior]
    # Desempato pela primeira geração entre as líderes, não pela primeira geral.
    vencedora = next(chave for chave in chaves if chave in vencedoras)
    return {"vencedora": vencedora, "votos": maior, "distribuicao": dict(contagem),
            "houve_empate": len(vencedoras) > 1, "total_respostas_validas": len(validas),
            "metodo_votacao": "frequencia_primeira_geracao"}

# NORMALIZAÇÃO TEXTUAL E NUMÉRICA — CENSO

def _canonico(texto):
    # Converto a caixa e decomponho caracteres Unicode para separar acentos.
    texto = unicodedata.normalize("NFKD", str(texto).casefold())
    # Removo marcas combinantes, como os acentos decompostos.
    texto = "".join(caractere for caractere in texto if not unicodedata.combining(caractere))
    # Reduzo espaços repetidos e retiro pontuação apenas das extremidades.
    return " ".join(texto.split()).strip(" .;")


def _numero_unico(texto):
    from codigo.utils import normalizar_numero
    texto = str(texto).strip()
    # Exijo que todo o texto seja compatível com um número ou percentual.
    if not re.fullmatch(r"-?\d[\d., ]*%?", texto):
        return None
    try:
        valor = normalizar_numero(texto.rstrip("%").strip())
        # Rejeito valores não finitos.
        if not abs(valor) < float("inf"):
            return None
        # Distingo percentuais de números absolutos e padronizo a representação.
        prefixo = "percentual:" if texto.endswith("%") else "numero:"
        return prefixo + format(valor, ".12g")
    except (ValueError, TypeError, OverflowError):
        return None

# AUXILIARES DE EXTRAÇÃO DE ÍNDICE — NÃO USADOS NA VOTAÇÃO ATUAL

def _json_objeto(texto):
    # Tento interpretar o texto inteiro como JSON.
    texto = str(texto or "").strip()
    try:
        return json.loads(texto)
    except (ValueError, TypeError):
        pass
    # Se necessário, procuro um objeto delimitado por chaves dentro do texto.
    encontrado = re.search(r"\{[\s\S]*?\}", texto)
    if encontrado:
        try:
            return json.loads(encontrado.group())
        except ValueError:
            pass
    return None


def _extrair_indice(texto):
    # Aceito um índice inteiro em JSON ou um número isolado.
    texto = str(texto or "").strip()
    objeto = _json_objeto(texto)
    if isinstance(objeto, dict):
        indice = objeto.get("indice")
        if type(indice) is int:
            return indice
        if isinstance(indice, str) and re.fullmatch(r"\d+", indice.strip()):
            return int(indice.strip())
        return None
    if re.fullmatch(r"\d+", texto):
        return int(texto)
    return None

# VOTAÇÃO DETERMINÍSTICA — CENSO ESCOLAR

def voto_censo_semantico(pergunta, respostas, consultar_ollama):
    # Mantenho os parâmetros pergunta e consultar_ollama por compatibilidade.
    # Não consulto o modelo nem o gabarito para decidir a vencedora.
    validas = [(indice + 1, str(resposta).strip())
               for indice, resposta in enumerate(respostas)
               if resposta is not None and str(resposta).strip()]
    if not validas:
        resultado = voto_majoritario(respostas)
        resultado["metodo_votacao"] = "censo_sem_resposta"
        return resultado
    # Tento normalizar como número; caso contrário, uso a chave textual.
    chaves = [_numero_unico(resposta) or "texto:" + _canonico(resposta)
              for _, resposta in validas]
    contagem = Counter(chaves)
    maximo = max(contagem.values())
    # Seleciono por pluralidade e preservo a ordem para desempatar.
    lideres = {chave for chave, votos in contagem.items() if votos == maximo}
    posicao = next(i for i, chave in enumerate(chaves) if chave in lideres)
    empate = len(lideres) > 1
    # Retorno o texto original da amostra, não a chave interna de contagem.
    return {"vencedora": validas[posicao][1], "votos": maximo,
            "distribuicao": dict(contagem), "houve_empate": empate,
            "total_respostas_validas": len(validas),
            "metodo_votacao": ("censo_empate_primeira_geracao" if empate
                               else "censo_pluralidade_deterministica"),
            "indice_selecionado": validas[posicao][0], "tentativas_seletor": 0}

# NORMALIZAÇÃO NUMÉRICA — GSM8K

def normalizar_voto_gsm8k(texto):
    from codigo.utils import normalizar_numero
    valor = normalizar_numero(texto)
    if not abs(valor) < float('inf'):
        raise ValueError('Número não finito.')
    # Retiro a parte decimal de inteiros e limito os demais a 12 dígitos significativos.
    return str(int(valor)) if valor.is_integer() else format(valor, '.12g')
