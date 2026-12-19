const field = id => document.getElementById(id);
const port = field("port"), token = field("token"), statusField = field("status");
let automatic = false;

async function pairingFile() {
  try {
    const response = await fetch(chrome.runtime.getURL("settings.json"), {cache: "no-store"});
    if (!response.ok) return null;
    const file = await response.json();
    if (Number.isInteger(file.bridgePort) && file.bridgePort > 0 && file.bridgePort <= 65535 &&
        typeof file.bridgeToken === "string" && file.bridgeToken) return file;
  } catch (_) { /* Separately packaged copies pair through local storage. */ }
  return null;
}

function populate(file, stored) {
  automatic = Boolean(file);
  field("mode").textContent = automatic ? "MANAGED BY DESKTOP" : "MANUAL PAIRING";
  field("instructions").textContent = automatic
    ? "AniPresence keeps this connection up to date. If the test fails, click the browser indicator in the desktop app and choose Repair connection."
    : "In the desktop app, open the Bridge folder. Copy bridgePort and bridgeToken from settings.json. Keep the file and token private.";
  port.readOnly = automatic;
  port.value = (file || stored).bridgePort;
  token.value = automatic ? "" : stored.bridgeToken;
  token.required = !automatic;
  field("manual").hidden = field("save").hidden = automatic;
}

async function testConnection(save) {
  field("test").disabled = field("save").disabled = true;
  statusField.textContent = "Checking the desktop…";
  statusField.className = "status";
  try {
    const file = await pairingFile();
    if (file) populate(file);
    else if (automatic) throw new Error("Missing pairing file");
    const config = file || {bridgePort: port.valueAsNumber, bridgeToken: token.value.trim()};
    if (!file && (!field("pairing").reportValidity() || !config.bridgeToken)) {
      statusField.textContent = "Enter a valid port and pairing token.";
      return;
    }
    const res = await fetch(`http://127.0.0.1:${config.bridgePort}/ping`, {
      method: "POST", redirect: "error", signal: AbortSignal.timeout(4000),
      headers: {"X-AniPresence-Token": config.bridgeToken},
    });
    if (!res.ok || (await res.json()).ok !== true) {
      statusField.textContent = res.status === 403 ? "Pairing rejected. Check the token or repair the connection." : "The desktop did not accept the connection.";
      statusField.classList.add("err");
      return;
    }
    if (save && !file) await chrome.storage.local.set(config);
    statusField.textContent = save && !file ? "Connected. Pairing saved." : "Connected to AniPresence.";
    statusField.classList.add("ok");
  } catch (_) {
    statusField.textContent = "Couldn’t reach AniPresence. Open the desktop app and try again.";
    statusField.classList.add("err");
  } finally {
    field("test").disabled = field("save").disabled = false;
  }
}

field("test").addEventListener("click", () => testConnection(false));
field("pairing").addEventListener("submit", event => {
  event.preventDefault();
  testConnection(true);
});
chrome.storage.local.get({bridgePort: 8793, bridgeToken: ""}, async stored => {
  populate(await pairingFile(), stored);
  field("test").disabled = false;
});
