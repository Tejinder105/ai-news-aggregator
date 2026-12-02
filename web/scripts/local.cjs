const { spawn, spawnSync } = require("node:child_process");
const { closeSync, existsSync, mkdirSync, openSync } = require("node:fs");
const { createConnection } = require("node:net");
const { dirname, resolve } = require("node:path");
const { setTimeout: delay } = require("node:timers/promises");
const { loadEnvConfig } = require("@next/env");
const { Client } = require("pg");

const web = resolve(__dirname, "..");
const root = resolve(web, "..");
const logs = resolve(root, ".local");
const actions = ["start", "status", "digest"];

function configuration() {
  const env = loadEnvConfig(web, true).combinedEnv;
  const origin = new URL(env.PORTAL_ORIGIN || "http://localhost:3000");
  if (origin.protocol !== "http:" || !["localhost", "127.0.0.1"].includes(origin.hostname) || origin.href !== origin.origin + "/") {
    throw new Error("Set PORTAL_ORIGIN to an HTTP loopback origin in web/.env.local.");
  }
  let database;
  try {
    database = new URL(env.DATABASE_URL);
  } catch {
    throw new Error("Set a valid DATABASE_URL in web/.env.local.");
  }
  if (!["postgres:", "postgresql:"].includes(database.protocol) || !["localhost", "127.0.0.1", "[::1]"].includes(database.hostname) || !database.pathname.slice(1)) {
    throw new Error("Use a local PostgreSQL database in DATABASE_URL.");
  }
  const smtpPort = Number(env.SMTP_PORT || 1025);
  if (env.SMTP_HOST !== "127.0.0.1" || env.SMTP_SECURITY !== "none" || !env.MY_EMAIL || env.SMTP_USERNAME || env.APP_PASSWORD || !Number.isInteger(smtpPort) || smtpPort < 1 || smtpPort > 65535) {
    throw new Error("Configure unauthenticated local SMTP in web/.env.local using web/.env.example.");
  }
  const inboxPort = Number(env.MAILPIT_UI_PORT || 8025);
  if (!Number.isInteger(inboxPort) || inboxPort < 1 || inboxPort > 65535 || inboxPort === smtpPort) {
    throw new Error("MAILPIT_UI_PORT must be a valid port distinct from SMTP_PORT.");
  }
  return {
    database: env.DATABASE_URL,
    origin: origin.origin,
    portalPort: origin.port || "80",
    smtpPort,
    inbox: "http://127.0.0.1:" + inboxPort,
    inboxPort,
    workerEnv: { ...env, PORTAL_ORIGIN: origin.origin, SMTP_PORT: String(smtpPort), SMTP_USERNAME: "", APP_PASSWORD: "" },
  };
}

async function checkDatabase(connectionString) {
  const client = new Client({ connectionString, connectionTimeoutMillis: 3000 });
  try {
    await client.connect();
    await client.query("SELECT 1");
  } catch (error) {
    const messages = {
      "28P01": "PostgreSQL rejected the credentials in web/.env.local.",
      "3D000": "The database in web/.env.local does not exist. Create it and run this command again.",
      ECONNREFUSED: "Start your local PostgreSQL service and check the port in web/.env.local.",
    };
    throw new Error(messages[error.code] || "Could not connect to local PostgreSQL.");
  } finally {
    await client.end();
  }
}

async function get(url) {
  return fetch(url, { signal: AbortSignal.timeout(1500) }).catch(() => null);
}

async function portalReady(config) {
  const response = await get(config.origin + "/api/health");
  return response?.ok && (await response.text()) === "ok";
}

async function mailpitReady(config) {
  const response = await get(config.inbox + "/readyz");
  if (!response?.ok) return false;
  return new Promise((resolve) => {
    const socket = createConnection({ host: "127.0.0.1", port: config.smtpPort });
    socket.setEncoding("utf8");
    socket.setTimeout(1000);
    const finish = (ready) => { socket.destroy(); resolve(ready); };
    socket.once("data", (greeting) => finish(/^220 .+Mailpit/i.test(greeting)));
    socket.once("timeout", () => finish(false));
    socket.once("error", () => finish(false));
    socket.once("end", () => finish(false));
  });
}

function startBackground(command, args, cwd, logPath, env = process.env) {
  mkdirSync(logs, { recursive: true });
  const log = openSync(logPath, "a");
  try {
    const child = spawn(command, args, { cwd, env, detached: true, windowsHide: true, stdio: ["ignore", log, log] });
    return new Promise((resolve, reject) => {
      child.once("error", reject);
      child.once("spawn", () => { child.unref(); resolve(child); });
    });
  } finally {
    closeSync(log);
  }
}

async function waitFor(check, child, label, logPath) {
  for (let attempt = 0; attempt < 60 && child.exitCode === null; attempt += 1) {
    if (await check()) return;
    await delay(500);
  }
  throw new Error(label + " did not become ready. Check " + logPath + ".");
}

function runPython(args, env) {
  const python = resolve(root, ".venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
  if (!existsSync(python)) throw new Error("Run uv sync --locked from the project root first.");
  const result = spawnSync(python, ["-B", ...args], { cwd: root, env, stdio: "inherit" });
  if (result.error || result.status !== 0) throw new Error("Python command failed: " + args.join(" "));
}

async function start(config) {
  runPython(["-m", "app.database.create_tables"], config.workerEnv);

  if (!await mailpitReady(config)) {
    if (await get(config.inbox + "/readyz")) throw new Error("The inbox port is in use or Mailpit is listening on a different SMTP port. Check SMTP_PORT.");
    const installed = process.env.LOCALAPPDATA && resolve(process.env.LOCALAPPDATA, "ai-news-aggregator", "mailpit", "mailpit.exe");
    const binary = process.env.MAILPIT_EXE || (installed && existsSync(installed) ? installed : "mailpit");
    const existingInbox = config.inboxPort === 8025 && installed && resolve(dirname(installed), "inbox.sqlite");
    const inboxFile = existingInbox && existsSync(existingInbox) ? existingInbox : resolve(logs, "inbox.sqlite");
    const log = resolve(logs, "mailpit.log");
    const child = await startBackground(binary, ["--listen", "127.0.0.1:" + config.inboxPort, "--smtp", "127.0.0.1:" + config.smtpPort,
      "--allowed-hosts", "127.0.0.1,localhost", "--database", inboxFile, "--disable-version-check"], root, log)
      .catch(error => { if (error.code === "ENOENT") throw new Error("Install Mailpit or set MAILPIT_EXE to its executable path."); throw error; });
    await waitFor(() => mailpitReady(config), child, "Mailpit", log);
    console.log("Started Mailpit (PID " + child.pid + ")");
  }

  if (!await portalReady(config)) {
    if (await get(config.origin + "/")) throw new Error("A portal is already running but failed its database health check. Check its logs or restart it from its original terminal.");
    const log = resolve(logs, "portal.log");
    const child = await startBackground(process.execPath, [resolve(web, "node_modules/next/dist/bin/next"), "dev", "--hostname", "127.0.0.1", "--port", config.portalPort], web, log, config.workerEnv);
    await waitFor(() => portalReady(config), child, "Portal", log);
    console.log("Started portal (PID " + child.pid + ")");
  }
}

async function main() {
  const action = process.argv[2];
  if (!actions.includes(action)) throw new Error("Usage: node web/scripts/local.cjs start|status|digest");
  const config = configuration();
  await checkDatabase(config.database);
  if (action === "start") await start(config);

  const [portal, mailpit] = await Promise.all([portalReady(config), mailpitReady(config)]);
  console.log("Portal " + config.origin + " — " + (portal ? "ready" : "unavailable"));
  console.log("Mailpit " + config.inbox + " — " + (mailpit ? "ready" : "unavailable"));
  if (!portal || !mailpit) throw new Error("Run the local start command and resolve any errors before continuing.");
  if (action === "digest") runPython(["main.py", "--subscribers"], config.workerEnv);
}

main().catch(error => { console.error(error.message); process.exitCode = 1; });
