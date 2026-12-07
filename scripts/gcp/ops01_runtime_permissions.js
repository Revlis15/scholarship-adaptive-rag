// OPS-01 / B1: runtime permission self-test of the identity a job runs as (run through the job
// scholarlens-synth-functional). It only calls testIamPermissions (Secret Manager, IAM service
// accounts, Cloud Run jobs, Cloud Storage buckets): these return which of the named permissions the
// caller holds and never return a secret payload or an object. The wrapper prepends
// PROJECT, REGION, SECRETS, SAS, JOBS, BUCKETS (names only) and optionally OBJECTS.
(async () => {
  const md = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/";
  const h = { "Metadata-Flavor": "Google" };
  const email = await (await fetch(md + "email", { headers: h })).text();
  const token = (await (await fetch(md + "token", { headers: h })).json()).access_token;
  const auth = { Authorization: `Bearer ${token}`, "Content-Type": "application/json" };
  const test = async (url, permissions) => {
    const r = await fetch(url, { method: "POST", headers: auth, body: JSON.stringify({ permissions }) });
    const j = r.ok ? await r.json() : {};
    return { http: r.status, granted: j.permissions || [] };
  };
  const out = { identity: email, secrets: {}, service_accounts: {}, jobs: {}, buckets: {} };
  for (const s of SECRETS) {
    out.secrets[s] = await test(`https://secretmanager.googleapis.com/v1/projects/${PROJECT}/secrets/${s}:testIamPermissions`,
      ["secretmanager.versions.access", "secretmanager.versions.add", "secretmanager.secrets.setIamPolicy"]);
  }
  for (const sa of SAS) {
    out.service_accounts[sa] = await test(`https://iam.googleapis.com/v1/projects/${PROJECT}/serviceAccounts/${sa}:testIamPermissions`,
      ["iam.serviceAccounts.actAs", "iam.serviceAccounts.getAccessToken", "iam.serviceAccounts.signBlob", "iam.serviceAccountKeys.create"]);
  }
  for (const j of JOBS) {
    out.jobs[j] = await test(`https://run.googleapis.com/v2/projects/${PROJECT}/locations/${REGION}/jobs/${j}:testIamPermissions`,
      ["run.jobs.run", "run.jobs.runWithOverrides", "run.jobs.update"]);
  }
  for (const b of BUCKETS) {
    const q = ["storage.objects.get", "storage.objects.list", "storage.objects.create", "storage.objects.delete"]
      .map((p) => `permissions=${p}`).join("&");
    const r = await fetch(`https://storage.googleapis.com/storage/v1/b/${b}/iam/testPermissions?${q}`, { headers: auth });
    out.buckets[b] = { http: r.status, granted: r.ok ? ((await r.json()).permissions || []) : [] };
  }
  // Optional OBJECTS = [[bucket, name], ...]: object-level test (IAM conditions on resource.name apply).
  if (typeof OBJECTS !== "undefined") {
    out.objects = {};
    // create is a bucket-level permission (the object API answers 400 for it); see the condition check.
    const q = ["storage.objects.get", "storage.objects.update", "storage.objects.delete"].map((p) => `permissions=${p}`).join("&");
    for (const [b, n] of OBJECTS) {
      const r = await fetch(`https://storage.googleapis.com/storage/v1/b/${b}/o/${encodeURIComponent(n)}/iam/testPermissions?${q}`, { headers: auth });
      const j = await r.json().catch(() => ({}));
      out.objects[`${b}/${n}`] = { http: r.status, granted: r.ok ? (j.permissions || []) : [],
        ...(r.ok ? {} : { error: String((j.error && j.error.message) || "").slice(0, 160) }) };
    }
  }
  console.log(JSON.stringify({ severity: "INFO", message: "ops01 runtime permissions", ...out }));
})().catch((e) => { console.log(JSON.stringify({ severity: "ERROR", message: "ops01 runtime permissions", error: String(e && e.name) })); process.exitCode = 1; });
