// Contract smoke test against a running backend (cross-platform wrapper around vitest).
//   npm run smoke                                        -> http://localhost:8800, price-rule question
//   npm run smoke -- http://localhost:8800 "<question>"  -> full end-to-end question
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const [url = "http://localhost:8800", question] = process.argv.slice(2);
const env = { ...process.env, LIVE_API_URL: url };
if (question) env.SMOKE_QUESTION = question;
console.log(`smoke test against ${url}`);
// scripts/vitest.mjs normalises the Windows drive-letter case (see there)
const runner = new URL("./vitest.mjs", import.meta.url);
const r = spawnSync(process.execPath, [fileURLToPath(runner), "run", "src/api/live.smoke.test.ts", "--reporter=verbose"], {
  env,
  stdio: "inherit",
});
process.exit(r.status ?? 1);
