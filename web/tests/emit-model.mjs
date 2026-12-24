// Test helper: the real model.ts, transpiled, over the public projection a learner gets.
import fs from "node:fs";
import path from "node:path";
import ts from "typescript";
import { projectSnapshot } from "../lib/r3/metadata.mjs";
import { publicProjection } from "../lib/r3/publication.mjs";

const WEB = path.resolve(import.meta.dirname, "..");
const json = (p) => JSON.parse(fs.readFileSync(path.join(WEB, p), "utf8"));
let loaded;
export async function model() {
  loaded ??= import("data:text/javascript;base64," + Buffer.from(ts.transpileModule(fs.readFileSync(path.join(WEB, "lib/r3/model.ts"), "utf8"), {
    compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
  }).outputText).toString("base64"));
  return loaded;
}
export async function catalogueModel() {
  const snapshot = projectSnapshot({ data: json("content/hust_r3/data.json"), overlay: json("content/hust_r3/overlay.json"), schema: json("content/hust_r3/schema.json"), audience: "learner" });
  return (await model()).createModel(publicProjection(snapshot, json("publication/PUBLICATION_MANIFEST.json")));
}
