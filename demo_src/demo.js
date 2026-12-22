// Демо-версия без сервера: тот же бэкенд на Python работает внутри браузера.
import { loadPyodide } from "https://cdn.jsdelivr.net/pyodide/v314.0.0/full/pyodide.mjs";

const START = `
import json, os
os.environ["ANALYTICS_DB"] = "/tmp/data.db"
from app.main import app

lifespan = app.router.lifespan_context(app)
await lifespan.__aenter__()

async def call(method, url, body):
    path, _, query = url.partition("?")
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "scheme": "https",
             "method": method, "path": path, "raw_path": path.encode(), "root_path": "",
             "query_string": query.encode(), "headers": [(b"content-type", b"application/json")],
             "client": None, "server": ("demo", 443)}
    messages = []

    async def receive():
        return {"type": "http.request", "body": body.encode(), "more_body": False}

    async def send(message):
        messages.append(message)

    await app(scope, receive, send)
    content = b"".join(m.get("body", b"") for m in messages[1:])
    return json.dumps({"status": messages[0]["status"], "body": json.loads(content) if content else None})
call
`;

// Первый экран показывается сразу из готовых ответов, пока бэкенд загружается.
const snapshot = fetch("snapshot.json").then((response) => response.json());

let call;
const ready = (async () => {
  const python = await loadPyodide();
  await python.loadPackage(["fastapi"], { messageCallback: () => {} });
  python.unpackArchive(await (await fetch("app.zip")).arrayBuffer(), "zip");
  call = await python.runPythonAsync(START);
})();
ready.catch(() => {});

window.demoApi = async (method, url, body) => {
  if (!call && method === "GET") {
    const saved = (await snapshot)[url];
    if (saved) return { status: 200, body: saved };
  }
  if (!call) {
    const box = document.querySelector("#message");
    box.textContent = "Расчёт запускается прямо в браузере, в первый раз это занимает до 15 секунд";
    box.hidden = false;
    await ready;
    box.hidden = true;
  }
  return JSON.parse(await call(method, url, body ? JSON.stringify(body) : ""));
};
