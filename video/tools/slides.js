// スライドの HTML を PNG（1920×1080）に書き出す
// 使い方: node slides.js <build_dir>   （build_dir/slides/*.html → *.png）
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

(async () => {
  const dir = path.resolve(process.argv[2], 'slides');
  const files = fs.readdirSync(dir).filter(f => f.endsWith('.html')).sort();
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
  for (const f of files) {
    await page.goto('file://' + path.join(dir, f));
    await page.evaluate(() => document.fonts.ready);
    await page.screenshot({ path: path.join(dir, f.replace('.html', '.png')) });
  }
  await browser.close();
  console.log(`slides: ${files.length}`);
})();
