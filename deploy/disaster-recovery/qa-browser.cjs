const { chromium } = require('playwright');
const fs = require('fs');
(async () => {
  const user = JSON.parse(fs.readFileSync(0, 'utf8'));
  const browser = await chromium.launch({executablePath:process.env.DR_CHROMIUM || undefined,
    args:['--disable-background-networking','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1']});
  try {
    const page = await browser.newPage({serviceWorkers:'block',viewport:{width:390,height:844}});
    await page.route('**/*', route => {
      const allowed = ['http://127.0.0.1:18080','http://127.0.0.1:15100'];
      return allowed.includes(new URL(route.request().url()).origin) ? route.continue() : route.abort();
    });
    await page.goto('http://127.0.0.1:18080/login');
    await page.locator('#email').fill(user.email);
    await page.locator('#password').fill(user.password);
    await page.locator('button[type=submit]').click();
    const item = page.locator('article.collection-card').filter({hasText:user.title});
    await item.waitFor();
    await item.locator('a[href^="/collections/"]').click();
    await page.getByText('forest',{exact:false}).first().waitFor();
    console.log('Chromium mobile login, collection list and word rendering OK');
  } finally { await browser.close(); }
})().catch(e => { console.error('Browser check failed', e.name, e.stack.split('\n').filter(l => l.includes('qa-browser.cjs')).pop());process.exitCode=1; });
