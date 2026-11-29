"""Censo 2025: Esse código é responsável por preparar o banco de dados SQLite, executar as consultas SQL solicitadas pelo modelo e recuperar as definições do dicionário oficial do Inep.
Realiza efetivamente as consultas
"""

import csv  # Leio os registros e cabeçalhos do CSV.
import json  # Salvo e recupero os metadados da fonte.
import os  # Substituo o banco antigo pelo temporário concluído.
import re  # Valido comandos SQL e códigos de variáveis.
import sqlite3  # Crio e consulto um banco relacional local.
import time  # Meço a duração e controlo o tempo das consultas.
from pathlib import Path  # Manipulo caminhos de arquivos e pastas.

# Defino os caminhos relativos à raiz do projeto.
PASTA_CSV = Path('dados/censo_escolar/originais/microdados_2025')
PASTA_CACHE = Path('dados/censo_escolar/cache_sql')
CAMINHO_DICIONARIO = Path('dados/censo_escolar/originais/dicionario_variaveis.txt')


def localizar_csv():
    # Procuro CSVs inclusive nas subpastas; sorted organiza os caminhos.
    arquivos = sorted(PASTA_CSV.rglob('*.csv')) if PASTA_CSV.exists() else []
    # Priorizo o nome oficial, ignorando diferenças de maiúsculas.
    preferidos = [p for p in arquivos if p.name.casefold() == 'tabela_matricula_2025_v2.csv']
    if len(preferidos) == 1:
        return preferidos[0]  # Uso o único arquivo preferido.
    if len(arquivos) == 1:
        return arquivos[0]  # Se só houver um CSV, uso esse arquivo.
    # Não escolho arbitrariamente quando não há arquivo ou há ambiguidade.
    raise FileNotFoundError(f'CSV não encontrado ou ambíguo em {PASTA_CSV}: {arquivos}')


def _leitor_csv(caminho):
    # Abro para leitura com Latin-1; newline='' deixa o módulo csv tratar as quebras.
    arquivo = caminho.open('r', encoding='latin-1', newline='')
    amostra = arquivo.read(4096)  # Leio até 4096 caracteres para estimar o separador.
    arquivo.seek(0)  # Volto ao início para não perder o cabeçalho.
    delimitador = ';' if amostra.count(';') > amostra.count(',') else ','
    # DictReader associa cada valor ao nome da coluna. Quem chama fecha o arquivo.
    return arquivo, csv.DictReader(arquivo, delimiter=delimitador)


class SessaoCenso:
    # Agrupo os dados e métodos de uma sessão de consulta em uma classe.
    def __init__(self):
        # Inicializo os atributos de cada instância (self).
        self.caminho = localizar_csv()
        arq, leitor = _leitor_csv(self.caminho)
        try:
            # Guardo os nomes das colunas em uma tupla, mantendo a ordem.
            self.colunas = tuple(leitor.fieldnames or ())
        finally:
            arq.close()  # Fecho mesmo se a leitura falhar.
        # Exijo que as duas colunas essenciais estejam presentes.
        if not {'CO_ENTIDADE', 'QT_MAT_BAS'}.issubset(self.colunas):
            raise ValueError('CSV não contém as colunas essenciais.')
        # Identifico as colunas de quantidade pelo prefixo QT_.
        self.colunas_numericas = {c for c in self.colunas if c.startswith('QT_')}
        self.banco = PASTA_CACHE / 'matriculas_2025.sqlite3'  # Banco local.
        self.marca = PASTA_CACHE / 'matriculas_2025.fonte.json'  # Metadados da origem.
        self._preparado = False  # Ainda não preparei o banco nesta instância.

    def plano(self, questao):
        # Aceito dois nomes possíveis para o enunciado e retiro espaços externos.
        pergunta = str(questao.get('pergunta') or questao.get('enunciado') or '').strip()
        if not pergunta:
            raise ValueError('Questão sem enunciado.')
        return {'pergunta': pergunta}  # Retorno apenas a pergunta, sem gabarito.

    def consultar(self, questao):
        """Retorna SOMENTE esquema e documentação, nunca resultados de consultas."""
        self.plano(questao)  # Valido se existe um enunciado.
        lista = ', '.join(self.colunas)  # Transformo os nomes em texto separado por vírgulas.
        # Informo ao modelo o esquema e as regras para formular suas consultas.
        texto = (
            'Fonte: Tabela_Matricula_2025_V2.csv. Tabela SQL: matriculas.\n'
            f'Colunas disponíveis: {lista}\n'
            'Colunas QT_* são inteiros; outras colunas são texto. '
            'Códigos categóricos devem ser comparados como strings, por exemplo TP_LOCALIZACAO = \'2\'.\n'
            'Para contar escolas, use COUNT(DISTINCT CO_ENTIDADE). '
            'Para somar matrículas, use SUM(QT_MAT_BAS). '
            'Você deve formular e executar consultas; nenhum total foi fornecido antecipadamente.'
        )
        # Aviso se o dicionário está disponível, sem inserir suas definições aqui.
        if CAMINHO_DICIONARIO.exists():
            texto += '\nDicionário oficial disponível por ferramenta: DICIONARIO: CODIGO_DA_VARIAVEL.'
        else:
            texto += '\nDicionário oficial NÃO fornecido. Não afirme ter consultado definições oficiais.'
        return texto

    def preparar_banco(self):
        # Evito preparar novamente o banco dentro da mesma sessão.
        if self._preparado:
            return
        # Crio a pasta e seus diretórios pais se faltarem; não erro se já existir.
        PASTA_CACHE.mkdir(parents=True, exist_ok=True)
        stat = self.caminho.stat()  # Obtenho tamanho e data de modificação do CSV.
        # Registro caminho absoluto, bytes, modificação em nanossegundos e colunas.
        # Converto a tupla em lista para comparar com o JSON recuperado.
        # Assim, a comparação pode permitir a reutilização entre sessões.
        fonte = {'arquivo': str(self.caminho.resolve()), 'bytes': stat.st_size,
                 'mtime_ns': stat.st_mtime_ns, 'colunas': list(self.colunas)}
        if self.banco.exists() and self.marca.exists():
            try:
                # Tento reutilizar o banco se os metadados forem iguais.
                if json.loads(self.marca.read_text(encoding='utf-8')) == fonte:
                    self._preparado = True
                    return
            except (ValueError, OSError):
                pass  # Se não conseguir ler a marca, reconstruo o banco.
        # Construo em arquivo temporário para preservar o banco anterior até concluir.
        temporario = self.banco.with_suffix('.tmp.sqlite3')
        temporario.unlink(missing_ok=True)  # Removo sobra anterior, se existir.
        conexao = sqlite3.connect(temporario)  # Abro/crio o banco temporário.
        try:
            # Defino os tipos SQL: quantidades inteiras e demais campos textuais.
            campos = ', '.join('"' + c + '" ' + ('INTEGER' if c in self.colunas_numericas else 'TEXT')
                              for c in self.colunas)
            conexao.execute(f'CREATE TABLE matriculas ({campos})')
            # Crio um marcador ? para cada coluna; os valores serão passados separadamente.
            insercao = 'INSERT INTO matriculas VALUES (' + ','.join('?' for _ in self.colunas) + ')'
            arq, leitor = _leitor_csv(self.caminho)
            try:
                lote = []  # Acumulo até 250 registros por inserção em lote.
                for linha in leitor:
                    valores = []
                    for coluna in self.colunas:
                        # Retiro espaços externos; trato campos ausentes como vazios.
                        valor = (linha.get(coluna) or '').strip()
                        if coluna in self.colunas_numericas:
                            # Converto quantidade em inteiro; vazio vira NULL no SQLite.
                            valores.append(int(valor) if valor else None)
                        else:
                            # Preservo códigos como texto, inclusive zeros à esquerda.
                            valores.append(valor or None)
                    lote.append(tuple(valores))  # Mantenho a ordem das colunas.
                    if len(lote) >= 250:
                        conexao.executemany(insercao, lote)  # Insiro todos os registros do lote.
                        lote.clear()  # Esvazio a lista para receber o próximo lote.
                if lote:
                    conexao.executemany(insercao, lote)  # Insiro os registros restantes.
            finally:
                arq.close()
            conexao.commit()  # Confirmo as alterações da transação.
        except Exception:
            # Em caso de falha, fecho e removo o banco incompleto e propago o erro.
            conexao.close()
            temporario.unlink(missing_ok=True)
            raise
        conexao.close()
        os.replace(temporario, self.banco)  # Substituo o banco anterior pelo concluído.
        # Salvo a marca da fonte em JSON; ensure_ascii=False preserva os acentos.
        self.marca.write_text(json.dumps(fonte, ensure_ascii=False), encoding='utf-8')
        self._preparado = True

    def executar_sql(self, consulta):
        # Retiro espaços e ponto e vírgula final antes de validar.
        consulta = str(consulta).strip().rstrip(';').strip()
        # Exijo SELECT ou WITH no início; \b delimita a palavra e re.I ignora caixa.
        if not re.match(r'^(SELECT|WITH)\b', consulta, flags=re.I):
            raise ValueError('A ferramenta aceita somente SELECT ou WITH ... SELECT.')
        # Bloqueio ponto e vírgula interno e consultas acima de 6000 caracteres.
        if ';' in consulta or len(consulta) > 6000:
            raise ValueError('Somente uma consulta SQL curta por chamada.')
        self.preparar_banco()  # Preparo o banco apenas quando necessário na sessão.
        # Abro por URI em modo somente leitura, impedindo alterações no banco.
        conexao = sqlite3.connect(f'file:{self.banco.resolve().as_posix()}?mode=ro', uri=True)
        inicio = time.monotonic()  # Relógio que não retrocede com ajustes do horário.
        try:
            # Mesmo WITH que tente modificar dados não tem autorização.
            # Permito apenas as categorias de operações listadas abaixo.
            permitidos = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ,
                          sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}
            # O autorizador recebe cada ação e nega as que não estão no conjunto.
            conexao.set_authorizer(lambda acao, a, b, db, fonte:
                                   sqlite3.SQLITE_OK if acao in permitidos else sqlite3.SQLITE_DENY)
            # A cada 20000 instruções da máquina virtual, verifico se passaram 12 segundos.
            # Retornar 1 solicita interrupção; 0 permite continuar.
            conexao.set_progress_handler(lambda: 1 if time.monotonic() - inicio > 12 else 0, 20000)
            cursor = conexao.execute(consulta)  # Executo o SQL e obtenho o cursor.
            nomes = [item[0] for item in cursor.description or []]  # Nomes das colunas retornadas.
            linhas = cursor.fetchmany(31)  # Leio até 31 linhas para detectar excesso de 30.
            truncado = len(linhas) > 30
            # Associo nomes e valores com zip; devolvo somente as primeiras 30 linhas.
            resultado = [dict(zip(nomes, linha)) for linha in linhas[:30]]
            return {'colunas': nomes, 'linhas': resultado, 'truncado': truncado,
                    'duracao_sql_segundos': round(time.monotonic() - inicio, 3)}
        finally:
            conexao.close()  # Libero a conexão mesmo se a consulta falhar.

    def consultar_dicionario(self, variavel):
        """Busca somente o cabecalho exato da variavel no dicionario oficial."""
        if not CAMINHO_DICIONARIO.is_file():
            return {'erro': 'Dicionário oficial não encontrado.'}
        # Padronizo o código para comparar com os cabeçalhos do TXT.
        variavel = str(variavel).strip().upper()
        # Exijo uma letra inicial e de 2 a 80 letras, números ou underscores depois dela.
        if not re.fullmatch(r'[A-Z][A-Z0-9_]{2,80}', variavel):
            return {'erro': 'Código de variável inválido.'}
        texto = CAMINHO_DICIONARIO.read_text(encoding='utf-8')
        # Separo os blocos do TXT pelas linhas em branco.
        for bloco in re.split(r'\n\s*\n', texto):
            linhas = bloco.strip().splitlines()  # Separo as linhas de cada bloco.
            # Comparo apenas a primeira linha com o cabeçalho exato da variável.
            if linhas and linhas[0].strip().upper() == f'VARIÁVEL: {variavel}':
                return {'variavel': variavel, 'trechos': [bloco.strip()]}
        return {'erro': f'{variavel} não encontrada no dicionário.'}


def verificar_consultas(questoes):
    # Valido a existência do CSV, das colunas essenciais e dos enunciados.
    # Apesar do nome, não executo nem valido SQL nesta função.
    sessao = SessaoCenso()
    for questao in questoes:
        sessao.plano(questao)
    return True


def contexto_censo(questao):
    # Crio uma sessão e devolvo o esquema textual, sem executar consultas.
    return SessaoCenso().consultar(questao)
