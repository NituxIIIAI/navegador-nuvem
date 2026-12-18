import sys, os, asyncio, json, urllib.parse, requests
from playwright.async_api import async_playwright

GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "COLE_SUA_CHAVE_GEMINI_AQUI")
BU_KEY = os.environ.get("BROWSER_USE_API_KEY", "COLE_SUA_CHAVE_BROWSER_USE_AQUI")
BU_BASE = "https://" + "api" + ".browser-use.com" + "/api/v4"
URL_GEMINI = (
    "https://" + "generativelanguage" + ".googleapis.com"
    + "/v1beta/models/gemini-3.1-flash-lite-preview:generateContent?key="
    + urllib.parse.quote(GEMINI_KEY)
)

def criar_sessao_cloud():
    r = requests.post(
        f"{BU_BASE}/browsers",
        headers={"X-Browser-Use-API-Key": BU_KEY, "Content-Type": "application/json"},
        json={"timeout": 10, "proxyCountryCode": None},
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
    resp = requests.post(
        URL_GEMINI,
        headers={"Content-Type": "application/json"},
        json={
            "contents": historico,
            "generationConfig": {"responseMimeType": "application/json"},
        },
        timeout=60,
    )
    data = resp.json()
    if "error" in data:
        raise RuntimeError(f"Erro API Gemini: {data}")
    return json.loads(data["candidates"][0]["content"]["parts"][0]["text"])

async def main():
    tarefa = " ".join(sys.argv[1:])
    if not tarefa:
        return
    print("Iniciando:", tarefa, flush=True)

    sessao_id = None
    async with async_playwright() as p:
        try:
            browser = await p.chromium.connect_over_cdp("http://localhost:9222", timeout=3000)
            print("Usando Codespaces (localhost:9222)", flush=True)
        except Exception:
            sessao = criar_sessao_cloud()
            sessao_id = sessao["id"]
            print("Usando Browser Use Cloud. Tela ao vivo:", sessao.get("liveUrl"), flush=True)
            browser = await p.chromium.connect_over_cdp(sessao["cdpUrl"])

        try:
            context = browser.contexts[0] if browser.contexts else await browser.new_context()
            page = await context.new_page()

            historico = [{
                "role": "user",
                "parts": [{"text": (
                    f"Você controla um navegador Chrome. Objetivo: {tarefa}.\n"
                    "Responda APENAS um JSON válido com UMA ação por vez:\n"
                    '{"acao": "goto", "url": "https://..."} OU\n'
                    '{"acao": "click", "id": 0} OU\n'
                    '{"acao": "type", "id": 0, "texto": "...", "enter": true} OU\n'
                    '{"acao": "scroll"} OU\n'
                    '{"acao": "done", "resumo": "..."}'
                )}],
            }]

            for passo in range(1, 16):
                await asyncio.sleep(2)
                elementos = await page.evaluate("""() => {
                    const els = Array.from(document.querySelectorAll("a, button, input, textarea, [role=button], ytd-video-renderer a#video-title"));
                    window._ai_els = [];
                    return els.filter(el => {
                        const r = el.getBoundingClientRect();
                        return r.width > 0 && r.height > 0 && r.top >= 0 && r.top < window.innerHeight;
                    }).slice(0, 60).map((el, idx) => {
                        window._ai_els[idx] = el;
                        const txt = (el.innerText || el.placeholder || el.getAttribute("aria-label") || el.value || "").trim().slice(0, 70);
                        return `[${idx}] <${el.tagName.toLowerCase()}> ${txt}`;
                    });
                }""")

                estado = f"Passo {passo} | URL: {page.url}\nElementos:\n" + "\n".join(elementos)
                historico.append({"role": "user", "parts": [{"text": estado}]})

                decisao = perguntar_gemini(historico)
                historico.append({"role": "model", "parts": [{"text": json.dumps(decisao)}]})
                print(f"Passo {passo}:", decisao, flush=True)

                acao = decisao.get("acao")
                if acao == "goto":
                    await page.goto(decisao["url"], wait_until="domcontentloaded")
                elif acao == "click":
                    idx = int(decisao["id"])
                    await page.evaluate(f"window._ai_els[{idx}]?.click()")
                elif acao == "type":
                    idx = int(decisao["id"])
                    await page.evaluate(f"window._ai_els[{idx}]?.focus()")
                    await page.keyboard.type(decisao["texto"], delay=40)
                    if decisao.get("enter"):
                        await page.keyboard.press("Enter")
                elif acao == "scroll":
                    await page.mouse.wheel(0, 600)
                elif acao == "done":
                    print("Concluído:", decisao.get("resumo"), flush=True)
                    break
        finally:
            if sessao_id:
                parar_sessao_cloud(sessao_id)
                print("Sessão Browser Use Cloud encerrada.", flush=True)

if __name__ == "__main__":
    asyncio.run(main())
