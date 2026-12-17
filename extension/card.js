// The little window that opens under a word.

const CASES = {
  Nom: ["Nominative", "#64748b"],
  Gen: ["Genitive", "#64748b"],
  Acc: ["Accusative", "#f5b800"],
  Dat: ["Dative", "#8b5cf6"],
};
const MAX_MEANING_LENGTH = 110;

const CARD_CSS = `
  :host { all: initial; }
  .card {
    box-sizing: border-box; width: max-content; min-width: 220px; max-width: 340px;
    padding: 16px 18px; border-radius: 16px;
    background: #141a2e; color: #eef1fa; border: 1px solid #2b3350;
    box-shadow: 0 12px 32px rgba(5, 8, 20, .45);
    font: 500 15px/1.45 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    text-align: left; overflow-wrap: break-word;
  }
  .top { display: flex; align-items: center; gap: 8px; }
  .word { font-size: 19px; font-weight: 700; letter-spacing: -.01em; margin-right: 4px; min-width: 0; }
  .badge { padding: 3px 10px; border-radius: 99px; font-size: 12.5px; font-weight: 600; white-space: nowrap; }
  .level { background: #15301f; color: #86e5a4; }
  .kind { background: #1f2640; color: #a3acc8; }
  .speak {
    margin-left: auto; padding: 6px; border: 0; border-radius: 8px; background: none;
    color: #a3acc8; cursor: pointer; display: grid;
  }
  .speak:hover { background: #1f2640; color: #eef1fa; }
  button:focus-visible { outline: 2px solid #7aa2f7; outline-offset: 2px; }
  .case { display: flex; align-items: center; gap: 8px; margin-top: 6px; color: #a3acc8; font-size: 13.5px; }
  .case i { flex: none; width: 16px; height: 3px; border-radius: 2px; }
  .meaning { margin-top: 12px; font-size: 16px; font-weight: 600; }
  .part { margin-top: 6px; }
  .part b { font-weight: 700; }
  .part span, .quiet { color: #a3acc8; }
  .ask {
    margin-top: 12px; padding: 5px 12px; border: 1px solid #2b3350; border-radius: 99px;
    background: none; color: #a3acc8; font: inherit; font-size: 13px; cursor: pointer;
  }
  .ask:hover { background: #1f2640; color: #eef1fa; }
  .context { margin-top: 12px; padding-top: 12px; border-top: 1px solid #2b3350; }
  .context p { margin: 0; }
  .context p + p { margin-top: 4px; font-size: 13.5px; }
  .error { margin-top: 10px; color: #ffb4a8; font-size: 13.5px; }
`;

const SPEAKER_SVG =
  '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"' +
  ' stroke-linecap="round" stroke-linejoin="round"><path d="M11 5 6 9H3v6h3l5 4z"/>' +
  '<path d="M15.5 8.5a5 5 0 0 1 0 7"/><path d="M18.5 5.5a9 9 0 0 1 0 13"/></svg>';

function make(tag, className, text) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text != null) el.textContent = text;
  return el;
}

class Card {
  constructor({ onSpeak, onAsk }) {
    this.onSpeak = onSpeak;
    this.onAsk = onAsk;
    this.host = document.createElement("germanex-card");
    // A popover sits above everything else, including the page's own dialogs.
    this.host.popover = "manual";
    this.host.style.cssText =
      "all:initial;position:fixed;inset:auto;margin:0;padding:0;border:0;background:none;overflow:visible";
    const root = this.host.attachShadow({ mode: "open" });
    const style = make("style", null, CARD_CSS);
    this.body = make("div", "card");
    this.body.lang = "en";
    root.append(style, this.body);
  }

  get isOpen() {
    return this.host.isConnected;
  }

  contains(x, y) {
    if (!this.isOpen) return false;
    const r = this.host.getBoundingClientRect();
    return x >= r.left && x <= r.right && y >= r.top && y <= r.bottom;
  }

  // anchor: the rectangle of the word on screen
  open(anchor, info, token) {
    this.anchor = anchor;
    this.render(info, token);
    if (!this.isOpen) {
      document.documentElement.append(this.host);
      this.host.showPopover();
    }
    this.place();
  }

  openError(anchor, message) {
    this.anchor = anchor;
    this.body.replaceChildren(make("div", "error", message));
    this.body.firstChild.style.marginTop = "0";
    if (!this.isOpen) {
      document.documentElement.append(this.host);
      this.host.showPopover();
    }
    this.place();
  }

  close() {
    this.host.remove();
  }

  place() {
    const gap = 8;
    const { width, height } = this.body.getBoundingClientRect();
    const left = Math.max(gap, Math.min(this.anchor.left - 10, innerWidth - width - gap));
    const below = this.anchor.bottom + gap;
    const fitsBelow = below + height <= innerHeight - gap;
    const top = fitsBelow ? below : Math.max(gap, this.anchor.top - gap - height);
    this.host.style.left = `${left}px`;
    this.host.style.top = `${top}px`;
  }

  render(info, token) {
    const spoken = info.article ? `${info.article} ${info.head}` : info.head;
    const top = make("div", "top");
    top.append(make("span", "word", spoken));
    top.firstChild.lang = "de";
    if (info.level) top.append(make("span", "badge level", info.level));
    if (info.pos) top.append(make("span", "badge kind", info.pos));
    const speak = make("button", "speak");
    speak.innerHTML = SPEAKER_SVG;
    speak.setAttribute("aria-label", `Say “${spoken}”`);
    speak.addEventListener("click", () => this.onSpeak(spoken));
    top.append(speak);
    this.body.replaceChildren(top);

    if (token.case) {
      const [name, color] = CASES[token.case];
      const line = make("div", "case");
      const swatch = make("i");
      swatch.style.background = color;
      const number = { Sing: "singular", Plur: "plural" }[token.number];
      line.append(swatch, [name, number].filter(Boolean).join(" ") + (token.reason ? ` · ${token.reason}` : ""));
      this.body.append(line);
    }

    if (info.meanings.length) {
      let text = info.meanings[0];
      for (const meaning of info.meanings.slice(1, 6)) {
        if (text.length + meaning.length > MAX_MEANING_LENGTH) break;
        text += `, ${meaning}`;
      }
      this.body.append(make("div", "meaning", text));
    }
    for (const part of info.parts ?? []) {
      const line = make("div", "part");
      const word = make("b", null, part.word);
      word.lang = "de";
      line.append(word, " ", make("span", null, part.meaning));
      this.body.append(line);
    }

    this.ask = make("button", "ask", "Meaning in this sentence");
    this.ask.addEventListener("click", () => this.onAsk());
    this.body.append(this.ask);
  }

  showAsking() {
    this.ask?.remove();
    this.context = make("div", "context");
    this.context.append(make("p", "quiet", "Asking Claude…"));
    this.body.append(this.context);
    this.place();
  }

  showContext(answer) {
    this.context.replaceChildren(make("p", "meaning", answer.meaning));
    if (answer.sentence) this.context.append(make("p", "quiet", answer.sentence));
    this.place();
  }

  showError(message) {
    this.context?.remove();
    this.body.querySelector(".error")?.remove();
    this.body.append(make("div", "error", message));
    this.place();
  }
}
