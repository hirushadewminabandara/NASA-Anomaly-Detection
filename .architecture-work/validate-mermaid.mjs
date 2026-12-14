import fs from 'node:fs';
import path from 'node:path';
import { JSDOM } from 'jsdom';

const dom = new JSDOM('<!doctype html><html><body></body></html>', { url: 'http://localhost' });
globalThis.window = dom.window;
globalThis.document = dom.window.document;
globalThis.DOMParser = dom.window.DOMParser;
globalThis.Element = dom.window.Element;
globalThis.HTMLElement = dom.window.HTMLElement;
globalThis.SVGElement = dom.window.SVGElement;
Object.defineProperty(globalThis, 'navigator', { value: dom.window.navigator, configurable: true });
const { default: mermaid } = await import('mermaid');

const dir = 'E:/AI PROJECT/NASA/.architecture-work/mermaid';
const files = fs.readdirSync(dir).filter(name => name.endsWith('.mmd')).sort();
mermaid.initialize({ startOnLoad: false, securityLevel: 'strict' });
let failures = 0;
for (const file of files) {
  const source = fs.readFileSync(path.join(dir, file), 'utf8');
  try {
    await mermaid.parse(source);
    console.log(`PASS ${file}`);
  } catch (error) {
    failures += 1;
    console.error(`FAIL ${file}: ${error.message}`);
  }
}
console.log(JSON.stringify({ total: files.length, failures }));
if (files.length !== 9 || failures > 0) process.exit(1);
