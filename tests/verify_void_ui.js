// Needs playwright-core: `npm i -D playwright-core`, or set PLAYWRIGHT_CORE to the path of a global install.
const { chromium } = require(process.env.PLAYWRIGHT_CORE || "playwright-core");
const fs = require("fs");
const path = require("path");

async function run() {
  console.log("========================================================");
  console.log("🌌 PYTODO CLI 'FLOATING IN THE VOID' & BOOTLOADER TEST");
  console.log("========================================================");

  const browser = await chromium.launch({ headless: true });
  const outDir = path.resolve(__dirname, "../docs/conclusions");
  if (!fs.existsSync(outDir)) {
    fs.mkdirSync(outDir, { recursive: true });
  }

  // 1. Desktop Test (1280x800)
  console.log("\n[*] 1. Testing Desktop Centering & Void Layout (1280x800)...");
  const desktopCtx = await browser.newContext({
    viewport: { width: 1280, height: 800 },
    hasTouch: false
  });
  const page = await desktopCtx.newPage();

  const bootStartTime = Date.now();
  await page.goto("http://localhost:8000/github-upload/", { waitUntil: "domcontentloaded" });

  // Verify initial bootloader presence
  const isBootVisible = await page.evaluate(() => {
    const el = document.getElementById("boot-loader");
    return el && window.getComputedStyle(el).display !== "none" && !el.classList.contains("fade-out");
  });
  console.log("  [+] Initial bootloader overlay visible in void:", isBootVisible);

  // Take early bootloader screenshot
  await page.waitForTimeout(1200);
  const bootScreenshot = path.join(outDir, "test-void-bootloader.png");
  await page.screenshot({ path: bootScreenshot });
  console.log(`  [✔] Bootloader screenshot captured: ${bootScreenshot}`);

  // Wait for prompt to unlock (after mandatory 3.5s minimum)
  await page.waitForFunction(() => {
    return document.querySelector(".xterm-rows") && document.body.innerText.includes("todo>");
  }, { timeout: 35000 });

  const bootEndTime = Date.now();
  const totalBootDuration = bootEndTime - bootStartTime;
  console.log(`  [+] Total Boot Duration: ${totalBootDuration}ms`);
  if (totalBootDuration < 3500) {
    throw new Error(`FAIL: Bootloader unlocked prematurely in ${totalBootDuration}ms (< 3500ms requirement)`);
  }
  console.log("  [✔] 3.5s mandatory bootloader barrier verified!");

  // Verify Void Geometry & Centering
  const geom = await page.evaluate(() => {
    const container = document.getElementById("terminal-container");
    const rect = container.getBoundingClientRect();
    const style = window.getComputedStyle(container);
    return {
      width: rect.width,
      height: rect.height,
      top: rect.top,
      left: rect.left,
      winWidth: window.innerWidth,
      winHeight: window.innerHeight,
      borderTopWidth: style.borderTopWidth,
      boxShadow: style.boxShadow
    };
  });

  console.log("  [+] Container Dimensions:", geom);
  const expectedLeftMargin = (geom.winWidth - geom.width) / 2;
  const expectedTopMargin = (geom.winHeight - geom.height) / 2;
  const leftDiff = Math.abs(geom.left - expectedLeftMargin);
  const topDiff = Math.abs(geom.top - expectedTopMargin);

  console.log(`  [+] Horizontal centering delta: ${leftDiff.toFixed(2)}px (Margin: ${geom.left.toFixed(1)}px / ${(geom.left / geom.winWidth * 100).toFixed(1)}%)`);
  console.log(`  [+] Vertical centering delta: ${topDiff.toFixed(2)}px (Margin: ${geom.top.toFixed(1)}px / ${(geom.top / geom.winHeight * 100).toFixed(1)}%)`);
  
  if (leftDiff > 2 || topDiff > 2) {
    throw new Error(`FAIL: Terminal is not centered within 2px tolerance`);
  }
  console.log("  [✔] Perfectly centered in the void!");

  // Verify borderless invariant
  if (geom.borderTopWidth !== "0px") {
    throw new Error(`FAIL: Found border ${geom.borderTopWidth}, expected borderless!`);
  }
  console.log("  [✔] Borderless invariant verified: No artificial frames or boxes.");

  // Test interactive command
  console.log("\n[*] 2. Testing interactive shell commands...");
  await page.keyboard.type("h");
  await page.keyboard.press("Enter");
  await page.waitForTimeout(600);

  const desktopScreenshot = path.join(outDir, "test-void-desktop.png");
  await page.screenshot({ path: desktopScreenshot });
  console.log(`  [✔] Desktop void screenshot captured: ${desktopScreenshot}`);

  // 2. Mobile Responsive Test (390x844)
  console.log("\n[*] 3. Testing Mobile Responsive Viewport (390x844)...");
  const mobileCtx = await browser.newContext({
    viewport: { width: 390, height: 844 },
    deviceScaleFactor: 3,
    isMobile: true,
    hasTouch: true
  });
  const mobilePage = await mobileCtx.newPage();
  await mobilePage.goto("http://localhost:8000/github-upload/", { waitUntil: "domcontentloaded" });

  await mobilePage.waitForFunction(() => {
    return document.querySelector(".xterm-rows") && document.body.innerText.includes("todo>");
  }, { timeout: 35000 });

  const mobileGeom = await mobilePage.evaluate(() => {
    const container = document.getElementById("terminal-container");
    const bar = document.getElementById("mobile-bar");
    const rect = container.getBoundingClientRect();
    return {
      width: rect.width,
      height: rect.height,
      winWidth: window.innerWidth,
      winHeight: window.innerHeight,
      barDisplay: window.getComputedStyle(bar).display
    };
  });

  console.log("  [+] Mobile Dimensions:", mobileGeom);
  if (Math.abs(mobileGeom.width - mobileGeom.winWidth) > 1) {
    throw new Error(`FAIL: Mobile container width (${mobileGeom.width}px) did not expand to 100% viewport (${mobileGeom.winWidth}px)`);
  }
  console.log("  [✔] Mobile container expanded 100% edge-to-edge seamlessly!");
  if (mobileGeom.barDisplay !== "flex") {
    throw new Error(`FAIL: Mobile accessory bar expected flex, got ${mobileGeom.barDisplay}`);
  }
  console.log("  [✔] Mobile accessory bar visible on touch device.");

  const mobileScreenshot = path.join(outDir, "test-void-mobile.png");
  await mobilePage.screenshot({ path: mobileScreenshot });
  console.log(`  [✔] Mobile screenshot captured: ${mobileScreenshot}`);

  await browser.close();
  console.log("\n========================================================");
  console.log("🎉 ALL TESTS PASSED SUCCESSFULLY!");
  console.log("========================================================");
}

run().catch((err) => {
  console.error("Test failed with error:", err);
  process.exit(1);
});
