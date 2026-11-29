#  registrar o ambiente experimental
import json  # Leio e apresento configurações em JSON
import os  # Consulto variáveis de ambiente e CPUs lógicas
import platform  # Identifico características do sistema e do Python
import socket  # Obtenho o nome do computador como alternativa
from pathlib import Path  # Manipulo o caminho do arquivo de configuração


def _identificador_configurado():
    # Primeiro procuro um identificador definido na variável de ambiente.
    valor = os.environ.get('TCC_MAQUINA', '').strip()
    # Se houver um valor não vazio, dou prioridade a ele.
    if valor:
        return valor
    # Caso contrário, procuro o arquivo no diretório de trabalho atual.
    caminho = Path('config_maquina.json')
    if caminho.is_file():  # Verifico se o caminho corresponde a um arquivo.
        # Leio o texto UTF-8 e converto o JSON em um objeto Python.
        dados = json.loads(caminho.read_text(encoding='utf-8'))
        # Exijo um dicionário, pois preciso consultar uma chave pelo nome.
        if not isinstance(dados, dict):
            raise ValueError('config_maquina.json deve conter um objeto JSON.')
        # Recupero o identificador, converto para texto e retiro espaços externos.
        valor = str(dados.get('identificador') or '').strip()
        if valor:
            return valor
    # Se não configurei um identificador, registro a ausência com None.
    return None


def ambiente_atual():
    """Registra identidade configurada, sistema e características do equipamento."""
    # Obtenho o nome da máquina; uso socket se platform.node() retornar vazio.
    nome = platform.node() or socket.gethostname()
    # Reúno as características do ambiente em um dicionário.
    dados = {
        'identificador': _identificador_configurado(),  # Rótulo experimental escolhido por mim.
        'maquina': nome,  # Nome do equipamento no sistema.
        'sistema': platform.system(),  # Família do sistema operacional.
        'versao_sistema': platform.release(),  # Release do sistema.
        'arquitetura': platform.machine(),  # Arquitetura reportada pela plataforma.
        'processador': platform.processor() or None,  # Descrição disponível do processador.
        'nucleos_logicos': os.cpu_count(),  # Quantidade de CPUs lógicas reportada pelo sistema.
        'python': platform.python_version(),  # Versão do interpretador em uso.
    }
    # Tento obter informações adicionais com a biblioteca externa psutil.
    try:
        import psutil
        # Converto a capacidade total de RAM de bytes para GiB e arredondo.
        dados['ram_total_gib'] = round(psutil.virtual_memory().total / 1024**3, 2)
        # Consulto a quantidade de núcleos físicos, quando disponível.
        dados['nucleos_fisicos'] = psutil.cpu_count(logical=False)
    except ImportError:
        # Se a biblioteca não estiver disponível, não invento valores de hardware.
        dados['ram_total_gib'] = None
        dados['nucleos_fisicos'] = None
    # Devolvo o dicionário para que outros módulos possam registrar o ambiente.
    return dados



if __name__ == '__main__':
    # Formato o dicionário como JSON legível, preservando caracteres acentuados.
    print(json.dumps(ambiente_atual(), ensure_ascii=False, indent=2))
