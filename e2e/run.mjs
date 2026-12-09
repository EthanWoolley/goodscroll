/**
 * End-to-end walk through every main user flow, against the web build and a
 * backend running with GOODSCROLL_FAKE_LLM=1. See e2e/README.md.
 *
 *   node e2e/run.mjs [web url] [api url]
 */
import { mkdir, readFile } from "node:fs/promises";
import { createRequire } from "node:module";

// require() so a globally installed Playwright (NODE_PATH) works as well as a local one.
const { chromium } = createRequire(import.meta.url)("playwright");

const WEB = process.argv[2] ?? "http://127.0.0.1:8081";
const API = process.argv[3] ?? "http://127.0.0.1:8000";
const API_LOG = process.env.API_LOG; // where the backend logs reset codes (no SMTP)
const SHOTS = process.env.SHOTS ?? "e2e/screenshots";
const email = `e2e-${Date.now()}@example.com`;
const password = "correct horse battery";

let page;
let step = 0;
const results = [];

async function check(name, fn) {
  step += 1;
  const label = `${String(step).padStart(2, "0")} ${name}`;
  const start = Date.now();
  try {
    await fn();
    await page.screenshot({ path: `${SHOTS}/${label.replace(/[^\w-]+/g, "_")}.png` });
    results.push({ label, ok: true, ms: Date.now() - start });
    console.log(`ok   ${label} (${Date.now() - start}ms)`);
  } catch (err) {
    await page.screenshot({ path: `${SHOTS}/FAILED_${label.replace(/[^\w-]+/g, "_")}.png` }).catch(() => {});
    results.push({ label, ok: false });
    console.log(`FAIL ${label}\n${err.stack ?? err}`);
    throw err;
  }
}

// Stack navigation on the web keeps earlier screens in the page, hidden, so
// every lookup only considers what's visible.
const visible = (locator) => locator.filter({ visible: true });
const button = (name) => visible(page.getByRole("button", { name, exact: true })).first();
const text = (t) => visible(page.getByText(t, { exact: false })).first();
const field = (label) => visible(page.getByLabel(label, { exact: true })).first();
const role = (r, name) => visible(page.getByRole(r, name ? { name, exact: true } : {})).first();

/** True if the element is inside the viewport (neighbouring cards sit just off it). */
async function onScreen(locator) {
  const box = await locator.boundingBox({ timeout: 500 }).catch(() => null);
  const view = page.viewportSize();
  return !!box && box.y >= 0 && box.y < view.height;
}

/**
 * Move through the deck until the card on screen is a project question.
 * Wikipedia and RSS cards are mixed in (CI can reach Wikipedia), so the
 * question isn't always first. Only the current card is exposed to assistive
 * tech, so a reachable "Answer" button means a question is on screen.
 */
async function goToQuestion(timeout = 20000) {
  const deadline = Date.now() + timeout;
  const answer = button("Answer");
  // Give a card that is sliding in after the last answer time to settle,
  // so we don't skip past a question mid-animation.
  let forward = true;
  while (Date.now() < deadline) {
    if (await answer.waitFor({ timeout: 2500 }).then(() => true, () => false)) return;
    const step = button(forward ? "Next card" : "Previous card");
    if (await step.isEnabled().catch(() => false)) {
      await step.click();
    } else {
      forward = !forward; // Reached one end of the deck: search the other way.
    }
  }
  throw new Error("No question card came up");
}

async function answerVisibleCard() {
  await goToQuestion();
  const choice = role("radio");
  if (await choice.isVisible().catch(() => false)) {
    await choice.click();
  } else {
    await field("Your answer").fill("A clear answer for the test.");
  }
  await button("Answer").click();
}

async function main() {
  await mkdir(SHOTS, { recursive: true });
  const browser = await chromium.launch();
  const context = await browser.newContext({ viewport: { width: 420, height: 860 } });
  page = await context.newPage();
  const consoleErrors = [];
  page.on("pageerror", (e) => consoleErrors.push(String(e)));

  await check("sign-in screen loads", async () => {
    await page.goto(WEB);
    await text("A feed that moves your projects forward").waitFor();
  });

  await check("sign up needs terms and a long password", async () => {
    await button("Create an account").click();
    await field("Email").fill(email);
    await field("Password").fill("short");
    await role("checkbox").click();
    await button("Create account").click();
    await text("at least 8 characters").waitFor();
    await field("Password").fill(password);
    await button("Create account").click();
    await text("Welcome to GoodScroll").waitFor();
  });

  await check("bad Anthropic key is rejected", async () => {
    await button("Set up").click();
    await role("checkbox").click();
    await field("Anthropic API key").fill("bad-key");
    await button("Check key and save").click();
    await text("Anthropic rejected your API key").waitFor();
  });

  await check("good key and consent saved", async () => {
    await field("Anthropic API key").fill("sk-ant-e2e-key");
    await button("Check key and save").click();
    await text("Pick topics for Wikipedia cards").waitFor();
  });

  await check("interests chosen", async () => {
    await role("checkbox", "Science").click();
    await field("Something else").fill("Typography");
    await button("Add").click();
    await role("checkbox", "Typography").waitFor();
    await button("Continue").click();
    await text("A project is anything you're making").waitFor();
  });

  await check("first project created, onboarding ends on the feed", async () => {
    await button("Start a project").click();
    await field("Title").fill("Portfolio site");
    await field("What is it?").fill("A site to show my illustration work to studios.");
    await field("End goal (optional)").fill("Live with five case studies");
    await button("Create project").click();
    await role("button", "Refresh feed").waitFor();
    // Fake AI: four questions arrive (live, over server-sent events).
    await text("Question 1 about Portfolio site").waitFor({ timeout: 20000 });
  });

  await check("save a card, then answer the first round", async () => {
    await goToQuestion();
    await button("Save").click();
    await button("Unsave").waitFor();
    for (let i = 0; i < 4; i++) {
      await answerVisibleCard();
      await page.waitForTimeout(400);
    }
    // Round two arrives once the round is answered.
    await text("Question 5 about Portfolio site").waitFor({ timeout: 20000 });
  });

  await check("answer round two, project completes", async () => {
    for (let i = 0; i < 3; i++) {
      await answerVisibleCard();
      await page.waitForTimeout(400);
    }
    await button("Refresh feed").click();
    await text("I know enough about").waitFor({ timeout: 20000 });
  });

  await check("write the document from the completion card", async () => {
    await button("Write it up").click();
    await text("Portfolio site: brief").waitFor({ timeout: 20000 });
    await text("What you told me").waitFor();
    await button("Copy").waitFor();
    await button("Back").click();
  });

  await check("saved tab lists the saved card", async () => {
    await role("tab", "Saved").click();
    await text("Question 1 about Portfolio site").waitFor();
  });

  await check("project detail, note, context and edit", async () => {
    await role("tab", "Projects").click();
    await role("button", "Portfolio site").click();
    await text("Written up").waitFor();
    await button("Add a note").click();
    await field("Note").fill("Studios prefer PDFs.");
    await button("Add note").click();
    await text("Note added").waitFor();
    await button("Context").click();
    await text("Studios prefer PDFs.").waitFor();
    await button("Back").click();
    await button("Edit").click();
    await field("Title").fill("Portfolio website");
    await button("Save changes").click();
    await text("Portfolio website").waitFor();
  });

  await check("ask for more questions reopens the project", async () => {
    await button("Ask for more questions").click();
    await text("Answer 3 cards").waitFor({ timeout: 20000 });
    await button("Answer 3 cards").click();
    await button("Answer").waitFor();
    await button("Back").click();
    await button("Back").click();
  });

  await check("learning project gets an explainer for a gap", async () => {
    await role("tab", "Projects").click();
    await button("New").click();
    await role("checkbox", "Learning something").click();
    await field("Title").fill("Learn Spanish");
    await field("What do you want to learn?").fill("Conversational Spanish for a trip.");
    await button("Create project").click();
    await text("LEARNING").waitFor();
    await button("Answer 4 cards").click({ timeout: 20000 });
    for (let i = 0; i < 4; i++) {
      await answerVisibleCard();
      await page.waitForTimeout(400);
    }
    await button("Back").click();
    await visible(page.getByRole("button", { name: /^Answer \d cards?$/ })).first().click({ timeout: 20000 });
    // Round two: three questions, then an explainer for the gap Claude spotted.
    for (let i = 0; i < 3; i++) {
      await answerVisibleCard();
      await page.waitForTimeout(400);
    }
    await text("WORTH KNOWING").waitFor({ timeout: 20000 });
    await button("Got it").click();
    await button("Back").click();
    await button("Back").click();
  });

  await check("RSS feed added and shown in settings", async () => {
    await role("tab", "Settings").click();
    await button("RSS feeds").click();
    await field("Feed URL").fill("http://not-a-real-host.invalid/feed");
    await button("Add feed").click();
    await role("alert").waitFor();
    await field("Feed URL").fill(`${WEB}/fixtures/feed.xml`);
    await button("Add feed").click();
    await text("E2E Blog").waitFor();
    await button("Back").click();
  });

  await check("feed shows the RSS article", async () => {
    await role("tab", "Feed").click();
    await button("Refresh feed").click();
    for (let i = 0; i < 25; i++) {
      // Wikipedia cards have a Read button too, so check the article is the
      // card in view.
      if (await onScreen(text("Hello from the fixture feed"))) {
        await button("Read").waitFor();
        return;
      }
      const next = button("Next card");
      if (!(await next.isEnabled().catch(() => false))) {
        await page.waitForTimeout(1000); // Feed still loading.
        continue;
      }
      await next.click();
      await page.waitForTimeout(300);
    }
    throw new Error("RSS article never came up");
  });

  await check("swiping moves between cards", async () => {
    const counter = visible(page.getByText(/^\d+ \/ \d+$/)).first();
    const before = await counter.textContent();
    // Neighbouring cards sit just off screen; take the one in view.
    let box = null;
    for (const card of await page.getByTestId("feed-card").all()) {
      const b = await card.boundingBox();
      if (b && b.y >= 0 && b.y < 300) box = b;
    }
    if (!box) throw new Error("No card on screen");
    const x = box.x + box.width / 2;
    const y = box.y + box.height * 0.75;
    await page.mouse.move(x, y);
    await page.mouse.down();
    for (let i = 1; i <= 10; i++) {
      await page.mouse.move(x, y - i * 40);
      await page.waitForTimeout(16);
    }
    await page.mouse.up();
    await page.waitForTimeout(600);
    const after = await counter.textContent();
    if (after === before) throw new Error(`Swipe up didn't move on (still ${before})`);
  });

  await check("change password", async () => {
    await role("tab", "Settings").click();
    await button("Change password").click();
    await field("Current password").fill(password);
    await field("New password").fill(`${password}!`);
    await button("Change password").click();
    await text("Password changed").waitFor();
    await button("Back").click();
  });

  await check("sign out clears the device", async () => {
    page.once("dialog", (d) => d.accept());
    await button("Sign out").click();
    await text("A feed that moves your projects forward").waitFor();
  });

  await check("wrong password is refused, right one signs in", async () => {
    await field("Email").fill(email);
    await field("Password").fill(password);
    await button("Sign in").click();
    await text("Wrong email or password").waitFor();
    await field("Password").fill(`${password}!`);
    await button("Sign in").click();
    await role("tab", "Feed").waitFor();
    // The key went with sign-out, so the feed asks for it again.
    await text("Add your Anthropic key").waitFor();
    await role("tab", "Settings").click();
    page.once("dialog", (d) => d.accept());
    await button("Sign out").click();
  });

  if (API_LOG) {
    await check("forgotten password reset by emailed code", async () => {
      await button("Forgot password?").click();
      await field("Email").fill(email);
      await button("Send code").click();
      await text("a code is on its way").waitFor();
      let code = null;
      for (let i = 0; i < 20 && !code; i++) {
        const log = await readFile(API_LOG, "utf8");
        const matches = [...log.matchAll(/password is (\d{6})/g)];
        code = matches.length ? matches[matches.length - 1][1] : null;
        if (!code) await page.waitForTimeout(250);
      }
      if (!code) throw new Error("No reset code in the API log");
      await field("Code").fill(code);
      await field("New password").fill(password);
      await button("Set new password").click();
      await role("tab", "Feed").waitFor();
    });
  }

  await check("delete account", async () => {
    if (!API_LOG) {
      await field("Email").fill(email);
      await field("Password").fill(`${password}!`);
      await button("Sign in").click();
    }
    await role("tab", "Settings").click();
    await button("Delete account").click();
    await field("Password").fill(API_LOG ? password : `${password}!`);
    await button("Delete my account").click();
    await text("A feed that moves your projects forward").waitFor();
    const r = await fetch(`${API}/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password }),
    });
    if (r.status !== 401) throw new Error(`Deleted account can still sign in (${r.status})`);
  });

  await browser.close();
  if (consoleErrors.length) {
    console.log(`Page errors:\n${consoleErrors.join("\n")}`);
    process.exitCode = 1;
  }
  console.log(`\n${results.filter((r) => r.ok).length}/${results.length} steps passed`);
}

main().catch(() => {
  console.log(`\n${results.filter((r) => r.ok).length}/${results.length} steps passed before the failure`);
  process.exit(1);
});
