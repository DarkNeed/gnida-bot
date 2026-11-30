const assert = require('node:assert/strict');
const fs = require('node:fs');
const { chromium } = require(process.env.PHARMACY_PLAYWRIGHT_MODULE || 'playwright');

const origin = process.env.PHARMACY_REVIEW_URL || 'http://127.0.0.1:8166';
const path = 'output/pharmacy-design-review';

(async () => {
  const browser = await chromium.launch({headless: true, channel: 'msedge'});
  fs.mkdirSync(path, {recursive: true});
  try {
    for (const width of [390, 1200]) {
      const mobile = width === 390;
      const page = await browser.newPage({viewport: {width, height: 970}, isMobile: mobile, hasTouch: mobile});
      const errors = [];
      page.on('pageerror', error => errors.push(error.message));
      await page.goto(origin + '/pharmacy-review');
      const view = page.frameLocator('iframe');
      const cards = view.locator('.product-card');
      await cards.last().waitFor();
      assert.equal(await cards.count(), 7);
      assert.equal(await view.locator('.dose-lot').count(), 0);
      assert.ok(await view.locator('.product-card img').evaluateAll(async imgs => {
        await Promise.all(imgs.map(img => img.decode()));
        return imgs.every(img => img.naturalWidth > 0);
      }));
      assert.ok(await view.locator('html').evaluate(e => e.scrollWidth <= e.clientWidth));
      assert.match(await view.locator('[data-op=product][data-key=cocaine]').innerText(), /Магическая атака \+8–13%/);
      const atmosphere = view.locator('.pharm-atmosphere');
      assert.equal(await atmosphere.evaluate(e => getComputedStyle(e, '::before').animationName), 'pharm-drift');
      await page.screenshot({path: path + '/stock-' + width + '.png'});
      await view.locator('[data-op=product][data-key=mephedrone]').click();
      const doses = view.locator('.dose-lot');
      assert.equal(await doses.count(), 2);
      assert.match(await doses.first().innerText(), /45%.*Скорость \+6%/s);
      assert.match(await doses.last().innerText(), /90%.*Скорость \+9%/s);
      assert.match(await doses.first().locator('[data-op=sell-batch]').innerText(), /Продать всю партию · 100 ₣/);
      assert.match(await doses.first().locator('[data-op=sell]').innerText(), /Продать 1 шт\. · 50 ₣/);
      await page.screenshot({path: path + '/details-' + width + '.png'});
      await view.getByRole('button', {name: '← К препаратам'}).click();
      await cards.first().waitFor();
      if (mobile) {
        await page.emulateMedia({reducedMotion: 'reduce'});
        assert.equal(await atmosphere.evaluate(e => getComputedStyle(e, '::before').animationName), 'none');
      }
      assert.deepEqual(errors, []);
      await page.close();
    }

    const page = await browser.newPage({viewport: {width: 1200, height: 960}});
    const dialogs = [];
    page.on('dialog', async d => { dialogs.push(d.message()); await d.accept(); });
    await page.goto(origin + '/pharmacy-review');
    const view = page.frameLocator('iframe');
    const quick = view.locator('[data-op=sell-low][data-key=mephedrone]');
    await page.locator('#dose').selectOption({label: 'Мефедрон'});
    await page.locator('#grade').selectOption('45%');
    const refreshed = page.waitForResponse(r => r.url().endsWith('/api/pharmacy/-100') && r.request().method() === 'GET');
    await page.locator('#offer').click();
    await refreshed;
    await page.locator('#terms').waitFor();
    await quick.click();
    await view.getByText(/Доза продана аптеке/).waitFor();
    assert.match(dialogs.at(-1), /45%/);
    await quick.click();
    await view.locator('.product-card').filter({has: view.locator('[data-key=mephedrone]')}).getByText('Нет свободных доз').waitFor();
    assert.match(dialogs.at(-1), /90%/);
    await page.locator('#cancel').click();
    await view.locator('[data-op=sell-low][data-key=mephedrone]:enabled').waitFor();

    await view.locator('[data-op=product][data-key=necroglycine]').click();
    const beforeBatch = dialogs.length;
    await view.getByRole('button', {name:'Продать всю партию · 100 ₣'}).click();
    await view.getByText(/Продано аптеке: 2 шт\. · \+100 ₣/).waitFor();
    assert.equal(dialogs.length, beforeBatch+1);
    assert.match(dialogs.at(-1), /2 шт\. за 100 ₣/);
    assert.equal(await view.locator('.dose-lot').count(), 1);

    await view.locator('[data-op=tab][data-key=shop]').click();
    await view.locator('[data-op=buy][data-key=press]').click();
    await view.getByText('Уже на столе', {exact: true}).waitFor();
    await view.locator('[data-op=tab][data-key=table]').click();
    for (const id of ['paste', 'label']) {
      await view.locator('[data-op=pick][data-key='+id+']').click();
      await view.locator('[data-op=feed]').click();
    }
    await view.locator('[data-op=start]').click();
    const stamp = view.locator('.batch-reveal--new .batch-stamp');
    await stamp.waitFor({timeout: 18_000});
    assert.match(await stamp.innerText(), /ПАРТИЯ ГОТОВА.*Депрессанты.*в запасы/s);
    assert.match(await view.locator('.batch-economics').innerText(), /Точность 0%.*выкуп за 1 шт\.: 54 ₣.*−66 ₣/s);
    assert.equal(await stamp.evaluate(e => getComputedStyle(e).animationName), 'batch-mark-in');
    await page.waitForTimeout(650);
    await page.screenshot({path: path + '/batch.png'});
    await view.getByRole('heading', {name:'Без алиби'}).click();
    assert.equal(await view.locator('.batch-reveal').count(), 0);
    await view.getByRole('button', {name: 'Запасы', exact: true}).click();
    await view.locator('[data-op=tab][data-key=table]').click();
    assert.equal(await view.locator('.batch-reveal').count(), 0);
    for (const id of ['paste', 'label']) {
      await view.locator('[data-op=pick][data-key='+id+']').click();
      await view.locator('[data-op=feed]').click();
    }
    await view.locator('[data-op=start]').click();
    await stamp.waitFor({timeout: 18_000});
    await view.getByRole('button', {name: 'Запасы', exact: true}).click();
    await view.getByRole('heading', {name: 'Готовые препараты'}).waitFor();
    await view.locator('[data-op=tab][data-key=table]').click();
    assert.equal(await view.locator('.batch-reveal').count(), 0);
    for (const id of ['ampoule', 'label']) {
      await view.locator('[data-op=pick][data-key='+id+']').click();
      await view.locator('[data-op=feed]').click();
    }
    const quote=await view.locator('.workshop-quote').innerText();
    assert.match(quote, /15\s030 ₣.*максимальная.*70%/s);
    await view.locator('[data-op=start]').click();
    await view.getByText('Сложность максимальная · дорогая партия', {exact:true}).waitFor();
    await view.locator('[data-op=cancel]').click();
    console.log('Stock, detail, lowest unreserved lot, reveal and click-to-dismiss OK');
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
