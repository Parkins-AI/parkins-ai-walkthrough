// An unlisted walkthrough is reachable by id and code, never in the public list.
import { test } from "node:test";
import assert from "node:assert/strict";
import worker from "../src/index.js";

const manifests = {
  "open-trip": { title: "Open", description: "d", panels: [{}] },
  "hidden-book": { title: "Hidden", description: "d", panels: [{}], unlisted: true, entry_code: "XYZ" },
};
const bucket = {
  list: async () => ({ delimitedPrefixes: Object.keys(manifests).map((id) => `walkthroughs/${id}/`) }),
  get: async (key) => {
    const id = key.split("/")[1];
    return key.endsWith("manifest.json") && manifests[id] ? { text: async () => JSON.stringify(manifests[id]) } : null;
  },
};

test("the list leaves out an unlisted walkthrough", async () => {
  const res = await worker.fetch(new Request("https://walkthrough.parkins.ai/api/walkthroughs"), { WALKTHROUGHS: bucket });
  const ids = (await res.json()).map((w) => w.id);
  assert.deepEqual(ids, ["open-trip"]);
});

test("an unlisted walkthrough still opens with its code", async () => {
  const res = await worker.fetch(new Request("https://walkthrough.parkins.ai/api/walkthroughs/hidden-book?code=XYZ"), { WALKTHROUGHS: bucket });
  assert.equal(res.status, 200);
});
