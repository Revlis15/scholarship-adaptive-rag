// Runs in the web image as sl-web-run (Cloud Run Job). Same mechanism as lib/server/gcp-id-token.mjs:
// ID token from the metadata server, sent in X-Serverless-Authorization next to an app Authorization
// header. Prints status codes and token claims only (audience, email, expiry); never the token.
(async () => {
  const aud = "https://scholarlens-api-799956999127.asia-southeast1.run.app";
  const meta = await fetch(
    "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/identity?audience=" +
      encodeURIComponent(aud) + "&format=full",
    { headers: { "Metadata-Flavor": "Google" } },
  );
  const token = (await meta.text()).trim();
  const claims = JSON.parse(Buffer.from(token.split(".")[1] || "", "base64url").toString("utf8") || "{}");
  const withToken = await fetch(aud + "/ready", {
    headers: { "X-Serverless-Authorization": "Bearer " + token, Authorization: "Bearer app-assertion-placeholder" },
  });
  const body = await withToken.text();
  const without = await fetch(aud + "/ready");
  const wrongAudience = await fetch(aud + "/ready", { headers: { "X-Serverless-Authorization": "Bearer " + token.slice(0, -4) + "AAAA" } });
  console.log(JSON.stringify({
    severity: "INFO", message: "s2s check", metadata_status: meta.status,
    token_claims: { aud: claims.aud, email: claims.email, ttl_s: claims.exp - Math.floor(Date.now() / 1000) },
    with_token: withToken.status, body, without_token: without.status, tampered_token: wrongAudience.status,
  }));
})();
