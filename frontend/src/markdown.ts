import MarkdownIt from "markdown-it";
import math from "@traptitech/markdown-it-katex";
import "katex/dist/katex.min.css";
import DOMPurify from "dompurify";

const md = new MarkdownIt({ html: true, linkify: false }).use(math, {
  throwOnError: false,
  trust: false,
});
// Keep OCR table markup while removing authored styling and remote resources.
const allowed = new Set([
  "table",
  "thead",
  "tbody",
  "tfoot",
  "tr",
  "td",
  "th",
  "caption",
  "sup",
  "sub",
  "br",
  "b",
  "i",
  "em",
  "strong",
  "p",
  "div",
  "span",
  "ol",
  "ul",
  "li",
  "h1",
  "h2",
  "h3",
  "h4",
  "h5",
  "h6",
]);
for (const rule of ["html_inline", "html_block"]) {
  md.renderer.rules[rule] = (tokens, index) =>
    tokens[index].content.replace(/<[^>]+>/g, (tag) => {
      const name = tag.match(/^<\/?([a-z0-9]+)/i)?.[1]?.toLowerCase();
      if (!name || !allowed.has(name)) return "";
      if (tag.startsWith("</")) return "</" + name + ">";
      const spans = Array.from(
        tag.matchAll(/\b(rowspan|colspan)\s*=\s*["']?(\d+)/gi),
        (m) => " " + m[1] + '="' + m[2] + '"',
      ).join("");
      return "<" + name + spans + ">";
    });
}
export function render(text: string) {
  const clean = DOMPurify.sanitize(md.render(text), {
    FORBID_TAGS: [
      "style",
      "form",
      "input",
      "button",
      "iframe",
      "video",
      "audio",
      "source",
      "object",
      "embed",
      "image",
      "use",
    ],
    FORBID_ATTR: ["src", "srcset", "id", "name", "target"],
  });
  return clean;
}
// Keep large OCR images outside the Markdown parser. Only restore validated
// inline raster data after sanitizing the surrounding markup.
export function renderPaper(text: string) {
  const images: string[] = [];
  const prefix = "sfimg" + crypto.randomUUID().replaceAll("-", "");
  const source = text.replace(
    /<img\b[^>]*?\bsrc\s*=\s*["'](data:image\/(?:png|jpeg|webp);base64,[a-z0-9+/]+=*)["'][^>]*>|!\[[^\]]*\]\((data:image\/(?:png|jpeg|webp);base64,[a-z0-9+/]+=*)\)/gi,
    (_, html, markdown) => {
      images.push(html || markdown);
      return prefix + images.length + "end";
    },
  );
  const clean = render(source);
  if (!images.length) return clean;
  return clean.replace(new RegExp(prefix + "(\\d+)end", "g"), (_, index) =>
    '<img alt="论文插图" src="' + images[Number(index) - 1] + '">',
  );
}
