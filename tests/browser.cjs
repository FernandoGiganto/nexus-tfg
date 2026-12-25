const {chromium} = require("playwright-core");
const {spawn} = require("node:child_process");
const {once} = require("node:events");
const fs = require("node:fs");
const assert = require("node:assert/strict");

(async () => {
  const dir = fs.mkdtempSync("/tmp/nexus-lab-");
  const server = spawn("./install.sh", [], {
    env: {...process.env, NEXUS_STATE: dir, NEXUS_PORT: "18787"}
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
    assert.equal((await post("session", {...headers, Origin:"https://example.org"})).status(), 403);
    await page.goto(url);
    const click = action => page.locator('[data-action="'+action+'"]:visible').first().click();
    const status = label => page.getByText(label, {exact:true}).first().waitFor();
    await status("Configura Nginx");
    assert.equal((await post("session",headers)).status(),401);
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
    await capture("asistente");
    await page.setViewportSize({width:375,height:812});
    await fits();
    assert(await page.locator('input[value="observe"]').isChecked());
    await page.locator('input[value="auto"]').check();
    await page.locator("#review").click();
    await status("Un arranque automático");
    await fits();
    await capture("revision-movil");
    await page.locator("#back").click();
    await page.locator('input[value="observe"]').check();
    await page.locator("#review").click();
    await page.locator("#deploy").click();
    await status("Operativo");
    await page.setViewportSize({width:375,height:812});
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await click("fault");
    await status("Detenido");
    await click("auto");
    await status("Operativo");
    await page.locator("#reset").waitFor();
    await page.setViewportSize({width:1280,height:800});
    await capture("recuperacion");
    await click("remove");
    await status("Configura Nginx");
    assert(await page.locator('input[value="observe"]').isChecked());
    await page.locator('input[value="auto"]').check();
    await page.locator("#review").click();
    await page.locator("#deploy").click();
    await status("Operativo");
    assert.equal(await page.locator('.switch [data-action="auto"]').getAttribute("aria-pressed"), "true");
    await click("remove");
    await status("Configura Nginx");
    assert.deepEqual(errors, []);
    console.log("OK · instalación, caída, regla, verificación y retirada");
  } finally {
    server.kill("SIGINT");
    await once(server,"exit");
    if (browser) await browser.close();
    if (JSON.parse(fs.readFileSync(dir+"/state.json")).installed)
      console.error("Revisar el proyecto temporal en",dir);
    else fs.rmSync(dir,{recursive:true});
  }
})().catch(err => {console.error(err); process.exitCode = 1;});
