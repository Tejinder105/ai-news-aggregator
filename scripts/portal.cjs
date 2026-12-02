const { spawnSync } = require("node:child_process");
const { existsSync } = require("node:fs");
const path = require("node:path");

const root = path.resolve(__dirname, "..");
const web = path.join(root, "web");

// Next.js loads the portal's own env files after the repository-level Neon settings.
for (const filename of [".env.local", ".env"]) {
  const envFile = path.join(root, filename);
  if (existsSync(envFile)) process.loadEnvFile(envFile);
}

const next = path.join(web, "node_modules", "next", "dist", "bin", "next");
if (!existsSync(next)) {
  console.error("Install the portal dependencies with npm --prefix web ci.");
  process.exitCode = 1;
} else {
  const result = spawnSync(process.execPath, [next, ...process.argv.slice(2)], {
    cwd: web,
    stdio: "inherit",
  });
  if (result.error) console.error(result.error.message);
  process.exitCode = result.status ?? 1;
}
