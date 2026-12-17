// Connects pages to the Germanex helper on this Mac, and speaks words aloud.

const HELPER = "com.arsham.germanex";
// The grammar model uses a few hundred MB, so let the helper go when unused.
const IDLE_MS = 10 * 60 * 1000;

let port = null;
let nextId = 1;
let idleTimer = null;
const waiting = new Map();

function connect() {
  port = chrome.runtime.connectNative(HELPER);
  port.onMessage.addListener((reply) => {
    const done = waiting.get(reply.id);
    waiting.delete(reply.id);
    done?.(reply);
  });
  port.onDisconnect.addListener(() => {
    const reason = chrome.runtime.lastError?.message ?? "";
    port = null;
    const error = /not found|forbidden/i.test(reason)
      ? "The Germanex helper is not installed. Run ./install.sh in the germanex folder."
      : `The Germanex helper stopped. ${reason} Details are in host/host.log.`;
    for (const done of waiting.values()) done({ ok: false, error });
    waiting.clear();
  });
}

function askHelper(message) {
  return new Promise((resolve) => {
    if (!port) connect();
    const id = nextId++;
    waiting.set(id, resolve);
    port.postMessage({ ...message, id });
    clearTimeout(idleTimer);
    idleTimer = setTimeout(disconnectIfIdle, IDLE_MS);
  });
}

function disconnectIfIdle() {
  if (waiting.size) {
    idleTimer = setTimeout(disconnectIfIdle, IDLE_MS);
    return;
  }
  port?.disconnect();
  port = null;
}

// Only voices that live on the Mac. Downloaded "Premium" and "Enhanced" voices
// sound best; macOS also ships joke voices, which come last.
const JOKE_VOICES = /eddy|flo|grandma|grandpa|oma|opa|reed|rocko|sandy|shelley/i;

async function germanVoice() {
  const voices = (await chrome.tts.getVoices()).filter(
    (v) => /^de\b/i.test((v.lang ?? "").replace("_", "-")) && !v.remote,
  );
  const score = (v) =>
    (/premium/i.test(v.voiceName) ? 4 : 0) +
    (/enhanced|erweitert|verbessert/i.test(v.voiceName) ? 3 : 0) +
    (/^de-DE$/i.test(v.lang.replace("_", "-")) ? 1 : 0) -
    (JOKE_VOICES.test(v.voiceName) ? 10 : 0);
  return voices.sort((a, b) => score(b) - score(a))[0];
}

async function speak(text) {
  const voice = await germanVoice();
  if (!voice) {
    return {
      ok: false,
      error: "No German voice on this Mac. Add one in System Settings › Accessibility › Spoken Content.",
    };
  }
  chrome.tts.stop();
  await chrome.tts.speak(text, { voiceName: voice.voiceName, lang: voice.lang, rate: 0.9 });
  return { ok: true };
}

const HELPER_REQUESTS = new Set(["analyze", "lookup", "explain", "status"]);

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  let reply;
  if (message.type === "speak") reply = speak(message.text);
  else if (HELPER_REQUESTS.has(message.type)) reply = askHelper(message);
  else return false;
  reply.then(sendResponse, (error) => sendResponse({ ok: false, error: String(error.message ?? error) }));
  return true;
});
