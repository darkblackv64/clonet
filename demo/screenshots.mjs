// Takes the README screenshots from the running local demo (demo/run_demo.sh start).
// Uses your installed Chrome/Chromium; set CHROME_PATH if it is not at a common location.
// Output: docs/screenshots/*.png.  Talks only to localhost.
import puppeteer from "puppeteer-core";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const OUT = process.env.OUT_DIR || path.join(here, "..", "docs", "screenshots");
const UI = `http://localhost:${process.env.UI_PORT || 3100}`;
const LANDING = process.env.LANDING_URL; // optional: a running clonet-landing (npm run dev)
const chrome = process.env.CHROME_PATH ||
  ["/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser",
   "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"].find((p) => fs.existsSync(p));
if (!chrome) throw new Error("Chrome not found; set CHROME_PATH");

fs.mkdirSync(OUT, { recursive: true });
const browser = await puppeteer.launch({ executablePath: chrome, headless: true, args: ["--no-sandbox"] });
const page = await browser.newPage();
await page.setViewport({ width: 1440, height: 900, deviceScaleFactor: 1 });

const shot = async (name, { full = false } = {}) => {
  await new Promise((r) => setTimeout(r, 1200)); // let data and animations settle
  // Hide Next.js's dev-mode badge so it does not appear in the screenshots.
  await page.addStyleTag({ content: "nextjs-portal{display:none !important}" });
  await page.screenshot({ path: path.join(OUT, `${name}.png`), fullPage: full });
  console.log("saved", name);
};
const go = (p) => page.goto(`${UI}${p}`, { waitUntil: "networkidle2", timeout: 60000 });

await go("/login");
await shot("01-login");
await page.type('input[type="email"]', "demo@example.com");
await page.type('input[type="password"]', "demo-password");
await Promise.all([page.waitForNavigation({ waitUntil: "networkidle2", timeout: 60000 }), page.keyboard.press("Enter")]);

const pages = JSON.parse(process.env.PAGES || "null") || [
  ["02-chat", "/chat/c0000000-0000-4000-8000-000000000001"],
  ["03-backlog", "/backlog"],
  ["04-lead-draft-approval", "/backlog/e0000000-0000-4000-8000-000000000003"],
  ["05-inbox", "/inbox"],
  ["06-projects", "/projects"],
  ["06b-project-detail", "/projects/d0000000-0000-4000-8000-000000000001"],
  ["07-connections", "/settings/account/connections"],
  ["08-team", "/settings/account/team"],
];
for (const [name, p] of pages) { await go(p); await shot(name); }

if (LANDING) {
  await page.goto(LANDING, { waitUntil: "networkidle2", timeout: 60000 });
  await shot("09-landing");
}
await browser.close();
