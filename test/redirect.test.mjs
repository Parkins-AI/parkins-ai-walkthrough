// The walkthrough Worker's redirect into Gallery: only where GALLERY_REDIRECT is set; /api untouched.
import { test } from "node:test";
import assert from "node:assert/strict";
import worker, { galleryRedirect } from "../src/index.js";

const BASE = "https://beta.gallery.parkins.ai";
const req = (path, method = "GET") => new Request(`https://beta.walkthrough.parkins.ai${path}`, { method });
const to = (path, env = { GALLERY_REDIRECT: BASE }, method = "GET") => galleryRedirect(env, req(path, method), new URL(req(path).url));

test("a walkthrough link goes to Gallery's section, keeping its entry code", () => {
  assert.equal(to("/munich-2026?code=MUNICH"), `${BASE}/walkthroughs/munich-2026?code=MUNICH`);
  assert.equal(to("/munich-2026/"), `${BASE}/walkthroughs/munich-2026`);
  assert.equal(to("/"), `${BASE}/walkthroughs`);
});

test("not configured (production), /api, the static files and non-pages are left alone", () => {
  assert.equal(to("/munich-2026", {}), null);
  assert.equal(to("/api/walkthroughs"), null);
  assert.equal(to("/api/walkthroughs/x/cover"), null);
  assert.equal(to("/sw.js"), null);
  assert.equal(to("/manifest.json"), null);
  assert.equal(to("/a/b"), null);
  assert.equal(to("/munich-2026", { GALLERY_REDIRECT: BASE }, "POST"), null);
});

test("the Worker answers a page link with a 302 and serves /api as before", async () => {
  const res = await worker.fetch(req("/trip-open?code=X"), { GALLERY_REDIRECT: BASE });
  assert.equal(res.status, 302);
  assert.equal(res.headers.get("Location"), `${BASE}/walkthroughs/trip-open?code=X`);
  const api = await worker.fetch(req("/api/walkthroughs/nope"), { GALLERY_REDIRECT: BASE, WALKTHROUGHS: { get: async () => null } });
  assert.equal(api.status, 404);
});
