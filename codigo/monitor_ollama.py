# Uso threads para monitorar os recursos enquanto o modelo gera a resposta.
import threading
# Uso um relógio monotônico para medir o tempo decorrido.
import time
try:
    import psutil  # Consulto os processos e seus recursos com esta biblioteca externa.
except ImportError:
    psutil = None  # Permito executar sem monitoramento caso a biblioteca esteja ausente.


def _processos():
    # Localizo os processos associados ao Ollama pelo nome ou comando de execução.
    if psutil is None:
        return []
    encontrados = []
    for p in psutil.process_iter(['pid', 'name', 'cmdline']):
        try:
            nome = (p.info['name'] or '').lower()
            cmd = ' '.join(p.info['cmdline'] or []).lower()
            # Servidor e runners Ollama; não inclui Python nem todo o sistema.
            if ('ollama' in nome or 'ollama runner' in cmd) and 'ollama' in (nome + ' ' + cmd):
                encontrados.append(p)
        except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
            continue  # Ignoro processos encerrados ou inacessíveis durante a consulta.
    return encontrados


class MonitorOllama:
    def __init__(self, intervalo=0.1):
        # Configuro o intervalo de espera entre capturas: 0,1 segundo por padrão.
        self.intervalo = intervalo
        self._parar = threading.Event()  # Crio um sinal para interromper a thread.
        self._thread = None  # Ainda não iniciei a thread.
        self._amostras = []  # Guardo RAM total observada e PIDs de cada captura válida.
        self._cpu_inicial = {}  # Guardo o tempo acumulado de CPU no início, por PID.
        # Maior tempo de CPU já visto de cada processo. Não é apagado quando o processo
        # termina, e inclui processos que começaram DEPOIS do início da medição.
        self._cpu_ultimo = {}
        self._inicio = None  # Registro o início ao entrar no contexto.
        self._fim = None  # Registro o fim ao sair do contexto.

    def _capturar(self):
        # Consulto os tempos de CPU e a memória residente dos processos encontrados.
        rss = 0
        cpus = {}
        pids = []
        for p in _processos():
            try:
                with p.oneshot():  # Agrupo consultas para reduzir acessos repetidos ao sistema.
                    t = p.cpu_times()
                    cpus[p.pid] = t.user + t.system  # Somo segundos de CPU em usuário e kernel.
                    rss += p.memory_info().rss  # Acumulo a memória residente em bytes.
                    pids.append(p.pid)  # Registro o identificador do processo consultado.
            except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
                continue
        return cpus, rss / 1048576, pids  # Converto bytes para MiB (1024 × 1024).

    def _executar(self):
        # Aguardo o intervalo ou o sinal de parada; registro enquanto não houver sinal.
        while not self._parar.wait(self.intervalo):
            self._registrar()

    def _registrar(self):
        # Atualizo o maior tempo de CPU observado por PID e guardo a amostra de RAM.
        cpus, rss, pids = self._capturar()
        for pid, valor in cpus.items():
            self._cpu_ultimo[pid] = max(valor, self._cpu_ultimo.get(pid, 0.0))
        if pids:
            self._amostras.append((rss, pids))  # Só guardo RAM se encontrei processos válidos.

    def __enter__(self):
        # Inicio automaticamente o monitor ao entrar no bloco with.
        self._inicio = time.perf_counter()
        if psutil is not None:
            self._cpu_inicial, _, _ = self._capturar()  # Registro a referência inicial de CPU.
            self._registrar()  # Faço uma captura antes de iniciar a thread.
            self._thread = threading.Thread(target=self._executar, daemon=True)
            self._thread.start()  # Inicio a coleta paralela à geração.
        return self  # Disponibilizo o próprio monitor na variável após as.

    def __exit__(self, *args):
        # Registro o fim e solicito a parada, inclusive se o bloco with gerar uma exceção.
        self._fim = time.perf_counter()
        if self._thread is not None:
            self._parar.set()  # Envio o sinal de parada.
            self._thread.join(timeout=2)  # Aguardo até dois segundos pela thread.
            self._registrar()  # Faço uma última captura após a espera.

    def resultado(self):
        # Preparo os campos de saída; None indica ausência de medição válida.
        base = {'cpu_ollama_percentual': None, 'ram_ollama_pico_mib': None,
                'ram_ollama_media_mib': None, 'amostras_monitoramento': len(self._amostras),
                'metodo_recursos': 'processos_ollama_cpu_time_rss_100ms_v2'}
        if not self._amostras or self._inicio is None or self._fim is None:
            return base
        duracao = max(self._fim - self._inicio, 1e-9)  # Evito divisão por zero.
        # Processo que já existia: CPU gasta desde o início da medição.
        # Processo novo (por exemplo, o runner que carrega o modelo nesta chamada): toda a sua CPU.
        deltas = [max(0.0, valor - self._cpu_inicial.get(pid, 0.0))
                  for pid, valor in self._cpu_ultimo.items()]
        rss = [item[0] for item in self._amostras]  # Extraio somente a RAM de cada amostra.
        # Calculo CPU em relação ao tempo de parede, pico observado e média das amostras.
        base.update(cpu_ollama_percentual=round(100 * sum(deltas) / duracao, 2) if deltas else None,
                    ram_ollama_pico_mib=round(max(rss), 2),
                    ram_ollama_media_mib=round(sum(rss) / len(rss), 2))
        return base
