// Render an HTML report to an A4 PDF with the pre-installed Chromium.
//   node research_loop/render_pdf.js <in.html> <out.pdf> [--footer] [--title "footer text"]
const { chromium } = require('playwright');
const path = require('path');

(async () => {
  const [input, output] = process.argv.slice(2);
  const footer = process.argv.includes('--footer');
  const ti = process.argv.indexOf('--title');
  const esc = (t) => t.replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
  const title = ti > 0 ? esc(process.argv[ti + 1]) : 'Shubh Labh (E3): backtest on NSE 1-minute data, 2022–2026';
  const browser = await chromium.launch();
  const page = await browser.newPage();
  await page.goto('file://' + path.resolve(input), { waitUntil: 'networkidle' });
  await page.pdf({
    path: output, format: 'A4', printBackground: true, preferCSSPageSize: true,
    displayHeaderFooter: footer,
    headerTemplate: '<div></div>',
    footerTemplate: '<div style="font-family:Inter,sans-serif;font-size:7px;color:#888;width:100%;padding:0 15mm;display:flex;justify-content:space-between">' +
      '<span>' + title + '</span><span><span class="pageNumber"></span> / <span class="totalPages"></span></span></div>',
  });
  await browser.close();
})();
