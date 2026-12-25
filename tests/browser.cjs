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
    assert.equal((await page.request.post(url.split("#")[0]+"api/install")).status(), 401);
    const endpoint = url.split("#")[0]+"api/monitor";
    assert.equal((await page.request.post(endpoint, {headers: {Authorization:"Bearer "+url.split("#")[1]}})).status(), 404);
    await page.goto(url);
    const click = action => page.locator('[data-action="'+action+'"]:visible').first().click();
    const status = label => page.getByText(label, {exact:true}).first().waitFor();
    await status("Sin instalar");
    await page.evaluate(() => document.fonts.ready);
    assert(await page.evaluate(() => document.fonts.check("14px OpenMono")));
    await click("install");
    await status("Operativo");
    await page.setViewportSize({width:375,height:812});
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await click("fault");
    await status("Detenido");
    await click("auto");
    await status("Operativo");
    await page.locator("#reset").waitFor();
    await click("remove");
    await status("Sin instalar");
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
