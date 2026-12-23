import { chromium } from "playwright-core";
import assert from "node:assert/strict";
const browser = await chromium.launch({
  executablePath:
    process.env.BROWSER_PATH ||
    "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
});
try {
  const page = await browser.newPage();
  page.setDefaultTimeout(5000);
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("http://127.0.0.1:5173/");
  await page.waitForSelector("header .primary");
  if (await page.locator(".local-label").count()) {
    assert.equal(await page.locator(".login").count(), 0);
    const keys = [];
    await page.route("**/api/v1/documents", async (route) => {
      keys.push(route.request().headers()["idempotency-key"]);
      await route.fulfill(
        keys.length === 1
          ? { status: 503, json: { code: "storage_unavailable" } }
          : { status: 202, json: { state: "pending" } },
      );
    });
    await page.click("header .primary");
    await page.setInputFiles(
      "input[type=file]",
      ["a.pdf", "b.pdf"].map((name) => ({
        name,
        mimeType: "application/pdf",
        buffer: Buffer.from("test"),
      })),
    );
    await page.locator(".drop").evaluate((node) => {
      const transfer = new DataTransfer();
      transfer.items.add(new File(["text"], "not-pdf.txt"));
      transfer.items.add(new File(["pdf"], "c.pdf"));
      node.dispatchEvent(
        new DragEvent("drop", {
          bubbles: true,
          cancelable: true,
          dataTransfer: transfer,
        }),
      );
    });
    assert.equal(await page.locator(".files>div").count(), 4);
    await page.click("dialog .primary");
    await page.waitForSelector(".files .error");
    await page.getByText("重试未完成项").click();
    await page.getByText("已接收 3 篇").waitFor();
    assert.equal(keys.length, 4);
    assert.equal(keys[0], keys[3]);
    assert.equal(new Set(keys).size, 3);
    await page.setViewportSize({ width: 375, height: 800 });
    assert.ok(
      await page
        .locator("dialog")
        .evaluate((el) => el.scrollWidth === el.clientWidth),
    );
    await page.keyboard.press("Escape");
    await page.click("header .primary");
    assert.equal(await page.locator(".files>div").count(), 0);
    assert.deepEqual(errors, []);
    console.log("Desktop upload smoke passed");
  } else {
    await page.click(".hero");
    await page.click("dialog .solid");
    assert.match(await page.locator(".hero").innerText(), /重温已读/);
    await page.locator(".insight").first().click();
    await page.click(".studio .solid");
    assert.match(
      await page.locator(".studio").innerText(),
      /自注意力建模序列中/,
    );
    await page.keyboard.press("Escape");
    await page.fill(".search input", "BERT");
    assert.equal(await page.locator("article").count(), 1);
    await page.click('[title="取消星标"]');
    await page.click('[title="文献详情"]');
    await page.click(".choice");
    await page.click("dialog .solid");
    assert.match(await page.locator("dialog").innerText(), /示例阅读/);
    await page.keyboard.press("Escape");
    await page.click(".switch button:last-child");
    await page.reload();
    await page.waitForSelector("article");
    assert.equal(await page.locator(".gold").count(), 1);
    await page.setViewportSize({ width: 390, height: 844 });
    assert.equal(await page.evaluate(() => document.body.scrollWidth), 390);
    await page.click(".mobile");
    await page.click(".cap button");
    await page.fill("dialog input", "本地测试");
    await page.click("form button");
    await page.click(".mobile");
    await page.getByText("本地测试", { exact: true }).click();
    await page.waitForSelector(".empty");
    await page.click("header .primary");
    assert.equal(await page.locator("dialog .heading").innerText(), "登录");
    await page.getByText("没有账号？立即注册").click();
    assert.equal(await page.locator("dialog .heading").innerText(), "注册");
    assert.equal(await page.locator("dialog input[type=password]").count(), 2);
    assert.deepEqual(errors, []);
    console.log("Library smoke passed");
  }
} finally {
  await browser.close();
}
