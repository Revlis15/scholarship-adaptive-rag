// OPS-01 / B1: liveness probe of the serving web revision from inside the job
// scholarlens-synth-functional (ID token of the job's identity, audience = service URL).
// GET /api/health and / only: no chat, no token budget. The wrapper prepends BASE.
(async () => {
  const md = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/";
  const h = { "Metadata-Flavor": "Google" };
  const token = await (await fetch(`${md}identity?audience=${encodeURIComponent(BASE)}`, { headers: h })).text();
  for (const path of ["/api/health", "/"]) {
    const r = await fetch(BASE + path, { headers: { Authorization: `Bearer ${token}` }, redirect: "manual" });
    const body = await r.text();
    console.log(JSON.stringify({ severity: "INFO", message: "ops01 web probe", path, status: r.status,
      body: path === "/api/health" ? body.slice(0, 200) : body.length }));
  }
})().catch((e) => { console.log(JSON.stringify({ severity: "ERROR", message: "ops01 web probe", error: String(e && e.name) })); process.exitCode = 1; });
