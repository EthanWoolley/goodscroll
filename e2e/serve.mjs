// Serves the Expo web export with a fallback to index.html (so deep links work),
// plus a fixture RSS feed at /fixtures/feed.xml for the end-to-end tests.
import { createServer } from "node:http";
import { readFile, stat } from "node:fs/promises";
import { extname, join, normalize } from "node:path";

const root = process.argv[2] ?? "app/dist";
const port = Number(process.argv[3] ?? 8081);
const types = {
  ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json",
  ".png": "image/png", ".ico": "image/x-icon", ".otf": "font/otf", ".ttf": "font/ttf", ".svg": "image/svg+xml",
};

const FEED = `<?xml version="1.0"?><rss version="2.0"><channel><title>E2E Blog</title>
<item><title>First post</title><link>https://example.com/1</link><guid>e2e-1</guid>
<description>&lt;p&gt;Hello from the fixture feed.&lt;/p&gt;</description>
<pubDate>Mon, 01 Jun 2026 10:00:00 GMT</pubDate></item></channel></rss>`;

createServer(async (req, res) => {
  const path = decodeURIComponent(new URL(req.url, "http://x").pathname);
  if (path === "/fixtures/feed.xml") {
    res.writeHead(200, { "Content-Type": "application/rss+xml" });
    return res.end(FEED);
  }
  let file = normalize(join(root, path));
  if (!file.startsWith(normalize(root))) {
    res.writeHead(403);
    return res.end();
  }
  try {
    if ((await stat(file)).isDirectory()) file = join(file, "index.html");
  } catch {
    file = join(root, "index.html");
  }
  try {
    const body = await readFile(file);
    res.writeHead(200, { "Content-Type": types[extname(file)] ?? "application/octet-stream" });
    res.end(body);
  } catch {
    res.writeHead(404);
    res.end("not found");
  }
}).listen(port, "127.0.0.1", () => console.log(`serving ${root} on http://127.0.0.1:${port}`));
