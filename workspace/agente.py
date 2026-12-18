import sys, os, asyncio, json, time, urllib.parse, webbrowser, requests
from playwright.async_api import async_playwright

GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
BU_KEY = os.environ.get("BROWSER_USE_API_KEY", "").strip()
BU_PROFILE_ID = os.environ.get("BROWSER_USE_PROFILE_ID", "").strip()
BU_BASE = "https://" + "api" + ".browser-use.com" + "/api/v4"


def montar_url_gemini():
    return (
        "https://" + "generativelanguage" + ".googleapis.com"
        + "/v1beta/models/gemini-3.1-flash-lite-preview:generateContent?key="
        + urllib.parse.quote(GEMINI_KEY)
    )


def criar_sessao_cloud():
    if not BU_KEY or BU_KEY.startswith("COLE_"):
        raise RuntimeError("Defina a variável de ambiente BROWSER_USE_API_KEY.")
    payload = {"timeout": 10, "proxyCountryCode": None}
    if BU_PROFILE_ID:
        payload["profileId"] = BU_PROFILE_ID
    r = requests.post(
        f"{BU_BASE}/browsers",
        headers={"X-Browser-Use-API-Key": BU_KEY, "Content-Type": "application/json"},
        json=payload,
        timeout=30,
    )
    r.raise_for_status()
    return r.json()


def parar_sessao_cloud(session_id):
    try:
        requests.patch(
            f"{BU_BASE}/browsers/{session_id}",
            headers={"X-Browser-Use-API-Key": BU_KEY, "Content-Type": "application/json"},
            json={"action": "stop"},
            timeout=15,
        )
    except Exception:
        pass


def perguntar_gemini(historico):
    url = montar_url_gemini()
    ultimo_erro = None
    for tentativa in range(1, 4):
        try:
            resp = requests.post(
                url,
                headers={"Content-Type": "application/json"},
                json={
                    "contents": historico,
                    "generationConfig": {"responseMimeType": "application/json"},
                },
                timeout=60,
            )
            if resp.status_code in (429, 500, 502, 503, 504):
                raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:200]}")
            data = resp.json()
            if "error" in data:
                raise RuntimeError(f"Erro API Gemini: {data['error']}")
            texto = data["candidates"][0]["content"]["parts"][0]["text"].strip()
            if texto.startswith("```"):
                texto = texto.strip("`")
                if texto.startswith("json"):
                    texto = texto[4:].strip()
            return json.loads(texto)
        except Exception as exc:
            ultimo_erro = exc
            if tentativa < 3:
                print(f"Tentativa {tentativa} falhou ({exc}). Tentando de novo...", flush=True)
                time.sleep(2)
    raise RuntimeError(f"Falha ao consultar o Gemini após 3 tentativas: {ultimo_erro}")


def recortar_historico(base, turnos, limite=8):
    return base + turnos[-limite:]


async def main():
    args = sys.argv[1:]
    forcar_cloud = "--cloud" in args
    modo_auto = "--auto" in args
    tarefa = " ".join(a for a in args if a not in ("--cloud", "--auto")).strip()
    if not tarefa:
        print('Uso: python agente.py [--cloud|--auto] "sua tarefa"', flush=True)
        return
    if not GEMINI_KEY or GEMINI_KEY.startswith("COLE_"):
        raise RuntimeError("Defina a variável de ambiente GEMINI_API_KEY.")

    print("Iniciando:", tarefa, flush=True)
    sessao_id = None

    async with async_playwright() as p:
        browser = None
        if not forcar_cloud:
            try:
                browser = await p.chromium.connect_over_cdp("http://localhost:9222", timeout=3000)
                print("Usando Codespaces (localhost:9222)", flush=True)
            except Exception:
                if not modo_auto and sys.stdin.isatty():
                    resp = input("Codespaces indisponível. Abrir Browser Use Cloud? [s/N]: ").strip().lower()
                    if resp not in ("s", "sim", "y", "yes"):
                        print("Cancelado.", flush=True)
                        return

        try:
            if browser is None:
                sessao = await asyncio.to_thread(criar_sessao_cloud)
                sessao_id = sessao["id"]
                live_url = sessao.get("liveUrl")
                print("Usando Browser Use Cloud. Tela ao vivo:", live_url, flush=True)
                if live_url and not modo_auto:
                    try:
                        webbrowser.open(live_url)
                    except Exception:
                        pass
                browser = await p.chromium.connect_over_cdp(sessao["cdpUrl"])

            context = browser.contexts[0] if browser.contexts else await browser.new_context()
            page = await context.new_page()

            base = [{
                "role": "user",
                "parts": [{"text": (
                    f"Você controla um navegador Chrome. Objetivo: {tarefa}.\n"
                    "Responda APENAS um JSON válido com UMA ação por vez:\n"
                    '{"acao": "goto", "url": "https://..."} OU\n'
                    '{"acao": "click", "id": 0} OU\n'
                    '{"acao": "type", "id": 0, "texto": "...", "enter": true} OU\n'
                    '{"acao": "select", "id": 0, "valor": "..."} OU\n'
                    '{"acao": "scroll"} OU\n'
                    '{"acao": "done", "resumo": "..."}'
                )}],
            }]
            turnos = list()
            aviso_anterior = ""

            for passo in range(1, 16):
                await asyncio.sleep(2)
                info = await page.evaluate("""() => {
                    const els = Array.from(document.querySelectorAll(
                        "a, button, input, textarea, select, [role=button], ytd-video-renderer a#video-title"
                    ));
                    window._ai_els = new Array();
                    const lista = els.filter(el => {
                        const r = el.getBoundingClientRect();
                        return r.width > 0 && r.height > 0 && r.top >= 0 && r.top < window.innerHeight;
                    }).slice(0, 60).map((el, idx) => {
                        window._ai_els[idx] = el;
                        const txt = (
                            el.innerText || el.placeholder || el.getAttribute("aria-label") || el.value || ""
                        ).trim().slice(0, 70);
                        return `[${idx}] <${el.tagName.toLowerCase()}> ${txt}`;
                    });
                    return { titulo: document.title || "", lista };
                }""")

                estado = (
                    f"Passo {passo} | Título: {info['titulo']} | URL: {page.url}\n"
                    + (f"Aviso da ação anterior: {aviso_anterior}\n" if aviso_anterior else "")
                    + "Elementos:\n"
                    + "\n".join(info["lista"])
                )
                aviso_anterior = ""
                turnos.append({"role": "user", "parts": [{"text": estado}]})

                decisao = await asyncio.to_thread(
                    perguntar_gemini, recortar_historico(base, turnos)
                )
                turnos.append({"role": "model", "parts": [{"text": json.dumps(decisao)}]})
                print(f"Passo {passo}:", decisao, flush=True)

                acao = decisao.get("acao")
                try:
                    if acao == "goto":
                        destino = str(decisao["url"]).strip()
                        if not destino.startswith(("http://", "https://")):
                            destino = "https://" + destino
                        await page.goto(destino, wait_until="domcontentloaded", timeout=30000)
                    elif acao == "click":
                        idx = int(decisao["id"])
                        ok = await page.evaluate(
                            f"(() => {{ const el = window._ai_els?.[{idx}]; if (!el) return false; el.click(); return true; }})()"
                        )
                        if not ok:
                            aviso_anterior = f"Elemento {idx} não existe mais na tela."
                    elif acao == "type":
                        idx = int(decisao["id"])
                        ok = await page.evaluate(
                            f"(() => {{ const el = window._ai_els?.[{idx}]; if (!el) return false; el.focus(); return true; }})()"
                        )
                        if not ok:
                            aviso_anterior = f"Campo {idx} não existe mais na tela."
                        else:
                            await page.keyboard.type(str(decisao["texto"]), delay=40)
                            if decisao.get("enter"):
                                await page.keyboard.press("Enter")
                    elif acao == "select":
                        idx = int(decisao["id"])
                        await page.evaluate(
                            "(args) => { const el = window._ai_els?.[args.idx]; if (el) { el.value = args.val; el.dispatchEvent(new Event('change', { bubbles: true })); } }",
                            {"idx": idx, "val": str(decisao["valor"])},
                        )
                    elif acao == "scroll":
                        await page.mouse.wheel(0, 600)
                    elif acao == "done":
                        print("Concluído:", decisao.get("resumo"), flush=True)
                        break
                    else:
                        aviso_anterior = f"Ação desconhecida: {acao}"
                except Exception as exc:
                    aviso_anterior = f"Erro ao executar '{acao}': {exc}"
                    print(aviso_anterior, flush=True)
        finally:
            if sessao_id:
                await asyncio.to_thread(parar_sessao_cloud, sessao_id)
                print("Sessão Browser Use Cloud encerrada.", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
