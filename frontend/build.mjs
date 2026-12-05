// Build the panel into one ES module that the integration serves as a static file.
//
//   npm run build          writes ../custom_components/logical_devices/frontend/logical-devices-panel.js
//   npm run watch          rebuilds on every change
import { context, build } from "esbuild";
import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";

const here = dirname(fileURLToPath(import.meta.url));
const outfile = resolve(
  here,
  "../custom_components/logical_devices/frontend/logical-devices-panel.js",
);

/** @type {import("esbuild").BuildOptions} */
const options = {
  entryPoints: [resolve(here, "src/main.ts")],
  bundle: true,
  format: "esm",
  target: ["es2022"],
  outfile,
  minify: !process.argv.includes("--no-minify"),
  sourcemap: false,
  legalComments: "none",
  logLevel: "info",
  // useDefineForClassFields must be off for Lit's reactive properties with decorators.
  tsconfig: resolve(here, "tsconfig.json"),
};

if (process.argv.includes("--watch")) {
  const ctx = await context(options);
  await ctx.watch();
  console.log("watching for changes ...");
} else {
  await build(options);
}
