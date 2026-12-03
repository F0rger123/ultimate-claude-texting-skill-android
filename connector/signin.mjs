// Easy Google sign-in for pairing: opens a fresh Chrome window at messages.google.com. You sign in
// there; this script reads the sign-in cookies straight from that window into cookies.json for
// `textlink pair --google`, then closes the window and deletes its temporary profile.
// The window runs with Chrome's device-bound sign-in turned off (for this throwaway profile only). With it
// on, Chrome refreshes the sign-in with a key only it holds, and Google cancels the copy textlink uses
// within minutes to hours. With it off, textlink is the only user of this sign-in and keeps it fresh.
// Cookie values are never printed. Nothing is sent anywhere except between Chrome and this script.
//
//   node connector/signin.mjs
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const CHROME = ["C:/Program Files/Google/Chrome/Application/chrome.exe", "C:/Program Files (x86)/Google/Chrome/Application/chrome.exe"]
  .find((p) => fs.existsSync(p));
if (!CHROME) {
  console.error("Chrome not found.");
  process.exit(1);
}
const dataDir = process.env.TEXTASSIST_HOME || path.join(process.env.LOCALAPPDATA || os.homedir(), "ClaudeAndroidTexting");
const out = path.join(dataDir, "cookies.json");
const profile = fs.mkdtempSync(path.join(os.tmpdir(), "textlink-signin-"));
const PORT = 9333;
const NEED = ["SID", "HSID", "SSID", "APISID", "SAPISID", "OSID"];
const OPTIONAL = ["__Secure-1PSIDTS"];

const chrome = spawn(CHROME, [`--remote-debugging-port=${PORT}`, `--user-data-dir=${profile}`, "--no-first-run",
  "--no-default-browser-check",
  "--disable-features=EnableBoundSessionCredentials,DeviceBoundSessionCredentials,EnableStandardBoundSessionCredentials",
  "https://messages.google.com/web"], { stdio: "ignore" });

async function cookies() {
  const v = await (await fetch(`http://127.0.0.1:${PORT}/json/version`)).json();
  const ws = new WebSocket(v.webSocketDebuggerUrl);
  await new Promise((ok, bad) => { ws.onopen = ok; ws.onerror = bad; });
  const res = await new Promise((ok) => {
    ws.onmessage = (e) => ok(JSON.parse(e.data));
    ws.send(JSON.stringify({ id: 1, method: "Storage.getCookies" }));
  });
  ws.close();
  return res.result?.cookies ?? [];
}

function cleanup() {
  try { chrome.kill(); } catch {}
  setTimeout(() => { try { fs.rmSync(profile, { recursive: true, force: true }); } catch {} }, 1500);
}

console.log("A Chrome window opened. Sign in with the Google account your phone uses.");
console.log("If Messages asks to pair or shows a QR code, ignore it. This window closes by itself.");
const deadline = Date.now() + 10 * 60_000;
while (Date.now() < deadline) {
  await new Promise((r) => setTimeout(r, 2000));
  let list;
  try { list = await cookies(); } catch { continue; }
  const pick = {};
  for (const c of list) {
    const google = c.domain === ".google.com" || c.domain === "google.com";
    if (c.name === "OSID" && c.domain.endsWith("messages.google.com")) pick.OSID = c.value;
    else if (google && [...NEED, ...OPTIONAL].includes(c.name)) pick[c.name] = c.value;
  }
  if (NEED.every((k) => pick[k])) {
    fs.writeFileSync(out, JSON.stringify(pick), { mode: 0o600 });
    console.log("Got the sign-in. Closing the window.");
    cleanup();
    setTimeout(() => process.exit(0), 2000);
    await new Promise(() => {});
  }
}
console.error("Timed out after 10 minutes without a sign-in.");
cleanup();
setTimeout(() => process.exit(1), 2000);
