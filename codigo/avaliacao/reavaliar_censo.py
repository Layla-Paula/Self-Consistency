"""Reavalio respostas já salvas do Censo sem repetir sua geração original.
O juiz auxiliar pode ser consultado durante a avaliação. Preservo o arquivo original. Ele foi desenvolvido para corrigir um problema na classificação das respostas das execuções antigas do Censo Escolar: determinados pareceres do juiz eram tratados como falhas técnicas, quando deveriam ser encaminhados para revisão humana.
"""

import copy  # Utilizo deepcopy para copiar inclusive listas e dicionários internos.
import json  # Leio e serializo os resultados estruturados.
import os  # Utilizo replace para substituir o arquivo de destino após a escrita.
from pathlib import Path  # Manipulo caminhos e percorro diretórios.

from codigo.avaliacao.avaliacao_censo import avaliar_censo

# Identifico exclusivamente a classificação antiga que desejo recuperar.
METODO_FALHA = 'falha_tecnica_avaliador'
# Ignoro arquivos auxiliares para não tratar revisões e checkpoints como execuções.
SUFIXOS_DERIVADOS = ('.progresso.json', '.auditado.json', '.revisoes.json', '.final.json')
# Restrinjo a recuperação às duas técnicas afetadas previstas neste módulo.
TECNICAS = ('chain_of_thought', 'few_shot')


# FUNÇÕES AUXILIARES

def _metricas(tecnica):
    # Reutilizo a função de métricas do executor correspondente, sem duplicar fórmulas.
    # Faço a importação apenas quando preciso recalcular os resultados.
    if tecnica == 'chain_of_thought':
        from codigo.chain_of_thought.executar_cot import metricas
    else:
        from codigo.few_shot.executar_few_shot import metricas
    # Retorno a própria função, que será chamada posteriormente.
    return metricas


def _salvar(caminho, dados):
    # Escrevo primeiro em um arquivo temporário ao lado do destino.
    temporario = Path(str(caminho) + '.tmp')
    # Preservo caracteres portugueses e uso indentação para facilitar a leitura.
    temporario.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding='utf-8')
    # Substituo o destino somente depois de concluir a escrita temporária.
    os.replace(temporario, caminho)


def _afetadas(dados):
    # Seleciono referências aos registros que satisfazem as duas condições.
    # Não recupero falhas de geração nem respostas simplesmente incorretas.
    return [q for q in dados.get('resultados', [])
            if q.get('falha_tecnica') and q.get('metodo_avaliacao') == METODO_FALHA]



# LOCALIZAÇÃO DAS EXECUÇÕES AFETADAS

def listar(pasta):
    """Execuções do Censo (CoT e Few-shot) com falhas do avaliador ainda não reavaliadas."""
    # Construo um plano de trabalho sem modificar arquivos.
    plano = []
    # Percorro as subpastas recursivamente e ordeno os caminhos.
    for arquivo in sorted(Path(pasta).rglob('*.json')):
        # Uso stem para obter o nome sem a extensão final .json.
        if arquivo.name.endswith(SUFIXOS_DERIVADOS) or arquivo.stem.endswith('_recuperacao'):
            continue
        try:
            dados = json.loads(arquivo.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            # Ignoro arquivos ilegíveis ou JSON inválido.
            continue
        # Confirmo estrutura, dataset, técnica, status e lista de resultados.
        if not (isinstance(dados, dict) and dados.get('dataset') == 'censo'
                and dados.get('tecnica') in TECNICAS
                and dados.get('status') in ('concluido', 'concluido_com_falhas')
                and isinstance(dados.get('resultados'), list)):
            continue
        n = len(_afetadas(dados))
        # Evito planejar novamente uma recuperação cujo arquivo já existe.
        if n and not arquivo.with_name(arquivo.stem + '_recuperacao.json').exists():
            plano.append({'arquivo': arquivo, 'falhas': n, 'total': len(dados['resultados'])})
    return plano



# REAVALIAÇÃO DE UMA EXECUÇÃO

def reavaliar_arquivo(arquivo, enunciados, consultar_modelo=None):
    """Cria NOME_recuperacao.json. enunciados: {id: questão do JSON do Censo}."""
    arquivo = Path(arquivo)
    original = json.loads(arquivo.read_text(encoding='utf-8'))
    # Copio toda a estrutura para não alterar os registros internos do original em memória.
    dados = copy.deepcopy(original)
    ids = []
    # ------------------------------------------------------------
    # Recuperação da avaliação de cada resposta
    # ------------------------------------------------------------
    for q in _afetadas(dados):
        # Associo a resposta salva à questão original por seu identificador textual.
        base = enunciados.get(str(q['id']))
        if base is None:
            # Interrompo se não encontro a questão: não avalio com um gabarito desconhecido.
            raise ValueError(f"Questão {q['id']} não encontrada no JSON do Censo.")
        # Reutilizo a resposta salva; o juiz auxiliar pode ser chamado pelo avaliador.
        avaliacao = avaliar_censo(base, q.get('resposta') or '', consultar_modelo)
        acertou = avaliacao['acertou']
        # Atualizo somente os campos de avaliação e registro a origem da recuperação.
        # None significa ausência de veredito definitivo, não resposta incorreta.
        q.update({
            'acertou': acertou, 'motivo': avaliacao['motivo'],
            'metodo_avaliacao': avaliacao['metodo_avaliacao'],
            # Se o campo não existir, uso a ausência de veredito como padrão.
            'revisao_necessaria': bool(avaliacao.get('revisao_necessaria', acertou is None)),
            'falha_tecnica': False,
            'reavaliada_de': METODO_FALHA,
        })
        # Copio informações auxiliares do juiz somente quando retornadas.
        for chave in ('parecer_llm', 'tentativas_avaliador'):
            if chave in avaliacao:
                q[chave] = avaliacao[chave]
        ids.append(q['id'])
    # ------------------------------------------------------------
    # Identificação e consolidação da recuperação
    # ------------------------------------------------------------
    nome = arquivo.stem + '_recuperacao'
    dados['id_execucao'] = nome
    # Registro a origem para que os relatórios possam evitar dupla contagem.
    dados['recuperacao_de'] = str(arquivo)
    # Verifico se ainda existe alguma falha técnica de qualquer tipo.
    dados['status'] = ('concluido_com_falhas' if any(q.get('falha_tecnica') for q in dados['resultados'])
                       else 'concluido')
    dados['reavaliacao_avaliador'] = {'ids': ids, 'motivo': 'parecer do juiz tratado como falha técnica'}
    # Seleciono a função de métricas e a chamo com os resultados atualizados.
    # Reutilizo o tempo histórico e a quantidade original de exemplos.
    dados['metricas'] = _metricas(dados['tecnica'])(
        dados['resultados'], dados.get('tempo_acumulado_segundos', 0.0),
        dados['parametros']['quantidade_exemplos'], 'censo')
    # Crio um destino diferente do original e retorno o caminho e os dados.
    destino = arquivo.with_name(nome + '.json')
    _salvar(destino, dados)
    return destino, dados



# RECUPERAÇÃO EM LOTE

def reavaliar_pasta(pasta, simular=False, consultar_modelo=None):
    # Primeiro identifico as execuções e apresento o plano no terminal.
    plano = listar(pasta)
    print(f'\n{len(plano)} execução(ões) do Censo com falha do avaliador em {pasta}:')
    for item in plano:
        print(f"  - {item['arquivo'].name}: {item['falhas']} questão(ões) em {item['total']}")
    # No modo simulação não carrego o avaliador auxiliar nem escrevo recuperações.
    if simular or not plano:
        if simular:
            print('\nModo simulação: nada foi alterado.')
        return plano
    from codigo.utils import carregar_censo, consultar_ollama
    # Crio um índice por ID para localizar rapidamente cada questão e seu gabarito.
    enunciados = {str(q['id']): q for q in carregar_censo()}
    # Uso a função fornecida ou, por padrão, a consulta ao Ollama.
    consultar_modelo = consultar_modelo or consultar_ollama
    for item in plano:
        destino, dados = reavaliar_arquivo(item['arquivo'], enunciados, consultar_modelo)
        m = dados['metricas']
        # Conto pendências sem confundi-las com falhas técnicas.
        pendentes = sum(q.get('acertou') is None and not q.get('falha_tecnica')
                        for q in dados['resultados'])
        print(f"  {destino.name}: {m['questoes_avaliadas']} avaliadas, "
              f"{pendentes} pendente(s), {m['falhas_tecnicas']} falha(s)")
    # Apenas informo o próximo comando; não executo a revisão humana aqui.
    print('\nProximo passo: python -m codigo.revisao_humana revisar-pasta PASTA --revisor layla')
    return plano
