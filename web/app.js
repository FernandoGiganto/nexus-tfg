const el = id => document.getElementById(id);
async function connect() {
  const link = location.hash.slice(1);
  history.replaceState(null, "", "/");
  if (link) {
    try {
      const response = await fetch("/api/session", {
        method: "POST", headers: {Authorization: "Bearer " + link}
      });
      if (response.ok) sessionStorage.token = (await response.json()).token;
    } catch {
      el("connection").textContent = "Error de acceso";
    }
  }
  await request();
  if (sessionStorage.token) timer = setInterval(() => request(), 2500);
}
let timer;
const buttons = [...document.querySelectorAll("button[data-action]")];
const automatic = () => document.querySelector('input[name="policy"]:checked').value === "auto";

function showPlan(review) {
  el("choose").hidden = review;
  el("plan").hidden = !review;
  el("choice").textContent = automatic() ? "Un arranque automático" : "Solo observar";
  const steps = document.querySelectorAll("#setup li");
  steps.forEach(step => step.removeAttribute("aria-current"));
  steps[Number(review)].setAttribute("aria-current", "step");
  el(review ? "plan-title" : "setup-title").focus();
}

el("review").onclick = () => showPlan(true);
el("back").onclick = () => showPlan(false);
el("deploy").onclick = async () => {
  if (busy) return;
  el("deploy").disabled = el("back").disabled = true;
  el("progress").hidden = false;
  try {
    await request(automatic() ? "install-armed" : "install");
  } finally {
    el("deploy").disabled = el("back").disabled = false;
    el("progress").hidden = true;
  }
};
let busy = false;

function render(d) {
  if (!d.installed && el("setup").hidden) {
    document.querySelector('input[value="observe"]').checked = true;
    el("choose").hidden = false;
    el("plan").hidden = true;
    const steps = document.querySelectorAll("#setup li");
    steps[0].setAttribute("aria-current", "step");
    steps[1].removeAttribute("aria-current");
  }
  el("setup").hidden = d.installed;
  el("project").textContent = d.project;
  el("managed").hidden = !d.installed;
  el("ai").hidden = !d.model || !d.installed;
  el("model").textContent = d.model + " · Solo lectura · Últimos 8 eventos";
  el("workspace").hidden = false;
  el("connection").textContent = "● Panel conectado";
  el("status").textContent = d.status;
  el("status").className = d.status === "Operativo" ? "ok" : "";
  el("info").textContent = d.installed
    ? d.project + " · " + (d.port ? "127.0.0.1:" + d.port : "Sin puerto activo")
    : "nginx:1.27-alpine · Sitio aislado en un puerto local libre. Sin volúmenes externos.";
  el("open").hidden = !d.port;
  el("open").href = "http://127.0.0.1:" + d.port;
  for (const b of buttons) {
    const a = b.dataset.action;
    if (b.closest(".switch")) {
      b.setAttribute("aria-pressed", String((a === "auto") === d.auto));
      b.disabled = !d.installed || b.getAttribute("aria-pressed") === "true";
    } else {
      b.disabled = false;
      b.hidden = !({fault: d.status === "Operativo",
        start: d.status === "Detenido", remove: d.installed, auto: d.attempted})[a];
    }
  }
  el("policy").textContent = !d.installed ? "Instala el servicio para configurar la recuperación."
    : !d.auto ? "Se registran los cambios sin intervenir."
    : d.attempted ? "Intento consumido. Revisa el historial antes de rearmar."
    : "Si el contenedor se detiene, se iniciará una vez y se comprobará el contenido HTTP.";
  el("count").textContent = d.events.length + " registros";
  const rows = d.events.map(([ts, message]) => {
    const row = document.createElement("div");
    const time = document.createElement("time");
    time.textContent = new Date(ts * 1000).toLocaleTimeString("es-ES");
    time.title = new Date(ts * 1000).toLocaleString("es-ES");
    row.append(time, message);
    return row;
  });
  el("events").replaceChildren(...(rows.length ? rows : ["La primera instalación aparecerá aquí."]));
}

async function request(action = "state") {
  if (busy) return;
  busy = true;
  if (action !== "state") {
    buttons.forEach(b => b.disabled = true);
    el("connection").textContent = "Ejecutando…";
    el("error").hidden = true;
  }
  try {
    const response = await fetch("/api/" + action, {
      method: "POST", headers: {Authorization: "Bearer " + sessionStorage.token}
    });
    if (!response.ok) {
      if (response.status === 401) {
        clearInterval(timer);
        sessionStorage.removeItem("token");
        el("workspace").hidden = true;
      }
      throw new Error(response.status === 401 ? "Usa el enlace de inicio. Si ya se utilizó o caducó, reinicia el panel con ./install.sh."
        : response.status === 409 ? "El estado cambió. Revisa el servicio."
        : "Operación fallida. Comprueba Docker y la disponibilidad de la imagen.");
    }
    render(await response.json());
    if (el("error").dataset.transient === "true") el("error").hidden = true;
  } catch (e) {
    el("connection").textContent = "Sin confirmar";
    el("error").textContent = e instanceof TypeError ? "Sin conexión con el panel." : e.message;
    el("error").dataset.transient = String(action === "state");
    el("error").hidden = false;
  } finally { busy = false; }
}

const prompts = {
  fault: "Se detendrá el Nginx de prueba. ¿Continuar?",
  remove: "¿Eliminar el proyecto Nginx y su red de prueba?",
  auto: "¿Autorizar un arranque automático si Nginx está detenido?"
};
buttons.forEach(b => b.onclick = () => {
  const action = b.dataset.action;
  if (!prompts[action] || confirm(prompts[action])) request(action);
});
connect();

el("diagnose").onclick = async () => {
  if (busy) return;
  busy = true;
  buttons.forEach(b => b.disabled = true);
  el("diagnose").disabled = true;
  el("report").textContent = "Consultando Ollama…";
  try {
    const response = await fetch("/api/diagnose", {
      method: "POST", headers: {Authorization: "Bearer " + sessionStorage.token}
    });
    if (!response.ok) throw new Error();
    const result = await response.json();
    el("report").textContent = "Estado analizado · " + result.status + " — " + result.report;
  } catch {
    el("report").textContent = "No se pudo obtener el informe. Comprueba Ollama y el modelo local.";
  } finally {
    el("diagnose").disabled = false;
    busy = false;
    await request();
  }
};
