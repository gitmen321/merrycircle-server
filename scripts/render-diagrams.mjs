import { cpSync, existsSync, mkdirSync, readdirSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../", import.meta.url));
const frontend = ["../merrycircle-frontend", "../frontend"]
  .map((folder) => resolve(root, folder))
  .find((folder) => existsSync(resolve(folder, "node_modules/@mermaid-js/mermaid-cli/src/cli.js")));
if (!frontend) throw new Error("Install the existing frontend's locked dependencies first (npm ci).");
const available = readdirSync(resolve(root, "docs/architecture/mermaid")).filter((file) => file.endsWith(".mmd"));
const requested = process.argv.slice(2).map((name) => name.endsWith(".mmd") ? name : `${name}.mmd`);
if (requested.some((file) => !available.includes(file))) throw new Error("Pass existing diagram basenames, for example 01-system 12-current-backend.");
const files = requested.length ? requested : available;
mkdirSync(resolve(root, "docs/architecture/images"), { recursive: true });
for (const file of files) {
  for (const format of ["svg", "png"]) {
    const result = spawnSync(process.execPath, [
      resolve(frontend, "node_modules/@mermaid-js/mermaid-cli/src/cli.js"),
      "-i", resolve(root, "docs/architecture/mermaid", file),
      "-o", resolve(root, "docs/architecture/images", file.replace(/\.mmd$/, `.${format}`)),
      "-p", resolve(root, "scripts/puppeteer.json"),
      "-b", "#FFFBF4", "--size", "1800", "-s", "1.5",
    ], { cwd: root, stdio: "inherit" });
    if (result.error) throw result.error;
    if (result.status !== 0) process.exit(result.status ?? 1);
  }
  // Each repository's README uses its own local image and editable source.
  if (file === "01-system.mmd") {
    for (const relative of ["mermaid/01-system.mmd", "images/01-system.svg", "images/01-system.png"]) {
      const destination = resolve(frontend, "docs/architecture", relative);
      mkdirSync(dirname(destination), { recursive: true });
      cpSync(resolve(root, "docs/architecture", relative), destination);
    }
  }
}
