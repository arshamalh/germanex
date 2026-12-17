// Turns a page into sentences-in-blocks and back: every character of the clean
// text remembers which text node it came from, so nothing on the page is changed.

const SKIP_TAGS = new Set([
  "HEAD", "SCRIPT", "STYLE", "NOSCRIPT", "TEMPLATE", "TEXTAREA", "INPUT", "SELECT", "CODE", "KBD",
  "SVG", "MATH", "CANVAS", "IFRAME", "OBJECT", "VIDEO", "AUDIO",
]);
// Soft hyphens and zero-width characters: invisible, but they break words apart.
const INVISIBLE = /[\u00AD\u200B\u200C\u200D\u2060\uFEFF]/;
const LETTER = /\p{L}/u;

class Segment {
  constructor(owner) {
    this.owner = owner;
    this.text = "";
    this.nodes = [];
    this.nodeIndex = []; // per character: which node
    this.nodeOffset = []; // per character: where in that node
    this.tokens = null;
    this.ranges = [];
  }

  add(node) {
    const data = node.data;
    const index = this.nodes.push(node) - 1;
    for (let i = 0; i < data.length; i++) {
      let ch = data[i];
      if (INVISIBLE.test(ch)) continue;
      if (/\s/.test(ch)) {
        if (!this.text || this.text.endsWith(" ")) continue;
        ch = " ";
      }
      this.text += ch;
      this.nodeIndex.push(index);
      this.nodeOffset.push(i);
    }
  }

  range(start, end) {
    return new StaticRange({
      startContainer: this.nodes[this.nodeIndex[start]],
      startOffset: this.nodeOffset[start],
      endContainer: this.nodes[this.nodeIndex[end - 1]],
      endOffset: this.nodeOffset[end - 1] + 1,
    });
  }

  // Position in the clean text of a character in a text node, or -1.
  indexOf(node, offset) {
    const n = this.nodes.indexOf(node);
    if (n < 0) return -1;
    for (let i = this.nodeIndex.indexOf(n); i >= 0 && this.nodeIndex[i] === n; i++) {
      if (this.nodeOffset[i] >= offset) return i;
    }
    return -1;
  }

  // The token at a position. Before the analysis is in, the bare word.
  tokenAt(i) {
    const token = this.tokens?.find((t) => t.start <= i && i < t.end);
    if (token) return token;
    if (!LETTER.test(this.text[i] ?? "")) return null;
    let start = i;
    let end = i + 1;
    while (start > 0 && LETTER.test(this.text[start - 1])) start--;
    while (end < this.text.length && LETTER.test(this.text[end])) end++;
    return { start, end };
  }

  sentenceAt(i) {
    for (const s of new Intl.Segmenter("de", { granularity: "sentence" }).segment(this.text)) {
      if (i < s.index + s.segment.length) return s.segment.trim().slice(0, 600);
    }
    return this.text.slice(0, 600);
  }
}

const Scanner = {
  // All readable German text under root, split at block boundaries and <br>.
  collect(root) {
    const segments = [];
    let current = null;

    const flush = () => {
      if (current && LETTER.test(current.text)) segments.push(current);
      current = null;
    };
    const walk = (node, owner) => {
      for (let child = node.firstChild; child; child = child.nextSibling) {
        if (child.nodeType === Node.TEXT_NODE) {
          current ??= new Segment(owner);
          current.add(child);
        } else if (child.nodeType === Node.ELEMENT_NODE) {
          if (child.tagName === "BR") {
            flush();
            continue;
          }
          if (this.isSkipped(child)) continue;
          const display = getComputedStyle(child).display;
          if (display === "none") continue;
          if (this.isInline(display)) {
            walk(child, owner);
          } else {
            flush();
            walk(child, child);
            flush();
          }
        }
      }
    };
    if (!this.isInsideSkipped(root)) walk(root, root);
    flush();
    return segments;
  },

  isInline: (display) => display.startsWith("inline") || display === "contents" || display === "ruby",

  isSkipped: (el) =>
    SKIP_TAGS.has(el.tagName.toUpperCase()) ||
    el.isContentEditable ||
    (el.lang && el !== document.documentElement && !/^de\b/i.test(el.lang)),

  isInsideSkipped(el) {
    for (; el && el !== document.documentElement; el = el.parentElement) {
      if (this.isSkipped(el)) return true;
    }
    return false;
  },

  // The block that a node's text belongs to.
  blockOf(node) {
    let el = node.nodeType === Node.ELEMENT_NODE ? node : node.parentElement;
    while (el && el !== document.body && this.isInline(getComputedStyle(el).display)) {
      el = el.parentElement;
    }
    return el;
  },
};
