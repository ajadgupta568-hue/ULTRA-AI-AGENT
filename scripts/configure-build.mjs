import { readFile, writeFile } from "node:fs/promises";

const appUrl = (process.env.APP_URL ?? "").trim();

if (!appUrl) {
  console.log("No app_url provided; building the downloader UI.");
  process.exit(0);
}

let parsed;
try {
  parsed = new URL(appUrl);
} catch {
  throw new Error("APP_URL is not a valid URL.");
}

const approvedHosts = new Set(["ai.studio", "aistudio.google.com"]);
if (
  parsed.protocol !== "https:" ||
  !approvedHosts.has(parsed.hostname.toLowerCase()) ||
  !/^\/apps\/[A-Za-z0-9_-]{6,128}\/?$/.test(parsed.pathname) ||
  parsed.username ||
  parsed.password
) {
  throw new Error("APP_URL must be an official Google AI Studio app share link.");
}

const configPath = "capacitor.config.json";
const config = JSON.parse(await readFile(configPath, "utf8"));
config.server = {
  ...(config.server ?? {}),
  url: parsed.toString(),
  cleartext: false,
  androidScheme: "https",
};

await writeFile(configPath, `${JSON.stringify(config, null, 2)}\n`);
console.log(`Configured Capacitor to load ${parsed.toString()}`);
