"""Agente Censo: permitir que o modelo Llama 3.2 3B consulte os dados reais do Censo Escolar e o dicionário oficial do Inep antes de responder às questões.

Ele funciona como um intermediário entre o modelo de linguagem e as fontes de informação.
"""
# Uso json (biblioteca padrão) para transformar resultados das ferramentas em texto JSON.
import json
# Uso re (biblioteca padrão) para reconhecer comandos e respostas por expressões regulares.
import re
# Uso time para medir o tempo decorrido com perf_counter, um relógio monotônico.
import time
# Importo a função do meu projeto que comunica com o Ollama.
from codigo.utils import consultar_ollama

# Limito a cinco tentativas de consulta por resposta, inclusive consultas com erro.
MAX_CONSULTAS = 5
# Permito até duas chamadas adicionais para solicitar a resposta final.
MAX_REPAROS = 2


# Identifico o primeiro comando SQL; se não houver SQL, procuro uma solicitação ao dicionário.
def _comando(texto):
    # Busco um bloco delimitado por três crases e sql; re.I ignora maiúsculas e minúsculas. [\s\S]*? captura o conteúdo inclusive quebras de linha, sem avançar além do necessário.
    sql = re.search(r'```sql\s*([\s\S]*?)```', texto, re.I)
    if sql:
        # Retorno o tipo e o primeiro grupo capturado, retirando espaços das extremidades.
        return 'sql', sql.group(1).strip()
    # Uso i para ignorar caixa e m para reconhecer início e fim de cada linha; capturo o nome da variável.
    dicionario = re.search(r'(?im)^DICIONARIO\s*:\s*([A-Z][A-Z0-9_]+)\s*$', texto)
    if dicionario:
        return 'dicionario', dicionario.group(1).upper()
    # Retorno dois valores None quando não encontro comando.
    return None, None


def _comandos_no_texto(texto):
    """Lista TODOS os comandos presentes, inclusive SQL e dicionario misturados."""
    # Crio uma lista para reunir todos os comandos, não apenas o primeiro.
    comandos = []
    # Uso finditer para percorrer todas as ocorrências SQL.
    for achado in re.finditer(r'```sql\s*([\s\S]*?)```', texto or '', re.I):
        comandos.append(('sql', achado.group(1).strip()))
    # Percorro também todas as solicitações ao dicionário.
    for achado in re.finditer(r'(?im)^DICIONARIO\s*:\s*([A-Z][A-Z0-9_]+)\s*$', texto or ''):
        comandos.append(('dicionario', achado.group(1).upper()))
    return comandos


def _cortar_apos_comando(texto, tipo):
    """Guarda no histórico só o texto até o comando. O que o modelo escrever depois
    (por exemplo, um resultado inventado) não é observação e não entra no histórico."""
    if tipo == 'sql':
        achado = re.search(r'```sql\s*([\s\S]*?)```', texto, re.I)
    else:
        achado = re.search(r'(?im)^DICIONARIO\s*:\s*([A-Z][A-Z0-9_]+)\s*$', texto)
    # Recorto até o índice final do comando encontrado; se não houver ocorrência, mantenho o texto.
    return texto[:achado.end()] if achado else texto


def executar_consultas_demonstracao(sessao, exemplos):
    """Roda no CSV real as consultas de cada demonstração (campo consultas_sql do JSON).

    Devolve {id: texto}. Os resultados vêm da base e do dicionário atuais, nunca de
    números copiados à mão. Falha com mensagem clara se alguma consulta der erro."""
    # Crio um dicionário que associa cada ID ao texto das consultas reais.
    blocos = {}
    for exemplo in exemplos:
        identificador = str(exemplo['id'])
        # Uso get para buscar as consultas; se estiverem ausentes ou vazias, uso uma lista vazia.
        comandos = exemplo.get('consultas_sql') or []
        if not comandos:
            raise ValueError(
                f'Demonstração {identificador} sem consultas_sql. '
                'Execute baixar_preparar_censo.py para gerar o JSON atualizado.')
        partes = ['Consultas executadas:']
        # Uso enumerate com início em 1 para numerar as consultas.
        for numero, comando in enumerate(comandos, 1):
            comando = str(comando).strip()
            if re.match(r'(?i)^DICIONARIO\s*:', comando):
                # Divido no primeiro dois-pontos e envio somente o nome da variável.
                resultado = sessao.consultar_dicionario(comando.split(':', 1)[1].strip())
                mostrado = comando
            else:
                # Delego a execução SQL à sessão; não executo SQL diretamente neste agente.
                bruto = sessao.executar_sql(comando)
                # Seleciono apenas colunas e linhas do retorno.
                resultado = {'colunas': bruto['colunas'], 'linhas': bruto['linhas']}
                mostrado = '```sql\n' + comando + '\n```'
            # Interrompo a preparação se uma demonstração tiver erro de consulta.
            if isinstance(resultado, dict) and 'erro' in resultado:
                raise ValueError(f'Demonstração {identificador}, consulta {numero} falhou: {resultado["erro"]}')
            # Serializo o resultado preservando acentos; default=str converte objetos não serializáveis em texto.
            partes.append(f'Consulta {numero}:\n{mostrado}\nResultado: '
                          + json.dumps(resultado, ensure_ascii=False, default=str))
        # Uno as partes com quebras de linha e associo ao ID.
        blocos[identificador] = '\n'.join(partes)
    return blocos


def _extrair_resposta_final(texto):
    """Devolve o texto escrito pelo modelo depois de 'Resposta final:', sem blocos SQL,
    sem linhas DICIONARIO e sem saida FERRAMENTA. Nao inventa nada: so recorta o que o modelo escreveu."""
    # Localizo todas as ocorrências de Resposta final, com dois-pontos opcional.
    achado = list(re.finditer(r'(?i)resposta\s+final\s*:?', texto or ''))
    if not achado:
        return None
    # Uso a última ocorrência e recorto o texto posterior.
    resto = texto[achado[-1].end():]
    # Corto o texto a partir da primeira linha FERRAMENTA.
    resto = re.split(r'(?im)^\s*FERRAMENTA\s*:', resto, maxsplit=1)[0]
    # Removo blocos SQL completos.
    resto = re.sub(r'```sql[\s\S]*?```', '', resto, flags=re.I)
    # Removo linhas que solicitam o dicionário.
    resto = re.sub(r'(?im)^\s*DICIONARIO\s*:.*$', '', resto)
    # Retiro crases restantes e espaços externos.
    resto = resto.replace('```', '').strip()
    # Não aceitar outra solicitação de ferramenta como resposta.
    resto = re.split(r'(?im)^\s*(?:DICIONARIO\s*:|```sql)', resto, maxsplit=1)[0].strip()
    # Retorno None se o recorte ficar vazio.
    return resto or None


def _resposta_final_valida(texto):
    """Rejeita saída de ferramenta e histórico; não avalia a correção factual."""
    # Converto para texto e retiro espaços externos.
    texto = str(texto or '').strip()
    # Rejeito texto vazio ou iniciado por chaves ou colchetes, como saídas JSON.
    if not texto or texto[0] in '{[':
        return False
    # Rejeito linhas com marcadores de histórico ou ferramenta.
    if re.search(r'(?im)^\s*(?:ASSISTENTE|FERRAMENTA|SISTEMA|DICIONARIO)\s*:', texto):
        return False
    # Rejeito crases triplas e padrões que parecem consultas SQL.
    if re.search(r'```|\b(?:SELECT|WITH)\s+.+?\bFROM\b', texto, re.I | re.S):
        return False
    return True


def _chave(tipo, comando):
    if tipo == 'sql':
        # Normalizo espaços, ponto e vírgula final e caixa para detectar repetições; não é uma comparação semântica de SQL.
        return tipo, re.sub(r'\s+', ' ', comando).strip().rstrip(';').lower()
    # Padronizo o nome da variável em maiúsculas.
    return tipo, comando.upper()


# Coordeno uma geração completa do agente. Recebo prompt, sessão, temperatura, limite por chamada, opção de métricas e semente.
def consultar_censo_agente(prompt, sessao, temperature=0.0, num_predict=1200,
                           retornar_metricas=True, seed=None):
    # Registro o instante inicial para medir toda a operação, incluindo consultas.
    inicio = time.perf_counter()
    # Separo retornos do Ollama, consultas realizadas e transcrições de cada rodada.
    chamadas, consultas, transcricoes = [], [], []
    # Uso um conjunto para lembrar comandos já tentados, mesmo quando falham.
    vistos = set()
    # Uso outro conjunto para lembrar somente comandos bem-sucedidos.
    consultas_com_sucesso = set()
    # Inicio contadores de repetições e reparos em zero.
    repeticoes = reparos = 0
    # Ainda não tenho um motivo de encerramento.
    motivo = None
    # Inicio sem resposta final aceita.
    resposta_final = ''
    # Inicio sem evidência de consulta bem-sucedida.
    evidencia = False
    # Acrescento instruções de uso das ferramentas ao prompt original.
    instrucao = (
        '\n\nFERRAMENTAS (quando a pergunta depender de dados, consulte a fonte):\n'
        'SQL: responda SOMENTE com ```sql SELECT ... FROM matriculas ... ``` e aguarde.\n'
        'Dicionário: responda SOMENTE com DICIONARIO: NOME_VARIAVEL e aguarde.\n'
        'Para perguntas sobre significado, definicao, categorias ou inclusoes/exclusoes de uma variavel, CONSULTE PRIMEIRO O DICIONARIO; SQL nao define conceitos.\n'
        'Em consultas por UF ou por região, exclua as escolas sem esse dado: WHERE SG_UF IS NOT NULL AND TRIM(SG_UF) <> \'\' '
        '(para região, NO_REGIAO). Rankings e comparações estaduais ou regionais não incluem essas escolas; totais nacionais incluem.\n'
        'NÃO repita consultas já executadas: resultados anteriores estão no histórico.\n'
        'Quando houver evidências suficientes, responda com Resposta final: ...\n'
        'Se a fonte necessária estiver indisponível, informe isso explicitamente.\n'
        'Não invente números, não use o gabarito e não coloque SQL após a resposta final.\n'
        'Resposta final deve ser TEXTO, nunca JSON de ferramenta, tabela bruta, SQL ou histórico.\n'
    )
    # Inicio o histórico vazio para esta geração.
    historico = []

    # Defino uma função interna para chamar o modelo com o contexto atualizado.
    def chamar(extra=''):
        # Combino o prompt original com as instruções do agente.
        entrada = prompt + instrucao
        # Se já houver consultas, acrescento o histórico ao texto enviado.
        if historico:
            entrada += '\n\nHISTÓRICO DE CONSULTAS:\n' + '\n\n'.join(historico)
        # Acrescento instruções extras, usadas especialmente na finalização.
        entrada += extra
        # Só envio seed explicitamente quando foi informada; caso contrário, vale o padrão de consultar_ollama.
        opcoes = {} if seed is None else {'seed': seed}
        # Solicito sempre métricas internas, mesmo quando o chamador quer apenas a resposta.
        info = consultar_ollama(entrada, temperature=temperature,
                               num_predict=num_predict, retornar_metricas=True, **opcoes)
        # Padronizo retornos inesperados como falha técnica.
        if not isinstance(info, dict):
            info = {'resposta': None, 'erro_detalhado': 'Retorno inválido do Ollama'}
        # Guardo cada retorno para agregar métricas depois.
        chamadas.append(info)
        # Registro a rodada, o texto bruto e os tokens informados pelo Ollama.
        transcricoes.append({'rodada': len(chamadas), 'texto': info.get('resposta'),
                             'tokens_entrada': info.get('prompt_eval_count'),
                             'tokens_saida': info.get('eval_count')})
        return info

    def resposta_apoiada_em_evidencia(texto):
        """Aceita resposta com SQL repetido SOMENTE se todas as consultas citadas
        ja foram executadas com sucesso e seus resultados estao no historico.
        Nao executa SQL novo nem fabrica respostas a partir do resultado SQL.
        """
        # Extraio a candidata sem fabricar uma resposta.
        candidata = _extrair_resposta_final(texto)
        # Exijo formato válido e pelo menos uma consulta bem-sucedida.
        if not _resposta_final_valida(candidata) or not evidencia:
            return None
        # Verifico todos os comandos reconhecidos na geração.
        comandos = _comandos_no_texto(texto)
        # Rejeito se algum comando não estiver entre os executados com sucesso.
        if any(_chave(tipo, comando) not in consultas_com_sucesso
               for tipo, comando in comandos):
            return None
        return candidata

    def finalizar(extra, motivo_sucesso):
        """Pede uma resposta final explícita sem executar novas ferramentas."""
        # Uso nonlocal para atualizar variáveis da função externa, sem criar novas variáveis locais.
        nonlocal resposta_final, motivo, reparos
        # Repito enquanto houver tentativas de reparo disponíveis.
        while reparos < MAX_REPAROS:
            # Contabilizo a tentativa antes de chamar o modelo.
            reparos += 1
            info = chamar(extra)
            # Interrompo se a chamada não retornar texto.
            if info.get('resposta') is None:
                motivo = 'falha_ollama'
                return
            bruto = str(info['resposta']).strip()
            # Aplico a mesma validação de formato e evidência.
            candidata = resposta_apoiada_em_evidencia(bruto)
            # Um comando ja executado pode aparecer novamente junto da resposta.
            # Comandos novos ou que falharam continuam impedindo a finalizacao.
            if candidata:
                resposta_final = candidata
                motivo = motivo_sucesso
                return
        # Registro que nenhuma tentativa de finalização produziu resposta aceitável.
        motivo = 'finalizacao_sem_resposta'

    # Repito as rodadas até encontrar uma condição explícita de saída.
    while True:
        # Envio o prompt e o histórico atualizados ao modelo.
        info = chamar()
        texto = info.get('resposta')
        # Distingo falha técnica de uma resposta textual vazia.
        if texto is None:
            motivo = 'falha_ollama'
            break
        # Retiro espaços externos do texto gerado.
        texto = str(texto).strip()
        # Identifico o comando prioritário da rodada.
        tipo, comando = _comando(texto)

        # Se não houver comando, avalio se posso aceitar a resposta final.
        if not tipo:
            if resposta_apoiada_em_evidencia(texto):
                resposta_final = resposta_apoiada_em_evidencia(texto)
                motivo = 'resposta_com_evidencia'
            # Registro separadamente uma geração vazia.
            elif not texto:
                motivo = 'resposta_vazia'
            # Registro quando não existe evidência de consulta.
            elif not evidencia:
                motivo = 'resposta_sem_consulta'
            else:
                # Registro quando existe evidência, mas falta uma resposta no formato exigido.
                motivo = 'resposta_sem_formato_final'
            break

        # Crio uma chave padronizada para verificar repetição.
        chave = _chave(tipo, comando)
        # Bloqueio comandos já tentados, sem executar novamente.
        if chave in vistos:
            repeticoes += 1
            # A resposta so e aproveitada se TODOS os comandos citados nesta
            # geracao ja tiveram execucao bem-sucedida em rodada anterior.
            # Verifico se o texto já contém uma resposta aceitável baseada em consultas anteriores.
            resposta_repetida = resposta_apoiada_em_evidencia(texto)
            if resposta_repetida:
                resposta_final = resposta_repetida
                motivo = 'resposta_apos_consulta_repetida'
            else:
                motivo = 'consulta_repetida'
            break

        # Impeço uma nova consulta se o limite já tiver sido alcançado.
        if len(consultas) >= MAX_CONSULTAS:
            motivo = 'limite_consultas'
            break

        # Marco a consulta como tentada antes de executá-la.
        vistos.add(chave)
        try:
            # Escolho o método da sessão de acordo com o tipo de comando.
            resultado = (sessao.executar_sql(comando) if tipo == 'sql'
                         else sessao.consultar_dicionario(comando))
        # Converto exceções em um resultado de erro para registrar no histórico.
        except Exception as erro:
            resultado = {'erro': f'{type(erro).__name__}: {erro}'}
        # Guardo o comando, o tipo e o resultado real.
        consultas.append({'tipo': tipo, 'comando': comando, 'resultado': resultado})
        # Considero sucesso um dicionário sem a chave erro; isso não prova relevância factual.
        sucesso = isinstance(resultado, dict) and 'erro' not in resultado
        if sucesso:
            # Marco que existe ao menos uma consulta bem-sucedida.
            evidencia = True
            consultas_com_sucesso.add(chave)
        # Acrescento ao histórico o comando e a observação real, sem o texto posterior ao comando.
        historico.append('ASSISTENTE:\n' + _cortar_apos_comando(texto, tipo) + '\nFERRAMENTA:\n' +
                         json.dumps(resultado, ensure_ascii=False, default=str))

        # A resposta escrita junto de um comando novo é ignorada (foi escrita antes de ver o
        # resultado). O laço continua: na próxima rodada o modelo já vê a observação real
        # e pode responder ou consultar de novo.
        # Ao atingir cinco consultas, saio do laço para tentar finalizar.
        if len(consultas) >= MAX_CONSULTAS:
            motivo = 'limite_consultas'
            break

    # A resposta final deve vir após evidência real; não fabricar resposta a
    # partir de resultados SQL, nem tratar comandos como resposta textual.
    # Tento reparar apenas os motivos listados e quando ainda não há resposta aceita.
    if motivo in ('consulta_repetida', 'limite_consultas',
                  'resposta_sem_formato_final', 'resposta_vazia') and not resposta_final:
        # Se houve repetição, aviso o modelo de que a consulta foi bloqueada.
        if motivo == 'consulta_repetida':
            historico.append('SISTEMA: consulta repetida bloqueada. NÃO execute novamente: ' + comando)
        # Só solicito finalização se houver evidência.
        if evidencia:
            finalizar(
                '\n\nAGORA É OBRIGATÓRIO FINALIZAR. Não peça ferramentas, não repita SQL, '
                'não escreva DICIONARIO:. Escreva apenas: Resposta final: ... usando '
                'exclusivamente os resultados reais no histórico. Se insuficientes, '
                'diga explicitamente que os dados consultados não permitem responder.',
                'resposta_apos_finalizacao',
            )
        else:
            # Sem evidência, registro a impossibilidade de finalizar pelo critério do agente.
            motivo = 'finalizacao_sem_evidencia'

    # Preserva TODAS as gerações, inclusive as rejeitadas e as que contêm SQL.
    # Reúno textos brutos diferentes da resposta final; isso pode incluir a geração que originou a resposta aceita.
    texto_descartado = '\n\n'.join(
        f"[rodada {t['rodada']}]\n{t['texto']}" for t in transcricoes
        if t['texto'] is not None and t['texto'] != resposta_final
    )
    # Uso o último retorno como base para os campos da saída.
    ultima = chamadas[-1] if chamadas else {}
    # Crio uma cópia superficial do dicionário para não alterar o original.
    saida = dict(ultima)
    # Converto as durações informadas em números, usando zero quando ausentes.
    duracoes = [float(c.get('tempo_total_segundos') or 0) for c in chamadas]
    # Calculo médias ponderadas pela duração de cada chamada.
    def media_ponderada(chave):
        # Uso zip para associar cada retorno à duração correspondente; ignoro métricas ausentes e durações não positivas.
        pares = [(float(c[chave]), d) for c, d in zip(chamadas, duracoes)
                 if c.get(chave) is not None and d > 0]
        # Divido a soma de valor vezes duração pela soma das durações válidas e arredondo para duas casas.
        return round(sum(v * d for v, d in pares) / sum(d for _, d in pares), 2) if pares else None
    # Reúno os picos de RAM disponíveis para obter o maior.
    picos = [c['ram_ollama_pico_mib'] for c in chamadas if c.get('ram_ollama_pico_mib') is not None]
    # Atualizo a saída com métricas agregadas de todas as rodadas.
    saida.update({
        # Retorno None se a última chamada falhou; caso contrário, retorno a resposta aceita ou texto vazio.
        'resposta': resposta_final if ultima.get('resposta') is not None else None,
        # Preservo os textos brutos para auditoria.
        'texto_descartado': texto_descartado,
        # Guardo a transcrição completa de cada rodada.
        'transcricoes_censo': transcricoes,
        # Registro a razão do encerramento.
        'motivo_encerramento_censo': motivo,
        # Informo se alguma consulta teve sucesso.
        'evidencia_consultada': evidencia,
        # Preservo os comandos e resultados das ferramentas.
        'consultas_censo': consultas,
        # Conto as chamadas ao modelo, não as consultas.
        'rodadas_censo': len(chamadas),
        # Conto as repetições bloqueadas.
        'consultas_repetidas_bloqueadas': repeticoes,
        # Conto consultas SQL sem erro.
        'sql_executadas': sum(c['tipo'] == 'sql' and 'erro' not in c['resultado'] for c in consultas),
        # Conto consultas ao dicionário sem erro.
        'dicionario_consultado': sum(c['tipo'] == 'dicionario' and 'erro' not in c['resultado'] for c in consultas),
        # Somo os tokens de entrada de todas as chamadas, incluindo históricos reenviados.
        'tokens_entrada': sum(c.get('prompt_eval_count') or 0 for c in chamadas),
        # Somo os tokens de saída de todas as chamadas.
        'tokens_saida': sum(c.get('eval_count') or 0 for c in chamadas),
        # Mantenho também os nomes de campos originais do Ollama com os totais agregados.
        'prompt_eval_count': sum(c.get('prompt_eval_count') or 0 for c in chamadas),
        'eval_count': sum(c.get('eval_count') or 0 for c in chamadas),
        # Meço o tempo de ponta a ponta, não apenas a soma das chamadas ao modelo.
        'tempo_total_segundos': round(time.perf_counter() - inicio, 3),
        # Calculo a média de CPU ponderada pela duração.
        'cpu_ollama_percentual': media_ponderada('cpu_ollama_percentual'),
        # Seleciono o maior pico de RAM registrado.
        'ram_ollama_pico_mib': max(picos) if picos else None,
        # Calculo a média de RAM ponderada pela duração.
        'ram_ollama_media_mib': media_ponderada('ram_ollama_media_mib'),
        # Somo as quantidades de amostras de monitoramento.
        'amostras_monitoramento': sum(c.get('amostras_monitoramento') or 0 for c in chamadas),
    })
    # Retorno o dicionário completo ou somente a resposta, conforme a opção recebida.
    return saida if retornar_metricas else saida['resposta']
