// Runs once, after Playwright's webServers (API + web) are up: provisions the synthetic staff
// accounts the Studio and safeguarding specs sign in as, exactly as an operator does in production
// (POST /v1/identity/staff with a `system` token). The local API accepts development HS256 tokens
// signed with TALEEM_JWT_DEV_SECRET, which start-api.sh sets to JWT_SECRET.
import { createHmac } from "node:crypto";

import { API_URL, JWT_SECRET, STAFF } from "./support/env";

function b64url(value: string | Buffer): string {
  return Buffer.from(value).toString("base64url");
}

function operatorToken(): string {
  const now = Math.floor(Date.now() / 1000);
  const header = b64url(JSON.stringify({ alg: "HS256", typ: "JWT" }));
  const claims = b64url(
    JSON.stringify({
      sub: "ops-e2e-synthetic",
      role: "system",
      iat: now,
      exp: now + 600,
      iss: "taleem-identity",
      aud: "taleem-core-api",
    }),
  );
  const signature = createHmac("sha256", JWT_SECRET).update(`${header}.${claims}`).digest("base64url");
  return `${header}.${claims}.${signature}`;
}

export default async function globalSetup(): Promise<void> {
  const token = operatorToken();
  for (const account of Object.values(STAFF)) {
    const response = await fetch(`${API_URL}/v1/identity/staff`, {
      method: "POST",
      headers: { authorization: `Bearer ${token}`, "content-type": "application/json" },
      body: JSON.stringify({
        email: account.email,
        passphrase: account.passphrase,
        displayName: account.displayName,
        role: account.role,
      }),
    });
    // 409: already provisioned (a reused server); anything else is a broken harness.
    if (!response.ok && response.status !== 409) {
      throw new Error(`provisioning ${account.role} failed: ${response.status} ${await response.text()}`);
    }
  }
}
