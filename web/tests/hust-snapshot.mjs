// Whether this tree carries the HUST snapshot. A Submission Candidate built without it (its
// publication is still pending; scripts/release/make-submission.ps1) skips the tests that read it.
import fs from "node:fs";
import path from "node:path";

const WEB = path.resolve(import.meta.dirname, "..");
export const HUST_SKIP = fs.existsSync(path.join(WEB, "content/hust_r3/data.json")) && fs.existsSync(path.join(WEB, "publication/PUBLICATION_MANIFEST.json"))
  ? false
  : "the HUST snapshot is not in this tree (Submission Candidate without the pending snapshot)";
