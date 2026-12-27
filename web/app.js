// NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
const remote = location.protocol === "https:";
const el = id => document.getElementById(id);
let link = remote ? "" : location.hash.slice(1);
history.replaceState(null, "", "/");
let timer;
let refresh;
let busy = false;
let selected = null;
let siteNames = {};
let persistent = false;
let installed = false;
let provider = "Ollama";
const endpoint = (site, action) => "/api/services/" + site + "/" + action;

function clearLogin() {
  el("initial-user").textContent = "";
  el("initial-password").textContent = "";
  el("first-login").close();
}
el("dismiss-login").onclick = clearLogin;
el("first-login").oncancel = clearLogin;
window.addEventListener("pagehide", clearLogin);

function signIn() {
  clearCopies();
  el("profile-dialog").close();
  el("new-profile").reset();
  templates = [];
  clearLogin();
  clearInterval(timer);
  selected = null;
  el("sites").replaceChildren();
  sessionStorage.removeItem("token");
  el("workspace").hidden = true;
  showAccounts(false);
  el("access").append(el("error"));
  el("access").hidden = false;
  el("connection").textContent = "";
  el("access-title").textContent = link ? "Primer acceso" : "Iniciar sesión";
  el("access-hint").hidden = !link;
  el("access-hint").textContent = "Usuario de 3 a 32 caracteres. Empieza por una letra y usa a–z, 0–9, guion o guion bajo. Contraseña de 15 a 128.";
  const password = el("credentials").elements.password;
  password.autocomplete = link ? "new-password" : "current-password";
  password.minLength = link ? 15 : 1;
  el("submit-auth").textContent = link ? "Crear administrador" : "Entrar";
  el("credentials").reset();
  el("new-viewer").reset();
  clearChat();
  el("bulletins").replaceChildren();
  delete el("bulletins").dataset.key;
  siteNames = {};
  el("new-viewer").elements.site.replaceChildren();
  el("viewers").replaceChildren();
  delete el("viewers").dataset.names;
}

async function connect() {
  if (link || !sessionStorage.token) return signIn();
  await request();
  if (sessionStorage.token) timer = setInterval(() => {
    if (!busy) refresh = request().finally(() => { refresh = null; });
  }, 2500);
}

async function accountAction(action, fields) {
  if (refresh) await refresh;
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
    if (action === "register" && result.registered) {
      link = "";
      signIn();
      el("access-hint").hidden = false;
      el("access-hint").textContent = "Cuenta creada. Confirma el arranque en el instalador. Cuando veas «NEXUS activo», inicia sesión aquí.";
      return;
    }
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
function showAccounts(open) {
  el("directory").hidden = !open;
  el("detail").hidden = open;
  el("accounts").setAttribute("aria-pressed", String(open));
  el("current-site").textContent = open ? "Accesos" : siteNames[selected] || "";
  for (const button of el("sites").children)
    button.setAttribute("aria-pressed", String(!open && button.id === "site-" + selected));
  if (!open) el("new-viewer").reset();
}
el("accounts").onclick = async () => {
  if (refresh) await refresh;
  if (!busy && !el("accounts").hidden && selected) showAccounts(el("directory").hidden);
};

function displayIdentity(d) {
  const admin = d.role === "admin";
  el("who").textContent = d.name + (admin ? "" : " · Solo lectura");
  el("who").title = admin ? "Administrador" : "Solo lectura";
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
  el(review ? "plan-title" : "setup-title").focus();
}

el("review").onclick = () => showPlan(true);
el("back").onclick = () => showPlan(false);
el("deploy").onclick = async () => {
  const site = selected;
  if (refresh) await refresh;
  if (busy || !site || selected !== site || el("setup").hidden || el("plan").hidden) return;
  el("deploy").disabled = el("back").disabled = true;
  el("progress").hidden = false;
  try {
    await request(automatic() ? "install-armed" : "install");
  } finally {
    el("deploy").disabled = el("back").disabled = false;
    el("progress").hidden = true;
  }
};
let templates = [];
const profileForm = el("new-profile");
const profileDialog = el("profile-dialog");
function updateTemplate() {
  const base = templates.find(item => item.id === profileForm.elements.template.value);
  profileForm.elements.check.replaceChildren(
    ...Object.entries(base.checks).map(([id, label]) => new Option(label, id))
  );
  for (const key of ["memory", "processes"]) {
    const field = profileForm.elements[key];
    field.min = field.value = base[key];
    field.max = 4 * base[key];
  }
}
profileForm.elements.template.onchange = updateTemplate;
el("add-profile").onclick = () => {
  if (busy || !templates.length) return;
  profileForm.reset();
  el("profile-error").hidden = true;
  profileForm.elements.template.replaceChildren(...templates.map(t => new Option(t.name,t.id)));
  updateTemplate();
  profileDialog.showModal();
};
el("cancel-profile").onclick = () => profileDialog.close();

async function changeProfile(fields, deleting = false) {
  if (refresh) await refresh;
  if (busy || (deleting && selected !== fields.id)) return;
  busy = true;
  const error = el(deleting ? "error" : "profile-error");
  error.hidden = true;
  try {
    const response = await fetch(deleting ? "/api/profiles/delete" : "/api/profiles", {
      method:"POST", headers:{"Content-Type":"application/json", Authorization:"Bearer "+sessionStorage.token},
      body:JSON.stringify(fields)
    });
    if (response.status === 401) return signIn();
    if (!response.ok) throw new Error(response.status === 400
      ? "Usa un nombre disponible con letras, números, espacios o guiones. Revisa los límites."
      : "No se pudo modificar el perfil. Revisa los servicios y los accesos.");
    const data = await response.json();
    profileDialog.close();
    render(data);
    el("site-" + data.site).scrollIntoView({block:"nearest",inline:"nearest"});
  } catch (e) {
    error.textContent = e instanceof TypeError ? "Sin conexión con el panel." : e.message;
    error.hidden = false;
  } finally { busy = false; }
}
profileForm.onsubmit = event => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(profileForm));
  changeProfile({...data, memory:Number(data.memory), processes:Number(data.processes)});
};
el("discard-profile").onclick = () => {
  if (confirm("¿Eliminar el perfil " + siteNames[selected] + "?")) changeProfile({id:selected},true);
};

function displaySites(d) {
  templates = d.templates || [];
  el("add-profile").hidden = !templates.length;
  el("discard-profile").hidden = !d.can_delete;
  siteNames = Object.fromEntries(d.sites.map(site => [site.id,site.label]));
  for (const button of [...el("sites").children])
    if (!siteNames[button.id.slice(5)]) button.remove();
  for (const option of [...el("new-viewer").elements.site.options])
    if (!siteNames[option.value]) option.remove();
  for (const site of d.sites) {
    let button = el("site-" + site.id);
    if (!button) {
      button = el("site-button").content.firstElementChild.cloneNode(true);
      button.id = "site-" + site.id;
      button.querySelector("span").textContent = siteNames[site.id];
      button.querySelector("use").setAttribute("href","#i-" + site.icon);
      if (d.role === "admin") el("new-viewer").elements.site.add(new Option(site.label,site.id));
      button.onclick = async () => {
        if (refresh) await refresh;
        if (busy || !button.isConnected) return;
        if (site.id !== selected) request("state", site.id);
        else showAccounts(false);
      };
      el("sites").append(button);
    }
    const policy = site.auto ? (site.attempted ? "Intento agotado" : "Un arranque") : "Observación";
    const detail = site.status === "Sin instalar" ? "" : " · " + policy;
    button.title = site.status + detail;
    button.setAttribute("aria-label", siteNames[site.id] + " · " + button.title);
    button.dataset.status = site.status;
    button.setAttribute("aria-pressed", String(el("directory").hidden && site.id === d.site));
  }
  if (el("directory").hidden) el("current-site").textContent = siteNames[d.site];
}

function displayPlan(d) {
  const plan = d.plan;
  el("setup-title").textContent = plan.persistent
    ? (d.retained ? "Reinstalación" : "Instalación") : "Configura " + plan.name;
  el("description").hidden = !plan.persistent;
  el("description").textContent = d.retained ? "Volumen conservado" : plan.storage;
  el("image").textContent = plan.image;
  el("check-plan").textContent = plan.check;
  el("limits").textContent = plan.memory + " MiB · " + plan.processes + " procesos";
  el("data-plan").textContent = d.retained ? "Reutilizar volumen conservado"
    : plan.persistent ? "Nuevo volumen local · " + plan.storage : "Sin volumen persistente";
  persistent = plan.persistent;
  el("verification").textContent = d.retained ? "Accede con tu cuenta anterior." : plan.notice;
  el("install-label").textContent = (d.retained ? "Reinstalar " : "Instalar ") + plan.name;
  el("application").textContent = plan.name;
  el("application").hidden = siteNames[d.site] === plan.name;
  el("open-label").textContent = plan.persistent ? "Abrir " + plan.name : "Abrir sitio";
}

const copyDialog = el("copy-dialog");
const copyTitles = {create:"Crear copia", restore:"Restaurar copia", delete:"Eliminar copia"};
let copyPlan = null;
let copies = null;

function clearCopies() {
  copyDialog.close();
  copyPlan = copies = null;
  el("copy-form").reset();
  el("copies").open = false;
  el("copy-list").replaceChildren();
  delete el("copy-list").dataset.key;
  el("copy-status").textContent = "";
  el("copy-target").textContent = "";
  el("open-restored").onclick = null;
}

function copyLabel(item) {
  return new Date(item.created).toLocaleString("es-ES") + " · " +
    (item.size / 1048576).toLocaleString("es-ES",{maximumFractionDigits:2}) + " MiB";
}

function displayCopies(d, changed) {
  if (changed || !d.copies) clearCopies();
  copies = d.copies;
  el("copies").hidden = !copies || !(d.installed || d.retained || copies.items.length);
  if (!copies) return;
  const {items, busy, running, result} = copies;
  el("copy-count").textContent = items.length ? " · " + items.length : "";
  el("create-copy").disabled = busy || !copies.can_create;
  const pending = {create:"Creando copia…", restore:"Restaurando en un perfil nuevo…", delete:"Eliminando copia…"};
  const status = el("copy-status");
  status.classList.toggle("failed", Boolean(result.error));
  status.textContent = pending[result.operation] || result.error ||
    (busy && !running ? "Hay otra copia en curso." : copies.full ? "Límite de copias alcanzado."
      : result.message || (!items.length ? "Sin copias locales." : ""));
  const open = el("open-restored");
  open.hidden = !siteNames[result.profile];
  if (!open.hidden) {
    open.textContent = "Abrir " + siteNames[result.profile];
    open.onclick = () => el("site-" + result.profile).click();
  }
  const list = el("copy-list");
  const key = JSON.stringify([items,busy]);
  if (key === list.dataset.key) return;
  list.dataset.key = key;
  list.replaceChildren(...items.map(item => {
    const row = document.createElement("div");
    const time = document.createElement("time");
    time.dateTime = new Date(item.created).toISOString();
    time.textContent = copyLabel(item);
    row.append(time);
    for (const operation of ["restore","delete"]) {
      const button = document.createElement("button");
      button.textContent = operation === "restore" ? "Restaurar" : "Eliminar";
      button.className = operation === "restore" ? "sub" : "sub danger";
      button.disabled = busy;
      button.setAttribute("aria-label",copyTitles[operation] + " · " + time.textContent);
      button.onclick = () => prepareCopy(operation,item);
      row.append(button);
    }
    return row;
  }));
}

async function sendCopy(site, fields) {
  if (refresh) await refresh;
  if (busy || !site || selected !== site) return;
  busy = true;
  el("confirm-copy").disabled = true;
  const error = copyDialog.open ? el("copy-error") : el("copy-status");
  try {
    const response = await fetch(endpoint(site,"copies"), {
      method:"POST",
      headers:{"Content-Type":"application/json", Authorization:"Bearer "+sessionStorage.token},
      body:JSON.stringify(fields)
    });
    if (response.status === 401) return signIn();
    if (!response.ok) {
      error.hidden = false;
      error.textContent = response.status === 400 ? "Usa un nombre válido y disponible."
        : "Revisa el estado, el límite de perfiles y la copia. Vuelve a preparar la operación.";
      return;
    }
    return await response.json();
  } catch {
    error.hidden = false;
    error.textContent = "Sin confirmación. Comprueba el historial y las copias.";
  } finally {
    busy = false;
    el("confirm-copy").disabled = false;
  }
}

async function prepareCopy(operation, item) {
  const plan = await sendCopy(selected, {operation,id:item?.id});
  if (!plan || plan.site !== selected || plan.operation !== operation) return;
  copyPlan = plan;
  el("copy-form").reset();
  el("copy-error").hidden = true;
  el("copy-title").textContent = el("confirm-copy").textContent = copyTitles[operation];
  el("confirm-copy").classList.toggle("danger", operation === "delete");
  el("copy-target").textContent = siteNames[selected] + (item ? " · " + copyLabel(item) : "");
  el("copy-note").textContent = operation === "delete"
    ? "Se borrará esta copia local de forma permanente. El volumen se conserva."
    : operation === "restore"
    ? "Se duplicarán los datos, cuentas y secretos en un perfil detenido. El original se conserva. Evita arrancar ambos a la vez."
    : (plan.pause ? "NEXUS detendrá este servicio y comprobará su arranque al terminar." : "El servicio seguirá detenido.")
      + " La copia local puede contener secretos sin cifrar.";
  el("copy-name").disabled = el("copy-label").hidden = operation !== "restore";
  copyDialog.showModal();
  if (operation === "restore") el("copy-name").focus();
}

el("create-copy").onclick = () => prepareCopy("create");
el("cancel-copy").onclick = () => copyDialog.close();
copyDialog.onclose = () => {
  copyPlan = null;
  el("copy-form").reset();
};
el("copy-form").onsubmit = async event => {
  event.preventDefault();
  if (!copyPlan || copyPlan.site !== selected) return;
  const fields = {confirm:copyPlan.token};
  if (copyPlan.operation === "restore") fields.name = el("copy-name").value.trim();
  if ((await sendCopy(copyPlan.site, fields))?.accepted) {
    copyDialog.close();
    await request();
  }
};

function displaySecurity(d, changed) {
  const panel = el("security");
  panel.hidden = !d.security;
  if (changed) panel.open = false;
  if (panel.hidden) return;
  const patch = d.patch;
  const available = patch?.available;
  el("updates").hidden = !patch;
  el("patch-state").textContent = available ? "Parche disponible · " + patch.target
    : !patch?.supported ? "Actualización manual · Datos persistentes"
    : patch.automatic ? "Parches automáticos del catálogo activados" : "Parches automáticos desactivados";
  const issues = d.security.flatMap(item => item.notices);
  const hits = issues.filter(n => !n.uncertain).length;
  const labels = [];
  if (available) labels.push("Parche disponible");
  if (hits) labels.push(hits + (hits === 1 ? " coincidencia" : " coincidencias"));
  if (issues.length > hits) labels.push((issues.length - hits) + " por revisar");
  if (d.security.some(item => item.failed)) labels.push("Datos incompletos");
  el("risk").textContent = labels.join(" · ");
  const list = el("bulletins");
  const key = JSON.stringify(d.security);
  if (list.dataset.key === key) return;
  list.dataset.key = key;
  const levels = {high:"Alta", critical:"Crítica", medium:"Media", low:"Baja", unknown:""};
  list.replaceChildren(...d.security.map(item => {
    const row = document.createElement("details");
    const title = document.createElement("summary");
    const when = item.checked ? new Date(item.checked * 1000).toLocaleString("es-ES") : "";
    const status = !item.version ? "Versión sin verificar"
      : item.failed ? "Fuente no disponible" : !item.checked ? "Pendiente"
      : item.notices.length ? item.notices.length + " por revisar" : "Sin coincidencias";
    title.textContent = [item.name, item.version, "·", status].join(" ");
    row.append(title);
    const date = document.createElement("p");
    date.textContent = when ? "Última consulta · " + when : "Sin datos recientes";
    row.append(date);
    for (const notice of item.notices) {
      const line = document.createElement("p");
      const link = document.createElement("a");
      link.href = notice.url;
      link.textContent = notice.identifier;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      line.append(link);
      if (notice.uncertain) line.append(" · Verificar versión");
      if (levels[notice.severity]) line.append(" · " + levels[notice.severity]);
      if (notice.fixed) line.append(" · Corrección publicada en " + notice.fixed);
      row.append(line);
    }
    return row;
  }));
}

function render(d) {
  const changed = selected !== d.site;
  if (changed || installed !== d.installed) clearChat();
  installed = d.installed;
  if (changed) {
    el("error").hidden = true;
    el("events").scrollTop = 0;
    selected = d.site;
    el("content").prepend(el("error"));
    showAccounts(false);
  }
  displaySites(d);
  displayIdentity(d);
  displayPlan(d);
  displaySecurity(d, changed);
  displayCopies(d, changed);
  setChatMode();
  const blocked = d.status === "Identidad sin verificar";
  if (!d.installed && (changed || el("setup").hidden)) {
    document.querySelector('input[value="observe"]').checked = true;
    el("choose").hidden = false;
    el("plan").hidden = true;
  }
  el("setup").hidden = d.installed || d.role !== "admin";
  el("project").textContent = d.project;
  el("managed").hidden = !d.installed;
  el("assistant").hidden = d.role !== "admin";
  el("model-option").hidden = !d.model || !d.installed;
  provider = d.model === "codex" ? "Codex" : "Ollama";
  el("model").textContent = d.model ? "Preguntar a " + (provider === "Codex" ? provider : d.model) + " · Solo lectura" : "";
  el("privacy").textContent = provider === "Codex"
    ? "OpenAI recibirá la pregunta, la aplicación, su estado y el permiso. Usa cuota de Codex. Evita incluir secretos."
    : "Se enviarán la pregunta y hasta 8 eventos a Ollama. Evita incluir secretos.";
  el("workspace").hidden = false;
  el("connection").textContent = "";
  el("check-failure").hidden = !d.failure;
  el("check-failure").textContent = d.failure || "";
  el("status").textContent = d.status;
  el("status").className = d.status === "Operativo" ? "ok" : "";
  el("info").textContent = blocked
    ? d.project + " · Revisa los recursos en Docker."
    : remote || (d.role === "viewer" && d.plan.persistent) ? d.project
    : d.installed
    ? d.project + " · " + (d.port ? "127.0.0.1:" + d.port : "Sin puerto activo")
    : "";
  el("open").hidden = remote || !d.port;
  if (remote || !d.port) el("open").removeAttribute("href");
  else el("open").href = "http://127.0.0.1:" + d.port;
  for (const b of buttons) {
    const a = b.dataset.action;
    if (b.closest("#security")) {
      b.disabled = a !== "patch-off" && d.status !== "Operativo";
      b.hidden = !d.patch?.supported || !(a === "patch" ? d.patch.available
        : a === "patch-off" ? d.patch.automatic : !d.patch.automatic);
    } else if (b.closest(".switch")) {
      b.setAttribute("aria-pressed", String((a === "auto") === d.auto));
      b.disabled = blocked || !d.installed || b.getAttribute("aria-pressed") === "true";
    } else {
      b.disabled = false;
      b.hidden = blocked || !({fault: d.status === "Operativo",
        start: d.status === "Detenido", remove: d.installed, auto: d.attempted})[a];
    }
    if (copies?.running) b.disabled = true;
  }
  el("review").disabled = el("deploy").disabled = Boolean(copies?.running);
  el("policy").textContent = blocked ? "Intervención bloqueada."
    : !d.installed ? "Instala el servicio para configurar la recuperación."
    : !d.auto ? "Sin arranque automático."
    : d.attempted ? "Intento consumido."
    : "Un intento disponible.";
  el("log").hidden = !d.events.length;
  const rows = d.events.map(([ts, message]) => {
    const row = document.createElement("div");
    const time = document.createElement("time");
    time.textContent = new Date(ts * 1000).toLocaleTimeString("es-ES");
    time.title = new Date(ts * 1000).toLocaleString("es-ES");
    row.append(time, message);
    return row;
  });
  el("events").replaceChildren(...rows);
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
    if (data.first_login) {
      el("login-service").textContent = data.plan.name;
      el("initial-user").textContent = data.first_login.username;
      el("initial-password").textContent = data.first_login.password;
      el("first-login").showModal();
    }
    if (el("error").dataset.transient === "true") el("error").hidden = true;
  } catch (e) {
    el("connection").textContent = "Sin confirmar";
    el("error").textContent = e instanceof TypeError ? "Sin conexión con el panel." : e.message;
    el("error").dataset.transient = String(action === "state");
    el("error").hidden = false;
  } finally { busy = false; }
}

const prompts = {
  patch: "Se verificará la nueva versión y se retirará la anterior. Cambiarán el proyecto y el puerto. ¿Aplicar el parche?",
  "patch-on": "¿Autorizar parches del catálogo para este servicio? Se sustituirá el proyecto y cambiará el puerto tras cada parche.",
  fault: "Se detendrá el servicio. ¿Continuar?",
  remove: "¿Retirar el contenedor y su red?",
  auto: "¿Autorizar un arranque automático si el servicio está detenido?"
};
buttons.forEach(b => b.onclick = async () => {
  const site = selected;
  if (refresh) await refresh;
  if (busy || !site || selected !== site || b.disabled || b.closest("[hidden]")) return;
  const action = b.dataset.action;
  const prompt = persistent && action === "remove"
    ? "Se conservará el volumen con los datos. ¿Retirar el contenedor y su red?" : prompts[action];
  if (!prompt || confirm(siteNames[selected] + " · " + prompt)) request(action);
});
function setChatMode() {
  const model = el("use-model").checked;
  el("privacy").hidden = !model;
  el("question").placeholder = model ? "Pregunta sobre este servicio" : copies ? "Estado, historial o copias" : "Estado, historial o plan";
}

function clearChat() {
  el("thread").replaceChildren();
  el("question").value = "";
  el("chat-status").textContent = "";
  el("assistant").open = false;
  el("use-model").checked = false;
  setChatMode();
}

function appendExchange(question, reply, source) {
  const thread = el("thread");
  const prompt = document.createElement("p");
  const response = document.createElement("p");
  prompt.textContent = "› " + question;
  if (source) {
    const annotation = document.createElement("b");
    annotation.textContent = source;
    response.append(annotation, provider + " · ");
  }
  response.append(reply);
  thread.append(prompt, response);
  while (thread.childElementCount > 12) thread.firstElementChild.remove();
  thread.scrollTop = thread.scrollHeight;
}

window.addEventListener("pagehide", clearChat);
el("use-model").onchange = setChatMode;
el("chat").onsubmit = async event => {
  event.preventDefault();
  if (refresh) await refresh;
  const message = el("question").value.trim();
  if (busy || !message || !selected) return;
  const site = selected;
  let intent;
  const mode = el("use-model").checked ? "model" : "local";
  busy = true;
  el("send").disabled = el("use-model").disabled = true;
  el("question").value = "";
  el("chat-status").textContent = mode === "model" ? "Consultando " + provider + "…" : "";
  try {
    const response = await fetch(endpoint(site,"chat"), {
      method:"POST",
      headers:{"Content-Type":"application/json", Authorization:"Bearer "+sessionStorage.token},
      body:JSON.stringify({message,mode})
    });
    if (response.status === 401) return signIn();
    if (!response.ok) throw new Error();
    const data = await response.json();
    if (data.site !== selected || site !== selected) return;
    if (mode === "local" && data.review && data.review.site === site && !data.review.installed) {
      render(data.review);
      document.querySelector('input[value="observe"]').checked = true;
      showPlan(true);
    } else {
      el("question").focus();
    }
    const source = mode === "model" ? "NEXUS · " + data.status + " · " + data.recovery : "";
    appendExchange(message, data.text, source);
    intent = data.copies;
    el("chat-status").textContent = "";
  } catch {
    el("chat-status").textContent = mode === "model" ? "Consulta fallida. Comprueba el acceso a " + provider + "." : "No se pudo consultar el servicio.";
  } finally {
    el("send").disabled = el("use-model").disabled = false;
    busy = false;
  }
  if (copies && ["list","create","restore"].includes(intent)) {
    if (el("copies").hidden) {
      el("chat-status").textContent = "Este servicio aún no tiene datos.";
      return;
    }
    el("copies").open = true;
    el("copies").scrollIntoView({block:"nearest"});
    if (intent === "create" && !el("create-copy").disabled) await prepareCopy("create");
    if (intent === "restore" && !copies.busy && copies.items.length)
      await prepareCopy("restore",copies.items[0]);
  }
};
connect();
