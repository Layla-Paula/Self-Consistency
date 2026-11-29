"""Consolida os três relatórios experimentais já gerados, sem recalcular dados
"""


import argparse
# Utilizo json para transformar os relatórios textuais em objetos Python.
import json
# Utilizo Path para construir caminhos sem concatenar separadores manualmente.
from pathlib import Path

# Parto do caminho absoluto deste módulo e subo até a raiz do projeto.
RAIZ = Path(__file__).resolve().parents[2]
# Associo os identificadores internos aos nomes curtos exibidos na tabela.
ROTULO = {'few_shot': 'Few-shot', 'chain_of_thought': 'CoT', 'self_consistency': 'SC'}



# CONSOLIDAÇÃO DOS RELATÓRIOS

def consolidar(pasta):
    # Converto a entrada em Path para utilizar o operador / na construção dos caminhos.
    pasta = Path(pasta)
    # Armazeno um relatório por dataset, sem misturar suas métricas.
    relatorios = {}
    # Percorro os três datasets em uma ordem fixa de apresentação.
    for dataset in ('gsm8k', 'aqua_rat', 'censo'):
        # Procuro primeiro na subpasta específica do dataset.
        caminho = pasta / dataset / f'comparacao_{dataset}.json'
        # Se o caminho padrão não existir, aceito o arquivo diretamente na pasta.
        if not caminho.exists():
            caminho = pasta / f'comparacao_{dataset}.json'
        # Carrego somente os relatórios encontrados; não exijo os três para prosseguir.
        if caminho.exists():
            # Leio em UTF-8 e converto o JSON em um objeto Python indexado pelo dataset.
            relatorios[dataset] = json.loads(caminho.read_text(encoding='utf-8'))
    # Interrompo a consolidação se nenhum relatório estiver disponível.
    if not relatorios:
        raise FileNotFoundError(f'Nenhum comparacao_<dataset>.json em {pasta}')

    # ------------------------------------------------------------
    # Construção da tabela Markdown
    # ------------------------------------------------------------
    # Inicio uma lista de linhas com título, cabeçalho e alinhamento das colunas.
    # Os dois-pontos à direita dos traços alinham as colunas numéricas à direita.
    linhas = ['# Síntese experimental do TCC', '',
             '| Dataset | Técnica | Questões válidas | Acertos | Acurácia | Pendentes | Tempo médio (s) |',
             '|---|---|---:|---:|---:|---:|---:|']
    # Recupero simultaneamente a chave (dataset) e o relatório correspondente.
    for dataset, rel in relatorios.items():
        # Percorro apenas as técnicas presentes no bloco de acurácia do relatório.
        for tecnica, r in rel['acuracia'].items():
            # Busco os custos da mesma técnica; uso um dicionário vazio se ela estiver ausente.
            custo = rel['custo'].get(tecnica, {})
            # Converto a proporção em porcentagem com duas casas, sem recalcular acertos.
            # Se a acurácia for None ou estiver ausente, exibo Pendente, não zero.
            ac = f'{r["acuracia"] * 100:.2f}%' if r.get('acuracia') is not None else 'Pendente'
            # Recupero o tempo médio já calculado, em segundos.
            tempo = custo.get('tempo_medio_s')
            # Acrescento uma linha completa: formato o tempo se disponível; caso contrário,
            # uso um travessão. A expressão condicional escolhe entre as duas linhas inteiras.
            linhas.append(f'| {dataset} | {ROTULO[tecnica]} | {r["avaliadas"]} | {r["acertos"]} | '
                         f'{ac} | {r["pendentes"]} | {tempo:.2f}' + ' |' if tempo is not None else
                         f'| {dataset} | {ROTULO[tecnica]} | {r["avaliadas"]} | {r["acertos"]} | '
                         f'{ac} | {r["pendentes"]} | — |')

    # ------------------------------------------------------------
    # Limitações e avisos metodológicos
    # ------------------------------------------------------------
    # Acrescento orientações fixas para evitar interpretações indevidas da síntese.
    linhas += ['', '## Limitações de interpretação', '',
              '- Não agregar diretamente questões dos três datasets sem justificar pesos e diferenças de tarefa.',
              '- Resultados com revisão humana pendente não representam acurácia definitiva.',
              '- Comparações estatísticas devem usar somente questões comuns e decisões definitivas.',
              '- O custo-benefício não possui limiar universal de aceitação.',
              '- Verificar avisos de comparabilidade nos relatórios individuais.', '']
    # Recupero os datasets marcados como não comparáveis pelo relatório anterior.
    # Na ausência do campo comparavel, assumo True conforme a lógica original.
    nao_comp = [d for d, rel in relatorios.items() if not rel.get('comparavel', True)]
    if nao_comp:
        # Uno os nomes por vírgulas, os motivos por ponto e vírgula e os grupos por barras.
        # Apenas reproduzo os avisos existentes: não executo uma nova validação experimental.
        linhas += ['**Atenção — execuções NÃO comparáveis em:** ' + ', '.join(nao_comp)
                   + '. ' + ' | '.join(f'{d}: ' + '; '.join(relatorios[d].get('motivos_nao_comparavel', []))
                                      for d in nao_comp), '']
    # Subtraio do conjunto esperado os datasets efetivamente encontrados.
    faltantes = set(('gsm8k', 'aqua_rat', 'censo')) - set(relatorios)
    if faltantes:
        # Ordeno os nomes ausentes para manter uma apresentação previsível.
        linhas += [f'**Datasets ainda não disponíveis:** {", ".join(sorted(faltantes))}.', '']
    # Uno as linhas com quebras de linha e retorno o texto; ainda não escrevo no disco.
    return '\n'.join(linhas)



# INTERFACE DE TERMINAL E EXPORTAÇÃO

def main(argv=None):
    # Uso a primeira linha da documentação do módulo como descrição do comando.
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    # Defino a pasta padrão, permitindo substituí-la por --pasta.
    p.add_argument('--pasta', default=str(RAIZ / 'resultados' / 'metricas' / 'relatorios'))
    # Interpreto os argumentos recebidos; None utiliza os argumentos do terminal.
    args = p.parse_args(argv)
    try:
        # Solicito a síntese textual dos relatórios existentes.
        texto = consolidar(args.pasta)
    except FileNotFoundError:
        # Informo a dependência dos relatórios anteriores e retorno código de erro.
        print('Nenhum relatório de comparação encontrado em:', args.pasta)
        print('Execute primeiro comparacao_tecnicas.py para gerar os arquivos comparacao_*.json.')
        return 1
    # Defino um caminho separado para a síntese, sem modificar os JSONs de origem.
    destino = Path(args.pasta) / 'geral' / 'sintese_tcc.md'
    # Crio as pastas necessárias e aceito que elas já existam.
    destino.parent.mkdir(parents=True, exist_ok=True)
    # Gravo o texto em UTF-8; uma síntese anterior no mesmo caminho será sobrescrita.
    destino.write_text(texto, encoding='utf-8')
    # Exibo o conteúdo e o caminho para facilitar a conferência.
    print(texto)
    print('Salvo em:', destino)
    # Retorno zero para sinalizar sucesso ao sistema operacional.
    return 0



# Executo main somente quando este módulo é iniciado diretamente, não ao importá-lo.
if __name__ == '__main__':
    # Propago o código de retorno de main como status de saída do processo.
    raise SystemExit(main())
