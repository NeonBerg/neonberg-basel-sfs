// Runs the Vitest CLI with a normalised working directory.
// On Windows, starting Vitest from a cwd with a lowercase drive letter ("c:\...", common in VS Code and some
// shells) loads two copies of the vitest module and every suite fails with "Vitest failed to find the current
// suite" / "Cannot read properties of undefined (reading 'config')". Upper-casing the drive letter avoids it.
//   node scripts/vitest.mjs [vitest args...]
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const upperDrive = (p) => p.replace(/^([a-z]):/, (_, d) => `${d.toUpperCase()}:`);
const cwd = upperDrive(fileURLToPath(new URL("..", import.meta.url)));
const cli = upperDrive(fileURLToPath(new URL("../node_modules/vitest/vitest.mjs", import.meta.url)));

const r = spawnSync(process.execPath, [cli, ...process.argv.slice(2)], { cwd, stdio: "inherit", env: process.env });
process.exit(r.status ?? 1);
