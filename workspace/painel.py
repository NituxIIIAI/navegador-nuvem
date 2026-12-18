import http.server
import json
import os
import socketserver
import subprocess
import sys
import threading
import urllib.parse

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
AGENTE_PATH = os.path.join(BASE_DIR, "agente.py")

lock = threading.Lock()
estado = {"rodando": False, "logs": list()}

HTML = """<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>CloudPilot IA - Nitux AI</title>
<style>
  body { font-family: system-ui, sans-serif; background: #0f172a; color: #f8fafc; display: flex; justify-content: center; align-items: center; min-height: 100vh; margin: 0; padding: 16px; box-sizing: border-box; }
  .box { background: #1e293b; padding: 24px; border-radius: 12px; width: 100%; max-width: 560px; box-shadow: 0 10px 25px rgba(0,0,0,0.4); }
  h2 { margin-top: 0; color: #38bdf8; }
  textarea { width: 100%; height: 96px; padding: 12px; border-radius: 8px; border: 1px solid #334155; background: #0f172a; color: #fff; font-size: 15px; box-sizing: border-box; resize: vertical; }
  label { display: flex; align-items: center; gap: 8px; margin-top: 10px; font-size: 14px; color: #cbd5e1; cursor: pointer; }
  button { width: 100%; padding: 12px; margin-top: 12px; background: #0284c7; color: white; border: none; border-radius: 8px; font-size: 16px; font-weight: bold; cursor: pointer; }
  button:disabled { opacity: 0.6; cursor: wait; }
  pre { margin-top: 14px; background: #0f172a; border: 1px solid #334155; border-radius: 8px; padding: 12px; font-size: 12px; color: #86efac; max-height: 220px; overflow-y: auto; white-space: pre-wrap; word-break: break-all; }
</style>
</head>
<body>
  <div class="box">
    <h2>CloudPilot IA</h2>
    <p style="font-size:14px; color:#94a3b8;">Digite o que o Gemini deve fazer no navegador remoto:</p>
    <textarea id="tarefa" placeholder="Ex: Entre no Google e pesquise a previsão do tempo em Goiânia"></textarea>
    <label><input type="checkbox" id="cloud"> Forçar Browser Use Cloud</label>
    <button id="btn" onclick="enviar()">Executar no Navegador</button>
    <pre id="log">Pronto.</pre>
  </div>
  <script>
    async function atualizar() {
      const r = await fetch('/status');
      const d = await r.json();
      document.getElementById('btn').disabled = d.rodando;
      if (d.logs.length) {
        const el = document.getElementById('log');
        el.textContent = d.logs.join('\\n');
        el.scrollTop = el.scrollHeight;
      }
    }
    async function enviar() {
      const t = document.getElementById('tarefa').value.trim();
      if (!t) return;
      const cloud = document.getElementById('cloud').checked ? '1' : '0';
      await fetch('/run?task=' + encodeURIComponent(t) + '&cloud=' + cloud);
      atualizar();
    }
    setInterval(atualizar, 1500);
    atualizar();
  </script>
</body>
</html>"""


def executar_tarefa(task, forcar_cloud):
    cmd = [sys.executable, AGENTE_PATH, "--cloud" if forcar_cloud else "--auto", task]
    with lock:
        estado["rodando"] = True
        estado["logs"] = [f"> {task}"]
    try:
        proc = subprocess.Popen(
            cmd,
            cwd=BASE_DIR,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        for linha in proc.stdout:
            with lock:
                estado["logs"].append(linha.rstrip())
                estado["logs"] = estado["logs"][-40:]
        proc.wait()
    except Exception as exc:
        with lock:
            estado["logs"].append(f"Erro ao iniciar agente: {exc}")
    finally:
        with lock:
            estado["rodando"] = False


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/run":
            params = urllib.parse.parse_qs(parsed.query)
            task = params.get("task", [""])[0].strip()
            forcar_cloud = params.get("cloud", ["0"])[0] == "1"
            if task and not estado["rodando"]:
                threading.Thread(
                    target=executar_tarefa, args=(task, forcar_cloud), daemon=True
                ).start()
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"OK")
        elif parsed.path == "/status":
            with lock:
                corpo = json.dumps(estado).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(corpo)
        else:
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(HTML.encode("utf-8"))


class ReusableTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True


if __name__ == "__main__":
    print("Painel CloudPilot disponível em http://localhost:8080", flush=True)
    with ReusableTCPServer(("", 8080), Handler) as httpd:
        httpd.serve_forever()
