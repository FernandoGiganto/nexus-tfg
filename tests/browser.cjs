// NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
const {chromium} = require("playwright-core");
const {execFileSync, spawn} = require("node:child_process");
const {once} = require("node:events");
const fs = require("node:fs");
const assert = require("node:assert/strict");

(async () => {
  const dir = fs.mkdtempSync("/tmp/nexus-lab-");
  const server = spawn("./install.sh", [], {
    env: {...process.env, NEXUS_STATE: dir, NEXUS_PORT: "18787", NEXUS_MODEL:"codex"}
  });
  const url = await new Promise((resolve, reject) => {
    server.stdout.on("data", data => {
      const match = data.toString().match(/http:\/\/127\.0\.0\.1:\d+\/#[\w-]+/);
      if (match) resolve(match[0]);
    });
    server.stderr.on("data", data => process.stderr.write(data));
    server.on("exit", () => reject(new Error("No se pudo iniciar el panel")));
  });
  let browser;
  let cleanedVolume = false;
  try {
    browser = await chromium.launch({executablePath:process.env.CHROME_PATH});
    const page = await browser.newPage();
    page.on("dialog", d => d.accept());
    const errors = [];
    page.on("pageerror", e => errors.push(e.message));
    const origin = new URL(url).origin;
    const headers = {Origin: origin, Authorization: "Bearer "+url.split("#")[1]};
    const post = (action, h) => page.request.post(origin+"/api/"+action, {headers:h});
    assert.equal((await post("install", headers)).status(), 401);
    assert.equal((await post("register", {...headers, Origin:"https://example.org"})).status(), 403);
    if (process.env.NEXUS_SHOTS) {
      // Las capturas del manual excluyen el inventario de software del anfitrión.
      await page.addInitScript(() => {
        const read = Response.prototype.json;
        Response.prototype.json = async function() {
          const data = await read.call(this);
          for (const snapshot of [data,data?.review]) {
            if (snapshot?.security) snapshot.security = snapshot.security.filter(row =>
              row.name === snapshot.plan.name);
          }
          return data;
        };
      });
    }
    await page.goto(url);
    const click = action => page.locator('[data-action="'+action+'"]:visible').first().click();
    const status = label => page.getByText(label, {exact:true}).first().waitFor();
    const docker = (...args) => execFileSync("docker",args,{encoding:"utf8",timeout:20000}).trim();
    const credentials = {name:"admin", password:require("node:crypto").randomBytes(24).toString("hex")};
    const reader = {name:"lector", password:require("node:crypto").randomBytes(24).toString("hex")};
    const fillAccount = async (target, form, account) => {
      await target.locator(form+' [name="name"]').fill(account.name);
      await target.locator(form+' [name="password"]').fill(account.password);
      await target.locator(form+' button').click();
    };
    // El panel temporal termina tras el alta. La prueba de systemd corre en la VM.
    const setup = spawn("python3",["-B","-m","nexus","--registration-only"],{
      env:{...process.env,NEXUS_STATE:dir+"/enroll",NEXUS_PORT:"18789",NEXUS_REMOTE:"local"}
    });
    const closed = once(setup,"exit");
    try {
      const initial = await new Promise((resolve,reject) => {
        setup.stdout.on("data", data => {
          const match = data.toString().match(/http:\/\/127\.0\.0\.1:18789\/#[\w-]+/);
          if (match) resolve(match[0]);
        });
        closed.then(() => reject(new Error("Panel temporal no disponible")));
      });
      const enrollment = await browser.newPage();
      await enrollment.goto(initial);
      await fillAccount(enrollment,"#credentials",credentials);
      await enrollment.getByText("Cuenta creada.",{exact:false}).waitFor();
      assert.equal(await enrollment.evaluate(() => sessionStorage.getItem("token")),null);
      await enrollment.close();
      assert.equal((await closed)[0],0);
    } finally {
      if (setup.exitCode === null) setup.kill("SIGINT");
    }
    await page.locator("#access-title").waitFor();
    await page.evaluate(() => document.fonts.ready);
    if (process.env.NEXUS_SHOTS)
      await page.screenshot({path:process.env.NEXUS_SHOTS+"/alta.png",fullPage:true});
    assert.equal(await page.evaluate(() => getComputedStyle(document.body).backgroundColor),"rgb(18, 18, 18)");
    assert.equal(await page.locator("#submit-auth").evaluate(b => getComputedStyle(b).backgroundColor),"rgb(230, 142, 13)");
    await fillAccount(page,"#credentials",credentials);
    await status("Configura Nginx");
    assert.equal((await page.request.post(origin+"/api/register",{headers,data:credentials})).status(),401);
    headers.Authorization="Bearer "+await page.evaluate(() => sessionStorage.token);
    assert.equal((await post("monitor",headers)).status(),404);
    await page.reload();
    await status("Configura Nginx");
    await page.evaluate(() => document.fonts.ready);
    assert(await page.evaluate(() => document.fonts.check("14px OpenMono")));
    const capture = async name => {
      if (process.env.NEXUS_SHOTS)
        await page.screenshot({path:process.env.NEXUS_SHOTS+"/"+name+".png",fullPage:true});
    };
    const fits = async () => assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await page.locator("#accounts").click();
    assert.equal(await page.locator("#new-viewer option").count(),await page.locator("#sites button").count());
    await page.selectOption('#new-viewer select', 'web-2');
    await fillAccount(page,"#new-viewer",reader);
    await status("Revocar acceso");
    const observer = await browser.newPage();
    await observer.goto(origin);
    await fillAccount(observer,"#credentials",reader);
    await observer.locator("#empty-viewer").waitFor();
    assert.equal(await observer.locator("#deploy").isVisible(),false);
    assert.equal(await observer.locator("#sites button").count(),1);
    assert(await observer.locator("#site-web-2").isVisible());
    assert(await observer.locator("#assistant").isHidden());
    assert(await observer.locator("#security").isHidden());
    assert(await observer.locator("#add-profile").isHidden());
    const viewerToken = await observer.evaluate(() => sessionStorage.token);
    assert.equal((await post("install",{Origin:origin,Authorization:"Bearer "+viewerToken})).status(),403);
    assert.equal((await post("state",{Origin:origin,Authorization:"Bearer "+viewerToken})).status(),403);
    await capture("accesos");
    await page.getByText("Revocar acceso").click();
    await observer.locator("#access").waitFor();
    await observer.close();
    await page.locator("#accounts").click();
    await page.locator("#logout").click();
    await page.getByText("Iniciar sesión",{exact:true}).waitFor();
    await page.evaluate(() => document.fonts.ready);
    await capture("inicio");
    assert.equal((await post("state",headers)).status(),401);
    await fillAccount(page,"#credentials",credentials);
    await status("Configura Nginx");
    await capture("asistente");
    await page.locator("#add-profile").click();
    const template = page.locator('#new-profile [name=template]');
    const check = page.locator('#new-profile [name=check]');
    await check.selectOption("not-found");
    for (const [id,extra] of [["kuma","dashboard"],["gitea","login"],["web","not-found"]]) {
      await template.selectOption(id);
      assert.equal(await check.inputValue(),"standard");
      assert.deepEqual(await check.locator("option").evaluateAll(items=>items.map(i=>i.value)),["standard",extra]);
      await check.selectOption(extra);
    }
    await page.fill('#new-profile [name=name]', "Biblioteca");
    await page.fill('#new-profile [name=memory]', "96");
    await page.fill('#new-profile [name=processes]', "48");
    await capture("perfil");
    await page.setViewportSize({width:375,height:812});
    await fits();
    assert(await page.locator("#profile-dialog").evaluate(el => el.scrollWidth <= el.clientWidth));
    await capture("perfil-movil");
    await page.locator("#new-profile [type=submit]").click();
    await page.locator("#current-site").getByText("Biblioteca",{exact:true}).waitFor();
    await fits();
    const profile = Object.keys(JSON.parse(fs.readFileSync(dir+"/profiles.json")))[0];
    const profileState = () => JSON.parse(fs.readFileSync(dir+"/state-"+profile+".json"));
    assert(!profileState().installed);
    await page.locator('input[value="auto"]').check();
    await page.locator("#review").click();
    await status("96 MiB · 48 procesos");
    await status("Contenido y 404");
    await page.locator("#deploy").click();
    await status("Operativo");
    const cid = profileState().resources.container;
    const instance = JSON.parse(docker("container","inspect",cid))[0];
    assert.equal(instance.Id,cid);
    assert.equal(instance.Config.Labels["com.docker.compose.project"],profileState().project);
    assert.equal(instance.HostConfig.Memory,96*1024*1024);
    assert.equal(instance.HostConfig.PidsLimit,48);
    // Solo en el Nginx efímero. Mantener la portada válida y cambiar la respuesta de las demás rutas.
    const changeFallback = (from,to) => {
      docker("exec",cid,"sed","-i","s/return "+from+";/return "+to+";/","/tmp/nginx.conf");
      docker("exec",cid,"nginx","-c","/tmp/nginx.conf","-s","reload");
    };
    changeFallback(404,200);
    await status("Degradado");
    assert.equal(profileState().auto,true);
    assert.equal(profileState().attempted,false);
    assert(await page.locator('[data-action="start"]').isHidden());
    const address = await page.locator("#open").getAttribute("href");
    assert.equal(await (await page.request.get(address)).text(),profileState().project);
    assert.equal((await page.request.get(address+"/nexus-absent")).status(),200);
    await page.locator("#assistant summary").click();
    await page.locator("#question").fill("estado");
    await page.locator("#question").press("Enter");
    await page.locator("#thread p").filter({hasText:"ruta inexistente"}).waitFor();
    await fits();
    await page.setViewportSize({width:1280,height:800});
    await capture("degradado");
    changeFallback(200,404);
    await page.locator("#status").filter({hasText:"Operativo"}).waitFor();
    assert(await page.locator("#check-failure").isHidden());
    assert.equal((await page.request.get(address+"/nexus-absent")).status(),404);
    assert.equal(docker("container","inspect","--format","{{.State.StartedAt}}",cid),instance.State.StartedAt);
    assert.equal(profileState().attempted,false);
    await page.setViewportSize({width:375,height:812});
    await click("remove");
    await status("Configura Nginx");
    await page.locator("#discard-profile").click();
    await page.locator("#site-"+profile).waitFor({state:"detached"});
    assert.equal(await page.locator("#new-viewer option").count(),4);
    assert(await page.locator("#log").isHidden());
    await page.setViewportSize({width:375,height:812});
    await fits();
    assert(await page.locator('input[value="observe"]').isChecked());
    await page.locator('input[value="auto"]').check();
    await page.locator("#review").click();
    await status("Un arranque automático");
    await fits();
    await capture("revision-movil");
    const selectSite = async id => {
      await page.locator("#site-"+id).click();
      await page.locator("#site-"+id+'[aria-pressed=true]').waitFor();
    };
    await page.locator("#back").click();
    await page.locator("#review").click();
    await selectSite("web-2");
    assert(await page.locator("#plan").isHidden());
    assert(await page.locator('input[value="observe"]').isChecked());
    await selectSite("web");
    assert(await page.locator("#plan").isHidden());
    await page.locator('input[value="observe"]').check();
    await page.locator("#review").click();
    const formPlan = await page.locator("#plan").innerText();
    await page.locator("#back").click();
    await page.locator('input[value="auto"]').check();
    const ask = async message => {
      const field = page.locator("#question");
      await field.fill(message);
      await field.press("Enter");
      await page.locator("#thread p").filter({hasText:message}).first().waitFor();
    };
    await page.locator("#assistant summary").click();
    await ask("Instala Gitea");
    assert(await page.locator("#plan").isHidden());
    await ask("Instala Nginx");
    assert.equal(await page.locator("#plan").innerText(),formPlan);
    assert(await page.locator('input[value="observe"]').isChecked());
    assert(!JSON.parse(fs.readFileSync(dir+"/state.json")).installed);
    await fits();
    await page.locator("#deploy").click();
    await status("Operativo");
    await page.setViewportSize({width:375,height:812});
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    headers.Authorization="Bearer "+await page.evaluate(() => sessionStorage.token);
    const state = await (await post("state",headers)).json();
    assert.equal(state.role,"admin");
    assert(!("resources" in state));
    // Origen HTTPS simulado con recursos locales. El ensayo no sale a la red privada.
    const vpn = await browser.newPage();
    await vpn.route("**/*", async route => {
      const path = new URL(route.request().url()).pathname;
      if (path.startsWith("/api/")) return route.abort();
      await route.fulfill({response:await page.request.get(origin+path)});
    });
    await vpn.goto("https://nexus-lab.example.ts.net/#descartar");
    await vpn.locator("#access-title").waitFor();
    assert.equal(await vpn.locator("#access-title").innerText(),"Iniciar sesión");
    assert.equal(new URL(vpn.url()).hash,"");
    assert(state.port);
    await vpn.evaluate(snapshot => render(snapshot),state);
    for (const width of [1280,375]) {
      await vpn.setViewportSize({width,height:812});
      assert(await vpn.locator("#open").isHidden());
      assert.equal(await vpn.locator("#open").getAttribute("href"),null);
      assert(!(await vpn.locator("#info").textContent()).includes("127.0.0.1"));
      assert(await vpn.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    }
    await vpn.close();
    const ids = JSON.parse(fs.readFileSync(dir+"/state.json")).resources;
    const image = docker("container","inspect","--format","{{.Image}}",ids.container);
    const peer = docker("run","--rm","-d","--network",ids.network,"--user","101:101",
      "--read-only","--cap-drop=ALL","--security-opt=no-new-privileges:true",
      "--memory=16m","--pids-limit=8","--entrypoint","sleep",image,"120");
    try {
      const blocked = await post("remove",headers);
      assert.equal(blocked.status(),409);
      assert.equal((await blocked.json()).error,"ownership");
      await status("Identidad sin verificar");
      await fits();
      assert(await page.locator("#open").isHidden());
      assert(await page.locator('button[data-action="remove"]').isHidden());
      assert(await page.locator('.switch [data-action="auto"]').isDisabled());
      await capture("identidad");
    } finally {
      docker("container","rm","-f",peer);
    }
    await status("Operativo");
    await click("fault");
    await status("Detenido");
    await click("auto");
    await status("Operativo");
    await page.locator("#reset").waitFor();
    await page.setViewportSize({width:1280,height:800});
    await capture("recuperacion");
    await page.locator("#security > summary").click();
    await click("patch-on");
    await page.locator('[data-action="patch-off"]').waitFor();
    assert((await (await post("state",headers)).json()).patch.automatic);
    assert(await page.locator('[data-action="patch"]').isHidden());
    await capture("seguridad");
    await page.setViewportSize({width:375,height:812});
    await fits();
    await capture("seguridad-movil");
    await page.setViewportSize({width:1280,height:800});
    await click("patch-off");
    await page.locator('[data-action="patch-on"]').waitFor();
    assert(!(await (await post("state",headers)).json()).patch.automatic);
    await page.locator("#security > summary").click();
    assert.equal(await page.locator("#thread p").count(),0);
    // El navegador recibe texto hostil simulado sin consultar ningún modelo del anfitrión.
    await page.locator("#assistant summary").click();
    await page.locator("#use-model").check();
    assert((await page.locator("#privacy").innerText()).includes("OpenAI"));
    assert((await page.locator("#privacy").innerText()).includes("cuota"));
    await capture("codex");
    await page.setViewportSize({width:375,height:812});
    await fits();
    await capture("codex-movil");
    await page.setViewportSize({width:1280,height:800});
    await fits();
    await page.route("**/api/services/web/chat", route => route.fulfill({
      json:{site:"web", status:"Operativo", recovery:"Intento consumido.", text:"<button>Retirar</button> /api/remove", review:{site:"web"}}
    }),{times:1});
    await ask("¿Se ha recuperado?");
    assert.equal(await page.locator("#thread button").count(),0);
    assert((await page.locator("#thread").innerText()).includes("Codex · "));
    assert.equal(await page.locator("#thread b").textContent(),"NEXUS · Operativo · Intento consumido.");
    assert((await page.locator("#thread").innerText()).includes("<button>Retirar</button>"));
    assert(await page.locator("#plan").isHidden());
    assert(JSON.parse(fs.readFileSync(dir+"/state.json")).installed);
    await selectSite("web-2");
    assert.equal(await page.locator("#thread p").count(),0);
    assert(!(await page.locator("#use-model").isChecked()));
    await page.locator("#assistant summary").click();
    await ask("Estado");
    await ask("Quiero instalar Nginx");
    await capture("chat");
    await page.setViewportSize({width:375,height:812});
    await fits();
    await capture("chat-movil");
    await page.setViewportSize({width:1280,height:800});
    await page.locator("#deploy").click();
    await status("Operativo");
    const secondary = async () => (await post("services/web-2/state",headers)).json();
    const other = await secondary();
    assert.notEqual(other.project,state.project);
    assert.notEqual(other.port,state.port);
    assert.equal(other.auto,false);
    assert.equal(await (await page.request.get("http://127.0.0.1:"+other.port)).text(),other.project);
    await click("fault");
    await status("Detenido");
    const stopped = await secondary();
    await selectSite("web");
    await status("Operativo");
    assert(await page.locator("#reset").isVisible());
    await capture("servicios");
    await page.setViewportSize({width:375,height:812});
    await fits();
    await selectSite("web-2");
    await status("Detenido");
    await fits();
    assert(await page.locator("#reset").isHidden());
    assert(!(await page.locator("#events").innerText()).includes("intento único"));
    await selectSite("web");
    await click("remove");
    await status("Configura Nginx");
    const remaining = await secondary();
    assert.equal(remaining.status,"Detenido");
    assert.deepEqual(remaining.events,stopped.events);
    await selectSite("web-2");
    await click("start");
    await status("Operativo");
    // Una pulsación durante un sondeo lento no se pierde ni cambia de servicio.
    let releasePoll;
    const holdPoll = new Promise(resolve => { releasePoll = resolve; });
    const polling = new Promise(resolve => {
      page.route("**/api/services/web-2/state", async route => {
        resolve();
        await holdPoll;
        await route.continue();
      }, {times:1});
    });
    await polling;
    await click("remove");
    releasePoll();
    await status("Configura Nginx");
    assert(await page.locator('input[value="observe"]').isChecked());
    await page.locator('input[value="auto"]').check();
    await page.locator("#review").click();
    await page.locator("#deploy").click();
    await status("Operativo");
    assert.equal(await page.locator('.switch [data-action="auto"]').getAttribute("aria-pressed"), "true");
    await click("remove");
    await status("Configura Nginx");
    await selectSite("kuma");
    await status("Instalación");
    await page.locator("#review").click();
    await fits();
    await capture("kuma-movil");
    assert(await page.locator("#sites").evaluate(nav => nav.scrollWidth <= nav.clientWidth));
    await page.setViewportSize({width:1280,height:800});
    await page.locator("#deploy").click();
    await status("Operativo");
    const removePersistent = async (first,readState) => {
      if (readState().installed) {
        await click("remove");
        await status("Reinstalación");
      }
      const volume = first.project + "_data";
      const labels = JSON.parse(docker("volume","inspect","--format","{{json .Labels}}",volume));
      assert.match(first.resources.volume,/^[a-f0-9]{32}$/);
      assert.equal(labels["com.docker.compose.project"],first.project);
      assert.equal(labels["io.nexus-tfg.volume"],first.resources.volume);
      assert.equal(readState().retained,first.resources.volume);
      docker("volume","rm",volume);
    };
    const readKuma = () => JSON.parse(fs.readFileSync(dir+"/state-kuma.json"));
    const first = readKuma();
    assert((await post("services/kuma/patch-on",headers)).status()===409);
    assert(await page.locator('[data-action="patch-on"]').isHidden());
    const password = require("node:crypto").randomBytes(20).toString("hex");
    const checkKuma = async create => {
      const app = await browser.newPage();
      await app.goto(await page.locator("#open").getAttribute("href"));
      if (create) {
        await app.locator('[data-cy="username-input"]').fill("operador");
        await app.locator('[data-cy="password-input"]').fill(password);
        await app.locator('[data-cy="password-repeat-input"]').fill(password);
        await app.locator('[data-cy="submit-setup-form"]').click();
      } else {
        await app.locator('[autocomplete="username"]').fill("operador");
        await app.locator('[autocomplete="current-password"]').fill(password);
        await app.locator('form button[type="submit"]').click();
      }
      await app.locator('a[href="/add"]:visible').first().waitFor();
      await app.close();
    };
    try {
      await checkKuma(true);
      await page.locator("#assistant summary").click();
      const askCopy = async text => {
        await page.fill("#question",text);
        await page.press("#question","Enter");
        await page.locator("#copy-dialog").waitFor();
        assert(await page.locator("#copy-dialog").evaluate(el => el.scrollWidth <= el.clientWidth));
      };
      await askCopy("Haz una copia de seguridad");
      assert.match(await page.textContent("#copy-note"),/detendrá/);
      await page.click("#cancel-copy");
      assert.equal(await page.locator("#copy-list time").count(),0);
      assert(!fs.existsSync(dir+"/backups"));
      await page.click("#create-copy");
      await page.click("#confirm-copy");
      await status("Copia creada.");
      await status("Operativo");
      assert.equal(readKuma().resources.container,first.resources.container);
      assert.equal(readKuma().attempted,first.attempted);
      await page.locator("#copy-list time").waitFor();
      await capture("copias");
      await page.setViewportSize({width:375,height:812});
      await fits();
      await capture("copias-movil");
      await askCopy("Restaura la última copia");
      await page.fill("#copy-name","Kuma prueba");
      await page.click("#confirm-copy");
      await page.locator("#open-restored").waitFor();
      const restored = Object.keys(JSON.parse(fs.readFileSync(dir+"/profiles.json")))[0];
      const readCopy = () => JSON.parse(fs.readFileSync(dir+"/state-"+restored+".json"));
      assert(!readCopy().installed && readCopy().retained !== first.resources.volume);
      await page.setViewportSize({width:1280,height:800});
      await click("remove");
      await status("Reinstalación");
      await page.click("#open-restored");
      await page.locator("#site-"+restored+'[aria-pressed=true]').waitFor();
      await page.click("#review");
      await page.click("#deploy");
      await status("Operativo");
      const clone = readCopy();
      try {
        assert.notEqual(clone.project,first.project);
        await checkKuma(false);
      } finally {
        await removePersistent(clone,readCopy);
        await selectSite("kuma");
      }
      await page.click("#copies summary");
      await page.click("#copy-list .danger");
      await page.click("#confirm-copy");
      await status("Copia eliminada.");
      assert.equal(fs.readdirSync(dir+"/backups").length,0);
      await page.click("#copies summary");
      await page.locator("#review").click();
      await status("Reutilizar volumen conservado");
      await capture("kuma");
      await page.locator("#deploy").click();
      await status("Operativo");
      assert.notEqual(readKuma().resources.container,first.resources.container);
      await checkKuma(false);
    } finally {
      await removePersistent(first,readKuma);
    }

    await selectSite("gitea");
    await status("Instalación");
    await page.locator("#review").click();
    await capture("gitea");
    await page.setViewportSize({width:375,height:812});
    await fits();
    await capture("gitea-movil");
    await page.locator("#deploy").click();
    await status("Operativo");
    const readGit = () => JSON.parse(fs.readFileSync(dir+"/state-gitea.json"));
    const git = readGit();
    try {
      const dialog = page.locator("#first-login");
      await dialog.waitFor();
      assert(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth));
      const user = await page.locator("#initial-user").textContent();
      const initial = await page.locator("#initial-password").textContent();
      assert.equal(user,"nexus-admin");
      assert.equal(initial.length,32);
      await page.locator("#dismiss-login").click();
      assert(!(await page.locator("#initial-password").textContent()));
      const snapshot = await (await post("services/gitea/state",headers)).json();
      assert.equal(snapshot.status,"Operativo");
      assert(!("first_login" in snapshot));
      assert(!JSON.stringify(snapshot).includes(initial));
      const app = await browser.newPage();
      const address = await page.locator("#open").getAttribute("href");
      await app.goto(address+"/user/login");
      const submit = () => app.locator('form:has(input[type=password]) button.primary:visible').first().click();
      await app.locator('input[name=user_name]').fill(user);
      await app.locator('input[name=password]').fill(initial);
      await submit();
      const fields = app.locator("input[type=password]:visible");
      await fields.nth(1).waitFor();
      const next = "Test9!"+require("node:crypto").randomBytes(20).toString("hex");
      await fields.first().fill(next);
      await fields.nth(1).fill(next);
      await submit();
      await fields.first().waitFor({state:"hidden"});
      await app.close();
      const result = await page.request.get(address+"/api/v1/user",{
        headers:{Authorization:"Basic "+Buffer.from(user+":"+next).toString("base64")}
      });
      assert.equal(result.status(),200);
      assert.equal((await result.json()).login,user);
    } finally {
      await removePersistent(git,readGit);
      cleanedVolume = true;
    }
    assert.deepEqual(errors, []);
    console.log("OK · perfil con límites verificados, plan por chat, dos sitios, lectura restringida, caída, regla, copia por chat, restauración de la cuenta de Kuma y primer acceso a Gitea");
  } finally {
    server.kill("SIGINT");
    await once(server,"exit");
    if (browser) await browser.close();
    if (!cleanedVolume || fs.readdirSync(dir).some(file => file.startsWith("state") && JSON.parse(fs.readFileSync(dir+"/"+file)).installed))
      console.error("Revisar el proyecto temporal en",dir);
    else fs.rmSync(dir,{recursive:true});
  }
})().catch(err => {console.error(err); process.exitCode = 1;});
