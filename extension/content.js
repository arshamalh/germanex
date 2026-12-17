// Ties it together: decides whether the page is German, asks the helper about the
// text on screen, draws the lines, and opens the card on hover.

const BATCH_CHARS = 6000; // per request to the helper
const HOVER_MS = 180; // rest on a word this long before the card opens
const LEAVE_MS = 250; // time to travel from the word into the card
const RESCAN_MS = 400;

// --- talking to the rest of the extension ---------------------------------

async function ask(message) {
  try {
    return await chrome.runtime.sendMessage(message);
  } catch (error) {
    // The extension was reloaded; this copy of the script is an orphan.
    if (!chrome.runtime?.id) deactivate();
    return { ok: false, error: "Germanex was updated. Reload this page." };
  }
}

// --- underlines -----------------------------------------------------------

const lines = { Acc: new Highlight(), Dat: new Highlight() };
const hoverMark = new Highlight();

const segmentsByOwner = new Map();
let segmentByNode = new WeakMap();
const knownTokens = new Map(); // text -> tokens, so a re-render costs nothing
const queue = new Set();
let working = false;

function addSegments(root) {
  for (const segment of Scanner.collect(root)) {
    if (!segmentsByOwner.has(segment.owner)) {
      segmentsByOwner.set(segment.owner, []);
      nearby.observe(segment.owner);
    }
    segmentsByOwner.get(segment.owner).push(segment);
    for (const node of segment.nodes) segmentByNode.set(node, segment);
    const tokens = knownTokens.get(segment.text);
    if (tokens) applyTokens(segment, tokens);
  }
}

function removeSegments(root) {
  for (const [owner, segments] of segmentsByOwner) {
    if (owner.isConnected && !root.contains(owner)) continue;
    for (const segment of segments) {
      queue.delete(segment);
      for (const [kind, range] of segment.ranges) lines[kind].delete(range);
    }
    segmentsByOwner.delete(owner);
    nearby.unobserve(owner);
  }
}

// Text is analysed shortly before it scrolls into view.
const nearby = new IntersectionObserver(
  (entries) => {
    for (const { isIntersecting, target } of entries) {
      if (!isIntersecting) continue;
      nearby.unobserve(target);
      for (const segment of segmentsByOwner.get(target) ?? []) {
        if (!segment.tokens) queue.add(segment);
      }
    }
    analyzeQueue();
  },
  { rootMargin: "1000px" },
);

async function analyzeQueue() {
  if (working) return;
  working = true;
  while (queue.size && active) {
    const batch = [];
    let size = 0;
    for (const segment of queue) {
      if (batch.length && size + segment.text.length > BATCH_CHARS) break;
      batch.push(segment);
      size += segment.text.length;
      queue.delete(segment);
    }
    const reply = await ask({ type: "analyze", texts: batch.map((s) => s.text) });
    if (!reply.ok) {
      console.warn("Germanex:", reply.error);
      break;
    }
    batch.forEach((segment, i) => {
      const tokens = reply.result[i].map(([start, end, lemma, pos, kase, gender, number, reason]) => ({
        start, end, lemma, pos, case: kase, gender, number, reason,
      }));
      if (knownTokens.size > 3000) knownTokens.clear();
      knownTokens.set(segment.text, tokens);
      // The block may have been re-rendered while we waited.
      if (segmentsByOwner.get(segment.owner)?.includes(segment)) applyTokens(segment, tokens);
    });
  }
  working = false;
}

function applyTokens(segment, tokens) {
  segment.tokens = tokens;
  for (const token of tokens) {
    if (!(token.case in lines)) continue;
    const range = segment.range(token.start, token.end);
    lines[token.case].add(range);
    segment.ranges.push([token.case, range]);
  }
}

// --- pages that change while open -----------------------------------------

const dirty = new Set();
let rescanTimer = null;

const changes = new MutationObserver((records) => {
  for (const { target, addedNodes } of records) {
    if (target === document.documentElement) {
      if ([...addedNodes].includes(document.body)) dirty.add(document.body);
      continue;
    }
    if (!document.body?.contains(target)) continue;
    const block = Scanner.blockOf(target);
    if (block) dirty.add(block);
  }
  if (dirty.size) rescanTimer ??= setTimeout(rescan, RESCAN_MS);
});

function rescan() {
  rescanTimer = null;
  const roots = [...dirty].filter((el) => el.isConnected);
  dirty.clear();
  for (const root of roots) {
    if (roots.some((other) => other !== root && other.contains(root))) continue;
    removeSegments(root);
    addSegments(root);
  }
}

// --- hovering -------------------------------------------------------------

const card = new Card({
  onSpeak: async (text) => {
    const reply = await ask({ type: "speak", text });
    if (!reply.ok) card.showError(reply.error);
  },
  onAsk: () => explain(shown),
});

let pointed = null; // the word under the pointer
let shown = null; // the word the card is about
let openTimer = null;
let closeTimer = null;
let lastMove = 0;

function wordAt(x, y) {
  const caret = document.caretPositionFromPoint(x, y);
  const node = caret?.offsetNode;
  if (node?.nodeType !== Node.TEXT_NODE) return null;
  let segment = segmentByNode.get(node);
  if (!segment || !segmentsByOwner.get(segment.owner)?.includes(segment)) {
    // Text that was hidden when the page was scanned, such as an opened menu.
    if (!LETTER.test(node.data) || Scanner.isInsideSkipped(node.parentElement)) return null;
    const block = Scanner.blockOf(node);
    if (!block) return null;
    removeSegments(block);
    addSegments(block);
    segment = segmentByNode.get(node);
    if (!segment) return null;
  }
  // The caret sits between two characters; the pointer may be on either.
  for (const offset of [caret.offset, caret.offset - 1]) {
    const i = offset < 0 ? -1 : segment.indexOf(node, offset);
    const token = i < 0 ? null : segment.tokenAt(i);
    if (!token) continue;
    const range = document.createRange();
    const spot = segment.range(token.start, token.end);
    range.setStart(spot.startContainer, spot.startOffset);
    range.setEnd(spot.endContainer, spot.endOffset);
    const rect = [...range.getClientRects()].find(
      (r) => x >= r.left - 1 && x <= r.right + 1 && y >= r.top - 1 && y <= r.bottom + 1,
    );
    if (rect) return { segment, start: token.start, end: token.end, range: spot, rect };
  }
  return null;
}

const sameWord = (a, b) => a && b && a.segment === b.segment && a.start === b.start;

function onMove(event) {
  const now = performance.now();
  if (now - lastMove < 40) return;
  lastMove = now;
  const { clientX: x, clientY: y } = event;
  if (event.buttons) return hide(); // selecting text
  if (card.contains(x, y)) {
    pointed = shown;
    clearTimeout(openTimer);
    clearTimeout(closeTimer);
    closeTimer = null;
    return;
  }
  const word = wordAt(x, y);
  if (sameWord(word, pointed)) return;
  pointed = word;
  clearTimeout(openTimer);
  if (word && !sameWord(word, shown)) openTimer = setTimeout(() => show(word), HOVER_MS);
  if (sameWord(word, shown)) {
    clearTimeout(closeTimer);
    closeTimer = null;
  } else if (shown) {
    closeTimer ??= setTimeout(hide, LEAVE_MS);
  }
}

function hide() {
  clearTimeout(openTimer);
  clearTimeout(closeTimer);
  closeTimer = null;
  pointed = shown = null;
  card.close();
  hoverMark.clear();
}

async function show(word) {
  const { segment, start, end, rect } = word;
  const token = segment.tokenAt(start);
  const text = segment.text.slice(start, end);
  const reply = await ask({
    type: "lookup", word: text, lemma: token.lemma, pos: token.pos, gender: token.gender, number: token.number,
  });
  if (!sameWord(pointed, word)) return;
  clearTimeout(closeTimer);
  closeTimer = null;
  shown = word;
  hoverMark.clear();
  hoverMark.add(word.range);
  if (!reply.ok) return card.openError(rect, reply.error);
  const info = reply.result;
  card.open(rect, info, token);
  // Not in the dictionary: let Claude answer, unless the pointer moves on.
  if (!info.meanings.length && !info.parts && token.pos && token.pos !== "PROPN") {
    setTimeout(() => shown === word && explain(word), 500);
  }
}

async function explain(word) {
  if (word.asked) return;
  word.asked = true;
  card.showAsking();
  const { segment, start, end } = word;
  const reply = await ask({
    type: "explain", word: segment.text.slice(start, end), sentence: segment.sentenceAt(start),
  });
  if (shown !== word) return;
  if (reply.ok) card.showContext(reply.result);
  else card.showError(reply.error);
}

const onKey = (event) => event.key === "Escape" && hide();
const onScroll = () => shown && hide();

// --- on and off -----------------------------------------------------------

let active = false;

function activate() {
  if (active) return;
  active = true;
  CSS.highlights.set("germanex-acc", lines.Acc);
  CSS.highlights.set("germanex-dat", lines.Dat);
  CSS.highlights.set("germanex-hover", hoverMark);
  addSegments(document.body);
  changes.observe(document.documentElement, { childList: true, characterData: true, subtree: true });
  document.addEventListener("mousemove", onMove, { passive: true });
  document.addEventListener("mouseleave", hide);
  document.addEventListener("mousedown", onDown, true);
  document.addEventListener("keydown", onKey);
  document.addEventListener("scroll", onScroll, { passive: true, capture: true });
}

// Clicking the page puts the card away; clicking the card does not.
const onDown = (event) => event.target !== card.host && hide();

function deactivate() {
  if (!active) return;
  active = false;
  hide();
  changes.disconnect();
  nearby.disconnect();
  queue.clear();
  segmentsByOwner.clear();
  segmentByNode = new WeakMap();
  lines.Acc.clear();
  lines.Dat.clear();
  document.removeEventListener("mousemove", onMove);
  document.removeEventListener("mouseleave", hide);
  document.removeEventListener("mousedown", onDown, true);
  document.removeEventListener("keydown", onKey);
  document.removeEventListener("scroll", onScroll, { capture: true });
}

const site = location.hostname || "local files";

async function isGerman() {
  if (/^de\b/i.test(document.documentElement.lang)) return true;
  // Many sites carry a wrong or missing language tag, so look at the text too.
  const { languages } = await chrome.i18n.detectLanguage(document.body.innerText.slice(0, 5000));
  return languages[0]?.language === "de" && languages[0].percentage >= 60;
}

async function refresh() {
  const { sites = {} } = await chrome.storage.local.get("sites");
  if (sites[site] ?? (await isGerman())) activate();
  else deactivate();
}

chrome.storage.onChanged.addListener((changed) => changed.sites && refresh());

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (message.type === "pageState") sendResponse({ site, active });
});

refresh();
// Pages that fill themselves in after loading have no text to judge at first.
for (const delay of [1500, 4000]) setTimeout(() => active || refresh(), delay);
