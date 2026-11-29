"""Extrai dicionario oficial da planilha do INEP (sem gabaritos)."""
# Uso Path, da biblioteca padrão, para manipular caminhos de arquivos e pastas.
from pathlib import Path
# Uso csv, da biblioteca padrão, para ler o cabeçalho da tabela de matrículas.
import csv
# Uso openpyxl, biblioteca externa (pip install openpyxl), para ler planilhas XLSX.
import openpyxl

# Indico onde está a planilha oficial extraída do ZIP do Inep.
# O Python concatena automaticamente as duas strings adjacentes.
ARQUIVO_XLSX = Path(
    "dados/censo_escolar/originais/microdados_2025/"
    "dicionário_dados_educação_básica.xlsx"
)
# Pasta onde procuro a tabela CSV de matrículas.
PASTA_CSV = Path('dados/censo_escolar/originais/microdados_2025')
# Caminho do arquivo textual que vou gerar, sem alterar a planilha original.
SAIDA = Path('dados/censo_escolar/originais/dicionario_variaveis.txt')


def _limpar(valor):
    """Junta linhas em uma só, para não criar linha em branco dentro do bloco."""
    # Uso valor or '' para substituir valores falsos (inclusive None e zero) por texto vazio.
    # str converte para texto; split separa por espaços, tabs e quebras de linha.
    # join reúne as palavras com um único espaço entre elas.
    return ' '.join(str(valor or '').split())


def gerar():
    # Confiro se a planilha existe antes de tentar abri-la.
    if not ARQUIVO_XLSX.exists():
        # Interrompo a execução e informo onde colocar o arquivo.
        raise FileNotFoundError(f'Coloque a planilha oficial em: {ARQUIVO_XLSX}')
    # glob procura nomes que correspondem ao padrão; * aceita qualquer sufixo.
    # sorted organiza os caminhos encontrados em ordem crescente.
    csvs = sorted(PASTA_CSV.glob('Tabela_Matricula_2025_V2*.csv'))
    # Uma lista vazia indica que nenhum CSV correspondeu ao padrão.
    if not csvs:
        raise FileNotFoundError(f'CSV de matrículas não encontrado em {PASTA_CSV}')
    # Abro o primeiro CSV encontrado com codificação Latin-1.
    # newline='' deixa o módulo csv tratar as quebras de linha; with fecha o arquivo.
    with csvs[0].open(encoding='latin-1', newline='') as f:
        # reader separa os campos por ponto e vírgula; next lê só a primeira linha.
        # set guarda os nomes das colunas sem duplicatas e facilita verificar pertencimento.
        colunas = set(next(csv.reader(f, delimiter=';')))
    # Abro o XLSX em modo de leitura econômica, sem editar a planilha.
    # data_only=True lê valores armazenados das fórmulas, sem recalculá-las.
    wb = openpyxl.load_workbook(ARQUIVO_XLSX, read_only=True, data_only=True)
    # Percorro as abas e seleciono a primeira cujo título contém Matrícula ou Matricula.
    # next retorna None se nenhuma aba satisfizer a condição.
    ws = next((s for s in wb if 'Matrícula' in s.title or 'Matricula' in s.title), None)
    if ws is None:
        raise ValueError('Aba Tabela_de_Matrícula não encontrada')
    # A coluna "Notas Importantes" traz regras do INEP (ex.: o que QT_MAT_BAS não inclui).
    # Uso índice 25 (26ª coluna) como posição padrão, caso não encontre o cabeçalho.
    col_notas = 25
    # values_only=True retorna os valores das células, não os objetos Cell.
    for linha in ws.iter_rows(values_only=True):
        # enumerate fornece índice e valor. Procuro o início do título sem espaços externos
        # e sem distinguir maiúsculas de minúsculas (lower).
        achou = [i for i, c in enumerate(linha) if str(c or '').strip().lower().startswith('notas importantes')]
        if achou:
            # Uso o primeiro índice encontrado e encerro a busca pelo cabeçalho.
            col_notas = achou[0]
            break
    # Inicio o conteúdo do TXT com título, origem e uma linha vazia.
    linhas = ['DICIONÁRIO OFICIAL INEP - TABELA DE MATRÍCULA',
              f'Origem: {ARQUIVO_XLSX.name}',
              'Descrição e categorias transcritas da planilha original.', '']
    # Registro as variáveis já documentadas para não repetir blocos.
    encontrados = set()
    # Percorro novamente a planilha, agora para extrair as definições.
    for linha in ws.iter_rows(values_only=True):
        # Índice 1 = segunda coluna. Confiro o tamanho antes de acessar.
        # strip retira espaços externos e upper padroniza o nome em maiúsculas.
        nome = str(linha[1] or '').strip().upper() if len(linha)>1 else ''
        # Ignoro nomes que não existem no CSV ou que já foram documentados.
        if nome not in colunas or nome in encontrados:
            continue
        # Marco o nome como encontrado para evitar duplicação.
        encontrados.add(nome)
        # Índice 2 = terceira coluna; limpo a descrição, se existir.
        descricao = _limpar(linha[2]) if len(linha)>2 else ''
        # Índice 5 = sexta coluna. Separo as categorias por linhas, retiro espaços
        # externos e descarto linhas vazias; mantenho uma categoria por linha.
        categoria = '\n'.join(l.strip() for l in str(linha[5] or '').splitlines() if l.strip()) if len(linha)>5 else ''
        # Extraio as notas da posição descoberta anteriormente, se disponível.
        notas = _limpar(linha[col_notas]) if len(linha)>col_notas else ''
        # Organizo cada variável em um bloco textual com rótulos fixos.
        bloco = [f'VARIÁVEL: {nome}', f'DESCRIÇÃO: {descricao}', f'CATEGORIAS: {categoria}']
        # Só acrescento o campo NOTAS quando há conteúdo.
        if notas:
            bloco.append(f'NOTAS: {notas}')
        # extend acrescenta cada elemento à lista geral; a string vazia separa blocos.
        linhas.extend(bloco + [''])
    # Crio a pasta que contém o TXT (parent); parents=True cria também as pastas
    # intermediárias necessárias; exist_ok=True evita erro se a pasta já existir.
    SAIDA.parent.mkdir(parents=True, exist_ok=True)
    # Uno as linhas com quebras de linha e gravo em UTF-8 para preservar acentos.
    # write_text substitui o conteúdo do TXT se ele já existir.
    SAIDA.write_text('\n'.join(linhas), encoding='utf-8')
    # len conta as variáveis documentadas.
    print(f'{len(encontrados)} variáveis documentadas em {SAIDA}')
    # A diferença entre conjuntos retorna as colunas do CSV que não foram documentadas.
    print(f'{len(colunas - encontrados)} colunas do CSV sem descrição correspondente.')

# Executo gerar apenas quando este arquivo é executado diretamente como módulo/script.
if __name__ == '__main__':
    gerar()
