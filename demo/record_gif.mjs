// Records the README walkthrough frames from the running demo
// (`docker compose up` or demo/run_demo.sh start). Talks only to localhost.
//
//   cd demo && npm install && node record_gif.mjs      # frames -> demo/.gif-frames/
//   uv run --no-project --with pillow python make_gif.py   # -> docs/screenshots/walkthrough.gif
//
// Every name and address on screen is invented seed data.
import puppeteer from "puppeteer-core";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const OUT = path.join(here, ".gif-frames");
const UI = `http://localhost:${process.env.UI_PORT || 3100}`;
const CSV = path.join(here, "..", "docs", "sample-backlog.csv");
const chrome = process.env.CHROME_PATH ||
  ["/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser",
   "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"].find((p) => fs.existsSync(p));
if (!chrome) throw new Error("Chrome not found; set CHROME_PATH");

fs.rmSync(OUT, { recursive: true, force: true });
fs.mkdirSync(OUT, { recursive: true });
const browser = await puppeteer.launch({ executablePath: chrome, headless: true, args: ["--no-sandbox"] });
const page = await browser.newPage();
await page.setViewport({ width: 1280, height: 800, deviceScaleFactor: 1 });
const pause = (ms) => new Promise((r) => setTimeout(r, ms));
const go = (p) => page.goto(`${UI}${p}`, { waitUntil: "networkidle2", timeout: 60000 });

// A caption bar on top of the real page, so each frame says what is happening.
const caption = (text) => page.evaluate((t) => {
  document.getElementById("gif-caption")?.remove();
  const el = document.createElement("div");
  el.id = "gif-caption";
  el.textContent = t;
  Object.assign(el.style, {
    position: "fixed", left: "50%", bottom: "28px", transform: "translateX(-50%)", zIndex: 99999,
    background: "rgba(17,17,17,.92)", color: "#fff", font: "600 20px system-ui, sans-serif",
    padding: "12px 22px", borderRadius: "12px", boxShadow: "0 8px 30px rgba(0,0,0,.25)",
  });
  document.body.appendChild(el);
}, text);

let n = 0;
const frame = async (name, ms) => {
  await page.addStyleTag({ content: "nextjs-portal{display:none !important}" });
  await pause(400);
  const file = path.join(OUT, `${String(n++).padStart(2, "0")}-${name}.png`);
  await page.screenshot({ path: file });
  fs.writeFileSync(`${file}.ms`, String(ms)); // how long make_gif.py holds this frame
  console.log("frame", path.basename(file));
};

await go("/login");
await page.type('input[type="email"]', "demo@example.com");
await page.type('input[type="password"]', "demo-password");
await Promise.all([page.waitForNavigation({ waitUntil: "networkidle2", timeout: 60000 }), page.keyboard.press("Enter")]);

// 1. Import the backlog.
await go("/backlog");
await caption("1 · Import your backlog: a CSV export from any CRM");
await frame("backlog", 2200);
const input = await page.$('input[type="file"]');
await input.uploadFile(CSV);
await pause(2500);
await caption("Duplicates, bad formats and missing emails are skipped and explained");
await frame("imported", 3000);

// 2. Review the drafted email. Click through like a person (no reloads):
// the backlog opens the lead in its side drawer.
const [row] = await page.$$("xpath/.//*[contains(text(), 'Priya Nair')]");
await row.click();
await page.waitForFunction(() => document.body.innerText.includes("Second warehouse"), { timeout: 30000 });
await pause(800);
await caption("2 · Clonet researches the lead and drafts the email");
await frame("lead", 3200);

// 3. Approve, from the Inbox in the sidebar.
await page.keyboard.press("Escape");
await pause(400);
const [inbox] = await page.$$("xpath/.//a[.//*[text()='Inbox'] or text()='Inbox']");
await inbox.click();
await page.waitForFunction(() => location.pathname === "/inbox" && document.body.innerText.includes("Confirm"), { timeout: 30000 });
await pause(800);
await caption("3 · Edit, approve or cancel. Nothing is sent until you confirm");
await frame("inbox", 3800);

await browser.close();
console.log(`frames in ${OUT}`);
