// The picture of the 3-D view on WebGPU in a headless Chrome. A screenshot of the page (Playwright
// `page.screenshot`, CDP `Page.captureScreenshot` with `fromSurface` true or false) shows no
// pixel of a WebGPU canvas there, and `drawImage` of the canvas into a 2D canvas gives
// transparent pixels: Chrome with the GPU flags of measure_viewer.mjs (NVIDIA, 2026-12-05). The
// canvas holds the frame: `toDataURL` of the canvas gives the last frame, the same picture as
// WebGL2. On WebGL2 a screenshot shows the view (`toDataURL` there is empty after the frame).
// Records: ~/claude-scratch/2026-12-05/stage5-webgpu/notes.md.

/** The PNG of the last frame of the 3-D view (`canvas.view`), read in the page with
 *  `toDataURL`: device pixels, no card over it. WebGPU only: on WebGL2 use a screenshot. */
export async function viewPng(page) {
  const url = await page.evaluate(() => {
    if (window.__studio?.backend !== "webgpu")
      throw new Error(
        "viewPng reads a WebGPU view; on WebGL2 use page.screenshot",
      );
    return document.querySelector("canvas.view").toDataURL("image/png");
  });
  return Buffer.from(url.slice(url.indexOf(",") + 1), "base64");
}

/** A screenshot of the page (the options of `page.screenshot`) with the 3-D view in it. On
 *  WebGPU an image of `viewPng` takes the place of the canvas, under the cards, for the
 *  screenshot only. */
export async function screenshotWithView(page, options = {}) {
  if ((await page.evaluate(() => window.__studio?.backend)) !== "webgpu")
    return page.screenshot(options);
  const png = await viewPng(page);
  await page.evaluate((b64) => {
    const canvas = document.querySelector("canvas.view");
    const image = document.createElement("img");
    image.id = "view-png";
    image.className = canvas.className;
    image.src = `data:image/png;base64,${b64}`;
    canvas.after(image);
    canvas.style.visibility = "hidden";
    return image.decode();
  }, png.toString("base64"));
  try {
    return await page.screenshot(options);
  } finally {
    await page.evaluate(() => {
      document.getElementById("view-png")?.remove();
      document.querySelector("canvas.view").style.visibility = "";
    });
  }
}
