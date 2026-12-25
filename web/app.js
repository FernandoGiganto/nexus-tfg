const el = id => document.getElementById(id);
let link = location.hash.slice(1);
history.replaceState(null, "", "/");
let timer;
let busy = false;
let selected = null;
const siteNames = {web:"Sitio 1", "web-2":"Sitio 2"};
const endpoint = (site, action) => "/api/services/" + site + "/" + action;

function signIn() {
  clearInterval(timer);
  selected = null;
  el("sites").replaceChildren();
  sessionStorage.removeItem("token");
  el("workspace").hidden = true;
  el("directory").hidden = true;
  el("access").hidden = false;
  el("connection").textContent = "Acceso local";
  el("access-title").textContent = link ? "Crear administrador" : "Iniciar sesión";
  el("access-hint").textContent = link
    ? "Elige un usuario de 3 a 32 caracteres que empiece por una letra minúscula. Usa letras a–z, números, guion o guion bajo y una contraseña de 15 a 128 caracteres."
    : "En el primer acceso utiliza el enlace privado de la terminal.";
  const password = el("credentials").elements.password;
  password.autocomplete = link ? "new-password" : "current-password";
  password.minLength = link ? 15 : 1;
  el("submit-auth").textContent = link ? "Crear administrador" : "Entrar";
  el("credentials").reset();
  el("new-viewer").reset();
  el("report").textContent = "";
  el("viewers").replaceChildren();
  delete el("viewers").dataset.names;
}

async function connect() {
  if (link || !sessionStorage.token) return signIn();
  await request();
  if (sessionStorage.token) timer = setInterval(() => request(), 2500);
}

async function accountAction(action, fields) {
  if (busy) return;
  busy = true;
  el("error").hidden = true;
  try {
    const response = await fetch("/api/"+action, {
      method: "POST",
      headers: {"Content-Type":"application/json", Authorization:"Bearer "+(link || sessionStorage.token || "")},
      body: JSON.stringify(fields)
    });
    if (!response.ok) {
      const messages = {
        400:"Revisa el usuario, la longitud de la contraseña y si la cuenta ya existe.",
        401:link ? "Enlace caducado o utilizado. Abre la dirección sin el enlace para entrar." : "Usuario o contraseña incorrectos, o sesión caducada.",
        403:"Se requiere una cuenta de administrador.",
        429:"Demasiados intentos. Espera un minuto."
      };
      throw new Error(messages[response.status] || "No se pudo completar la operación.");
    }
    const result = await response.json();
    if (action === "logout") {
      signIn();
      location.reload();
      return;
    }
    if (result.token) {
      sessionStorage.token = result.token;
      link = "";
      el("credentials").reset();
      el("access").hidden = true;
    }
    el("new-viewer").reset();
    busy = false;
    if (result.token) await connect();
    else await request();
  } catch (error) {
    el("error").textContent = error.message;
    el("error").dataset.transient = "false";
    el("error").hidden = false;
  } finally { busy = false; }
}

function submitAccount(event, action) {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(event.currentTarget));
  event.currentTarget.elements.password.value = "";
  accountAction(action, data);
}
el("credentials").onsubmit = event => submitAccount(event, link ? "register" : "login");
el("new-viewer").onsubmit = event => submitAccount(event, "viewer");
el("logout").onclick = () => accountAction("logout");
el("accounts").onclick = () => { el("directory").hidden = !el("directory").hidden; };

function displayIdentity(d) {
  const admin = d.role === "admin";
  el("who").textContent = d.name+" · "+(admin ? "Administrador" : "Solo lectura");
  el("accounts").hidden = !admin;
  el("empty-viewer").hidden = admin || d.installed;
  el("workspace").classList.toggle("readonly",!admin);
  const names = d.viewers || [];
  if (el("viewers").dataset.names !== JSON.stringify(names)) {
    el("viewers").dataset.names = JSON.stringify(names);
    el("viewers").replaceChildren(...names.map(({name,site}) => {
      const row = document.createElement("div");
      const remove = document.createElement("button");
      remove.textContent = "Revocar acceso";
      remove.className = "sub";
      remove.onclick = () => {
        if (confirm("¿Eliminar la cuenta de consulta de "+name+" y cerrar su sesión?"))
          accountAction("revoke",{name});
      };
      row.append(name+" · "+siteNames[site],remove);
      return row;
    }));
  }
}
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
function displaySites(d) {
  for (const site of d.sites) {
    let button = el("site-" + site.id);
    if (!button) {
      button = el("site-button").content.firstElementChild.cloneNode(true);
      button.id = "site-" + site.id;
      button.querySelector("b").textContent = siteNames[site.id];
      button.onclick = () => {
        if (site.id !== selected) request("state", site.id);
      };
      el("sites").append(button);
    }
    const policy = site.auto ? (site.attempted ? "Intento agotado" : "Un arranque") : "Observación";
    const detail = site.status === "Sin instalar" ? "" : " · " + policy;
    button.querySelector("small").textContent = "Nginx · " + site.status + detail;
    button.setAttribute("aria-pressed", String(site.id === d.site));
  }
  el("current-site").textContent = siteNames[d.site];
  el("setup-site").textContent = siteNames[d.site].toUpperCase() + " / DESPLIEGUE";
}

function render(d) {
  const changed = selected !== d.site;
  if (changed || !d.installed) el("report").textContent = "";
  if (changed) {
    el("error").hidden = true;
    el("events").scrollTop = 0;
    selected = d.site;
  }
  displaySites(d);
  displayIdentity(d);
  const blocked = d.status === "Identidad sin verificar";
  if (!d.installed && (changed || el("setup").hidden)) {
    document.querySelector('input[value="observe"]').checked = true;
    el("choose").hidden = false;
    el("plan").hidden = true;
    const steps = document.querySelectorAll("#setup li");
    steps[0].setAttribute("aria-current", "step");
    steps[1].removeAttribute("aria-current");
  }
  el("setup").hidden = d.installed || d.role !== "admin";
  el("project").textContent = d.project;
  el("managed").hidden = !d.installed;
  el("ai").hidden = !d.model || !d.installed;
  el("model").textContent = d.model + " · Solo lectura · Últimos 8 eventos";
  el("workspace").hidden = false;
  el("connection").textContent = "● Panel conectado";
  el("status").textContent = d.status;
  el("status").className = d.status === "Operativo" ? "ok" : "";
  el("info").textContent = blocked
    ? d.project + " · Comprueba el contenedor y la red desde el servidor."
    : d.installed
    ? d.project + " · " + (d.port ? "127.0.0.1:" + d.port : "Sin puerto activo")
    : "nginx:1.27-alpine · Sitio aislado en un puerto local libre. Sin volúmenes externos.";
  el("open").hidden = !d.port;
  el("open").href = "http://127.0.0.1:" + d.port;
  for (const b of buttons) {
    const a = b.dataset.action;
    if (b.closest(".switch")) {
      b.setAttribute("aria-pressed", String((a === "auto") === d.auto));
      b.disabled = blocked || !d.installed || b.getAttribute("aria-pressed") === "true";
    } else {
      b.disabled = false;
      b.hidden = blocked || !({fault: d.status === "Operativo",
        start: d.status === "Detenido", remove: d.installed, auto: d.attempted})[a];
    }
  }
  el("policy").textContent = blocked ? "Intervención bloqueada. Para una instalación anterior, consulta la vinculación en el manual."
    : !d.installed ? "Instala el servicio para configurar la recuperación."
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

async function request(action = "state", site = selected) {
  if (busy) return;
  busy = true;
  if (action !== "state") {
    buttons.forEach(b => b.disabled = true);
    el("connection").textContent = "Ejecutando…";
    el("error").hidden = true;
  }
  try {
    const route = site ? endpoint(site, action) : "/api/overview";
    const response = await fetch(route, {
      method: "POST", headers: {Authorization: "Bearer " + sessionStorage.token}
    });
    if (!response.ok) {
      if (response.status === 401) {
        signIn();
      }
      if (response.status === 409 && (await response.json()).error === "ownership") {
        throw new Error("No se pudo verificar la identidad del proyecto. Revisa los recursos en Docker.");
      }
      throw new Error(response.status === 401 ? "Sesión caducada. Vuelve a entrar."
        : response.status === 409 ? "El estado cambió. Revisa el servicio."
        : "Operación fallida. Comprueba Docker y la disponibilidad de la imagen.");
    }
    const data = await response.json();
    if (site && site !== data.site) throw new Error("Respuesta de otro sitio.");
    render(data);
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
  if (!prompts[action] || confirm(siteNames[selected] + " · " + prompts[action])) request(action);
});
connect();

el("diagnose").onclick = async () => {
  if (busy) return;
  busy = true;
  buttons.forEach(b => b.disabled = true);
  el("diagnose").disabled = true;
  el("report").textContent = "Consultando Ollama…";
  try {
    const response = await fetch(endpoint(selected, "diagnose"), {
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
