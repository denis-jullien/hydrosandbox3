// The GL renderer of a page, and the rule that refuses a software rasteriser for a run on the
// GPU (scripts/pictures.mjs and scripts/measure_viewer.mjs). A software rasteriser draws with
// the CPU: its times and its pictures are not those of a machine with a GPU. Chrome names
// such a renderer SwiftShader; the Mesa drivers name it llvmpipe or softpipe; others say
// "Software".

/** The words of the name of a software rasteriser. */
const SOFTWARE = /swiftshader|llvmpipe|softpipe|software/i;

/** The GL renderer of `page` (`UNMASKED_RENDERER_WEBGL` of a new WebGL2 context), or null
 *  when the page has no WebGL2. */
export function rendererOf(page) {
  return page.evaluate(() => {
    const context = document.createElement("canvas").getContext("webgl2");
    if (context === null) return null;
    const info = context.getExtension("WEBGL_debug_renderer_info");
    return context.getParameter(
      info ? info.UNMASKED_RENDERER_WEBGL : context.RENDERER,
    );
  });
}

/** True when `renderer` is a software rasteriser; no renderer (no WebGL2) counts as one. */
export function isSoftware(renderer) {
  return renderer === null || SOFTWARE.test(renderer);
}

/** Throw when the run is on the GPU (`gl` "hardware") and `renderer` is a software
 *  rasteriser. `option`: the words of the option that keeps such a run under its own name. */
export function refuseSoftware(renderer, gl, option) {
  if (gl === "hardware" && isSoftware(renderer))
    throw new Error(
      `the GL renderer is ${renderer}: a software rasteriser, not the GPU. ` +
        `Run with ${option} to keep such a run under its own name.`,
    );
}
