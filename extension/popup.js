const toggle = document.getElementById("on");
const siteLabel = document.getElementById("site");
const helper = document.getElementById("helper");

async function showPage() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  const page = await chrome.tabs.sendMessage(tab.id, { type: "pageState" }).catch(() => null);
  if (!page) {
    siteLabel.textContent = "Not available here. If this is a normal page, reload it.";
    return;
  }
  siteLabel.textContent = page.site;
  toggle.checked = page.active;
  toggle.disabled = false;
  toggle.addEventListener("change", async () => {
    const { sites = {} } = await chrome.storage.local.get("sites");
    await chrome.storage.local.set({ sites: { ...sites, [page.site]: toggle.checked } });
  });
}

async function showHelper() {
  const reply = await chrome.runtime.sendMessage({ type: "status" });
  helper.classList.toggle("bad", !reply.ok);
  if (!reply.ok) helper.textContent = reply.error;
  else if (reply.result.claude) helper.textContent = "Helper running, Claude connected.";
  else helper.textContent = "Helper running. Claude Code not found, so only the dictionary is used.";
}

showPage();
showHelper();
