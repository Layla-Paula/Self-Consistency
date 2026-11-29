"""Teste EXPLORATÓRIO de juiz de consenso (estilo Universal Self-Consistency, Chen et al., 2023).

Não faz parte do método principal do trabalho. Aplica, sobre as gerações JÁ SALVAS da
Self-Consistency do Censo, um juiz (o mesmo llama3.2:3b, temperatura 0) que escolhe entre as
respostas extraídas de cada questão. Nenhuma geração é refeita e nenhum arquivo existente é
alterado: o resultado vai para uma pasta nova (usc_exploratorio).

Fluxo por questão:
  1. todas as respostas equivalentes (mesma chave da votação: número normalizado ou texto canônico) -> não há o que julgar; mantém a votação;
  2. respostas diferentes -> o juiz escolhe uma (1 chamada, até 3 tentativas se a saída for ilegível);
  3. se a escolhida é equivalente à da votação -> nada muda;
  4. se muda -> a resposta escolhida é avaliada pelas mesmas rubricas do trabalho; quando a rubrica
     não decide, a questão fica PENDENTE para revisão humana (acertou=None).
A comparação com a votação usa o veredito final já revisado (.final.json), quando existir.
"""
# Utilizo argparse para receber opções pelo terminal.
import argparse
# Leio e salvo os registros estruturados em JSON.
import json
# Utilizo os.replace para publicar o JSON temporário.
import os
# Uso expressões regulares para extrair o índice escolhido.
import re
# Exibo detalhes das exceções para diagnosticar falhas.
import traceback
# Utilizo normalização Unicode na função auxiliar _norm, sem chamada interna neste módulo.
import unicodedata
# Manipulo caminhos sem concatenar separadores manualmente.
from pathlib import Path

# Reutilizo o avaliador objetivo do Censo.
from codigo.avaliacao.avaliacao_censo import avaliar_censo
# Reutilizo exatamente as funções de equivalência da votação principal.
from codigo.self_consistency.votacao import _canonico, _numero_unico

# Ignoro arquivos auxiliares para não tratá-los como novas execuções.
SUFIXOS_DERIVADOS = ('.progresso.json', '.auditado.json', '.revisoes.json', '.final.json')
# Separo os resultados exploratórios dos resultados principais.
PASTA_SAIDA = 'usc_exploratorio'



# NORMALIZAÇÃO AUXILIAR

def _norm(texto):
    # Decomponho caracteres e descarto caracteres não ASCII; esta função não é usada internamente.
    texto = unicodedata.normalize('NFKD', str(texto or '')).encode('ascii', 'ignore').decode()
    # Removo espaços e converto para minúsculas.
    return re.sub(r'\s+', '', texto.lower())



# EQUIVALÊNCIA DAS RESPOSTAS

def _chave(texto):
    """Mesma equivalência da votação do trabalho: número único normalizado ou texto canônico."""
    # Priorizo a chave numérica; caso não exista, uso a representação textual canônica.
    return _numero_unico(texto) or 'texto:' + _canonico(texto)



# PROMPT DO JUIZ

def montar_prompt(pergunta, respostas):
    """Prompt de seleção por consenso, sem gabarito."""
    # Numero as respostas a partir de 1 e separo cada bloco por duas quebras de linha.
    blocos = '\n\n'.join(f'Resposta {i}: {r}' for i, r in enumerate(respostas, 1))
    # Envio somente pergunta e candidatas, sem fornecer o gabarito.
    return (f'Gerei as respostas abaixo para a pergunta a seguir.\n\nPergunta: {pergunta}\n\n{blocos}\n\n'
            'Escolha a resposta mais consistente, isto é, a que concorda com a maioria das demais. '
            f'Responda apenas no formato: "A resposta mais consistente é a Resposta X", com X de 1 a {len(respostas)}.')



# EXTRAÇÃO DA ESCOLHA

def ler_escolha(texto, n):
    """Número da resposta escolhida (1..n) ou None."""
    # Procuro a palavra resposta seguida de um número, ignorando maiúsculas.
    achados = re.findall(r'(?i)resposta\s*(\d+)', str(texto or ''))
    # Se não encontro o formato esperado, procuro números isolados.
    if not achados:
        achados = re.findall(r'\b(\d+)\b', str(texto or ''))
    # Aceito somente o último número encontrado, se estiver dentro do intervalo permitido.
    if achados and 1 <= int(achados[-1]) <= n:
        return int(achados[-1])
    return None



# CONSULTA AO JUIZ

def escolher(pergunta, respostas, consultar_modelo):
    """Chama o juiz até 3 vezes; retorna (índice 0-based ou None, saída bruta, tentativas)."""
    # Construo o mesmo prompt para todas as tentativas.
    prompt = montar_prompt(pergunta, respostas)
    bruta = ''
    # Limito a três chamadas lógicas; a função de consulta pode ter suas próprias retentativas.
    for tentativa in range(1, 4):
        # Uso temperatura zero e limite de 60 tokens de saída; não acumulo as métricas retornadas.
        info = consultar_modelo(prompt, temperature=0, num_predict=60, retornar_metricas=True)
        # Aceito tanto um dicionário de retorno quanto uma resposta textual.
        bruta = (info or {}).get('resposta') if isinstance(info, dict) else info
        # Interpreto o número retornado pelo juiz.
        escolha = ler_escolha(bruta, len(respostas))
        if escolha:
            # Converto a numeração humana para índice Python, que começa em zero.
            return escolha - 1, bruta, tentativa
    # Se nenhuma tentativa for interpretável, devolvo ausência de escolha.
    return None, bruta, 3



# LOCALIZAÇÃO DAS EXECUÇÕES

def listar(pasta):
    """SC do Censo concluídas (usa o original; o .final.json só fornece o veredito revisado)."""
    achadas = []
    # Percorro recursivamente os JSON em ordem de caminho.
    for arq in sorted(Path(pasta).rglob('*.json')):
        # Excluo derivados e recuperações, mantendo as execuções originais.
        if arq.name.endswith(SUFIXOS_DERIVADOS) or arq.stem.endswith('_recuperacao'):
            continue
        try:
            # Leio o JSON em UTF-8; arquivos ilegíveis são ignorados.
            d = json.loads(arq.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        # Valido dataset, técnica, status e estrutura dos resultados.
        if (isinstance(d, dict) and d.get('dataset') == 'censo' and d.get('tecnica') == 'self_consistency'
                and d.get('status') in ('concluido', 'concluido_com_falhas')
                and isinstance(d.get('resultados'), list)):
            achadas.append(arq)
    return achadas



# VEREDITOS DA VOTAÇÃO ORIGINAL

def _veredito_votacao(arquivo, dados):
    """{id: True/False/None} da votação, preferindo o .final.json (revisado)."""
    # Procuro o arquivo de revisão final ao lado do original.
    final = arquivo.with_name(arquivo.stem + '.final.json')
    # Dou prioridade aos vereditos finais quando o arquivo existe.
    if final.exists():
        f = json.loads(final.read_text(encoding='utf-8'))
        return {str(q['id']): q.get('veredito_final') for q in f.get('resultados', [])}, True
    # Sem arquivo final, utilizo as classificações originais.
    return {str(q['id']): q.get('acertou') for q in dados['resultados']}, False


# APLICAÇÃO DO TESTE EXPLORATÓRIO

def aplicar(arquivo, enunciados, consultar_modelo):
    arquivo = Path(arquivo)
    dados = json.loads(arquivo.read_text(encoding='utf-8'))
    # Recupero o mapa de vereditos e a indicação de existência do arquivo final.
    votacao, revisado = _veredito_votacao(arquivo, dados)
    linhas = []
    # Analiso cada registro experimental separadamente.
    for q in dados['resultados']:
        # Excluo exemplos e falhas técnicas.
        if q.get('usada_como_exemplo') or q.get('falha_tecnica'):
            continue
        # Padronizo o identificador como texto.
        qid = str(q['id'])
        # Localizo a questão original pelo ID; um ID ausente gera KeyError.
        base = enunciados[qid]
        # Recupero as respostas extraídas não vazias; str(None) é uma ressalva deste filtro.
        respostas = [r for r in (q.get('respostas_extraidas') or []) if str(r).strip()]
        # Inicializo o registro assumindo que a escolha e o veredito da votação serão mantidos.
        linha = {'id': qid, 'n_respostas': len(respostas), 'votacao_acertou': votacao.get(qid),
                 'resposta_votacao': q.get('resposta'), 'juiz_chamado': False, 'mudou': False, 'todas_diferentes': False,
                 'usc_acertou': votacao.get(qid), 'pendente_revisao': False}
        # Normalizo as candidatas para comparar equivalência, não correção.
        chaves = [_chave(r) for r in respostas]
        # Marco quando há pelo menos duas candidatas e nenhuma chave se repete.
        linha['todas_diferentes'] = len(respostas) >= 2 and len(set(chaves)) == len(chaves)
        # Só consulto o juiz quando existem pelo menos duas respostas e mais de uma chave.
        if len(respostas) >= 2 and len(set(chaves)) > 1:
            # Recupero o enunciado sem acrescentar o gabarito.
            pergunta = base.get('pergunta') or base.get('enunciado')
            # Recebo índice, saída textual e quantidade de tentativas.
            i, bruta, tentativas = escolher(pergunta, respostas, consultar_modelo)
            # Registro a consulta mesmo quando não há escolha válida.
            linha.update(juiz_chamado=True, saida_juiz=bruta, tentativas_juiz=tentativas)
            # Mantenho a votação quando o juiz não fornece índice válido.
            if i is None:
                linha['observacao'] = 'juiz sem escolha válida; mantida a votação'
            else:
                # Recupero a candidata original pelo índice escolhido.
                linha['resposta_juiz'] = respostas[i]
                # Só reavalio se a escolha não for equivalente à resposta da votação.
                if _chave(respostas[i]) != _chave(q.get('resposta')):
                    # a rubrica dispensa o juiz da correção; sem rubrica, fica para revisão humana
                    # Desativo o juiz de avaliação passando None; casos inconclusivos ficam pendentes.
                    av = avaliar_censo(base, respostas[i], None)
                    # Registro a alteração, o veredito e o critério utilizado.
                    linha.update(mudou=True, usc_acertou=av['acertou'],
                                 pendente_revisao=av['acertou'] is None,
                                 criterio_usc=av.get('motivo'), metodo_usc=av.get('metodo_avaliacao'))
        # Preservo uma linha por questão elegível, inclusive quando não consulto o juiz.
        linhas.append(linha)
    return {'arquivo': str(arquivo), 'revisado_humano': revisado, 'linhas': linhas,
            'parametros': dados.get('parametros', {}), 'resumo': resumir(linhas)}



# CONSOLIDAÇÃO DOS RESULTADOS

def resumir(linhas):
    # Uso todas as linhas elegíveis como denominador.
    n = len(linhas)
    # Conto pendências marcadas pelo teste; pendências herdadas podem não entrar nesta contagem.
    pend = sum(l['pendente_revisao'] for l in linhas)
    # Conto somente vereditos explicitamente True da votação.
    acertos_v = sum(l['votacao_acertou'] is True for l in linhas)
    # Conto somente vereditos explicitamente True da USC.
    acertos_u = sum(l['usc_acertou'] is True for l in linhas)
    # Calculo percentuais com uma casa decimal; a USC fica sem percentual se houver pendência marcada.
    return {'questoes': n, 'todas_diferentes': sum(l['todas_diferentes'] for l in linhas),
            'juiz_chamado': sum(l['juiz_chamado'] for l in linhas),
            'mudaram': sum(l['mudou'] for l in linhas), 'pendentes': pend,
            'acertos_votacao': acertos_v, 'acertos_usc': acertos_u,
            'acuracia_votacao': round(100 * acertos_v / n, 1) if n else None,
            'acuracia_usc': round(100 * acertos_u / n, 1) if n and not pend else None}



# RELATÓRIO MARKDOWN

def relatorio_md(res):
    # Recupero os contadores já calculados.
    r = res['resumo']
    # Apresento os parâmetros da geração original, não os do juiz.
    p = res['parametros']
    # Monto as linhas do Markdown com resumo e cabeçalho.
    t = [f"# Teste exploratório: juiz de consenso na SC do Censo\n",
         f"Arquivo: `{Path(res['arquivo']).name}` · temperatura {p.get('temperatura')}, "
         f"{p.get('n_amostras')} amostras, {p.get('maximo_tokens_resposta')} tokens\n",
         f"- Questões: {r['questoes']}; sem nenhuma resposta repetida (votação cai na 1ª geração): {r['todas_diferentes']}; juiz chamado em {r['juiz_chamado']} (respostas divergentes)",
         f"- Escolha do juiz diferente da votação em {r['mudaram']}; pendentes de revisão: {r['pendentes']}",
         f"- Acertos: votação {r['acertos_votacao']} ({r['acuracia_votacao']}%), "
         f"juiz {r['acertos_usc']} ({r['acuracia_usc'] if r['acuracia_usc'] is not None else 'após revisar pendentes'}%)\n",
         '| Questão | Votação | Juiz | Votação acertou | Juiz acertou |', '|---|---|---|---|---|']
    # Percorro os registros individuais para mostrar as alterações.
    for l in res['linhas']:
        # Incluo na tabela apenas as escolhas diferentes da votação.
        if l['mudou']:
            # Traduzo True, False e None em rótulos legíveis.
            sim = {True: 'sim', False: 'não', None: 'PENDENTE'}
            # Limito cada resposta exibida a 50 caracteres; o JSON mantém o conteúdo completo.
            t.append(f"| {l['id']} | {str(l['resposta_votacao'])[:50]} | {str(l.get('resposta_juiz'))[:50]} | "
                     f"{sim[l['votacao_acertou']]} | {sim[l['usc_acertou']]} |")
    t.append('\nExploratório: só altera a escolha entre respostas já geradas; não substitui a votação do método.')
    # Uno as linhas com quebras de linha.
    return '\n'.join(t) + '\n'



# INTERFACE E EXPORTAÇÃO

def principal():
    # Uso a primeira linha da documentação como descrição do comando.
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    # Aceito uma pasta posicional opcional.
    ap.add_argument('pasta', nargs='?', default='resultados')
    # Permito escolher outro diretório de saída.
    ap.add_argument('--saida', default=None, help=f'padrão: PASTA/{PASTA_SAIDA}')
    # Permito repetir testes já exportados.
    ap.add_argument('--refazer', action='store_true', help='repete execuções que já têm saída')
    # Permito listar arquivos sem consultar o modelo.
    ap.add_argument('--simular', action='store_true', help='só lista, sem chamar o modelo')
    # Interpreto os argumentos do terminal.
    args = ap.parse_args()
    # Construo a lista de execuções elegíveis.
    arquivos = listar(args.pasta)
    print(f'{len(arquivos)} execução(ões) de SC do Censo encontradas.')
    for a in arquivos:
        print('  -', a.name)
    # Encerro antes de carregar o dataset ou consultar o modelo.
    if args.simular or not arquivos:
        return
    # Importo as funções de carregamento e consulta apenas quando necessárias.
    from codigo.utils import carregar_censo, consultar_ollama
    # Indexo as questões pelo ID para acesso direto.
    enunciados = {str(q['id']): q for q in carregar_censo()}
    # Defino a pasta de saída personalizada ou padrão.
    saida = Path(args.saida or Path(args.pasta) / PASTA_SAIDA)
    # Crio a pasta e seus ancestrais quando necessário.
    saida.mkdir(parents=True, exist_ok=True)
    # Inicializo contadores e lista de erros.
    feitas, puladas, erros = 0, 0, []
    # Percorro as execuções numerando o progresso a partir de um.
    for n, a in enumerate(arquivos, 1):
        # Uso o nome sem extensão como base dos arquivos de saída.
        base = saida / a.stem
        # Evito repetir um teste com JSON existente, salvo quando solicitado.
        if Path(str(base) + '.json').exists() and not args.refazer:
            puladas += 1
            print(f'[{n}/{len(arquivos)}] {a.name}: já feita, pulada (use --refazer para repetir)')
            continue
        try:
            # Executo a seleção exploratória sobre as respostas salvas.
            res = aplicar(a, enunciados, consultar_ollama)
        # Registro falhas da aplicação e continuo para a próxima execução.
        except Exception as erro:
            erros.append(a.name)
            print(f'[{n}/{len(arquivos)}] {a.name}: ERRO {type(erro).__name__}: {erro}')
            # Exibo a pilha de chamadas para diagnóstico.
            traceback.print_exc()
            continue
        # Preparo o caminho temporário do JSON.
        tmp = Path(str(base) + '.json.tmp')
        # Serializo os dados com acentos e indentação.
        tmp.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding='utf-8')
        # Substituo o destino pelo JSON completo.
        os.replace(tmp, str(base) + '.json')
        # Escrevo o Markdown separadamente; essa escrita não é atômica.
        Path(str(base) + '.md').write_text(relatorio_md(res), encoding='utf-8')
        # Contabilizo a execução exportada.
        feitas += 1
        print(f"[{n}/{len(arquivos)}] {a.name}: {res['resumo']}")
    print(f'\nResumo: {feitas} feita(s), {puladas} já feita(s), {len(erros)} com erro, '
          f'{len(arquivos) - feitas - puladas - len(erros)} restante(s).')
    for nome in erros:
        print('  erro em', nome)
    print(f'\nSaída em {saida}. Revise as questões PENDENTE nos .md antes de citar números.')


# Executo a interface somente quando o módulo é iniciado diretamente.
if __name__ == '__main__':
    principal()
