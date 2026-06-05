import json
import requests
from datetime import datetime, timezone
from requests.structures import CaseInsensitiveDict

# ─── COLOR PALETTE ────────────────────────────────────────────────────────────
HEADER    = "\033[95m"
OKBLUE    = "\033[94m"
OKCYAN    = "\033[96m"
OKGREEN   = "\033[92m"
WARNING   = "\033[93m"
FAIL      = "\033[91m"
ENDC      = "\033[0m"
BOLD      = "\033[1m"
UNDERLINE = "\033[4m"

# ─── CONFIG ───────────────────────────────────────────────────────────────────
token       = "Token XYZ"
vco_url     = "https://vco301-syd1.velocloud.net/portal/"
enterprise_id = NNN  # <-- update this


# ─── API HELPER ───────────────────────────────────────────────────────────────
def api_call(method, params):
    headers = CaseInsensitiveDict()
    headers["Authorization"] = token
    headers["Content-Type"] = "application/x-www-form-urlencoded"

    data = {
        "id": 0,
        "jsonrpc": "2.0",
        "method": method,
        "params": params,
    }

    try:
        resp = requests.post(vco_url, headers=headers, data=json.dumps(data))
        resp.raise_for_status()
        return resp.json()
    except Exception as e:
        print(f"{FAIL}API error [{method}]: {e}{ENDC}")
        return None


# ─── STEP A: Get all edges for the enterprise ─────────────────────────────────
def get_all_edges(enterprise_id):
    print(f"\n{HEADER}{BOLD}[Step A] Fetching all edges for enterprise {enterprise_id}...{ENDC}")
    result = api_call("enterprise/getEnterpriseEdgeList", {"enterpriseId": enterprise_id})
    if not result or "result" not in result:
        print(f"{FAIL}  Failed to retrieve edge list.{ENDC}")
        return []

    edges = result["result"]
    print(f"{OKGREEN}  Found {len(edges)} edge(s).{ENDC}")
    for edge in edges:
        print(f"{OKCYAN}    Edge ID: {edge['id']}  |  Name: {edge.get('name', 'N/A')}{ENDC}")
    return edges


# ─── HELPER: Check if a certificate is still active ─────────────────────────
def is_cert_active(cert):
    """
    Returns True if the certificate has not yet expired.
    Tries common field names for the expiry date returned by getEdgeCertificates.
    Expected formats: ISO-8601 (e.g. "2024-08-01T00:00:00.000Z") or
                      "YYYY-MM-DD HH:MM:SS" variants.
    """
    expiry_raw = (
        cert.get("expireTime")
        or cert.get("expiresOn")
        or cert.get("notAfter")
        or cert.get("validTo")
    )
    if not expiry_raw:
        # Can't determine expiry — treat as active to be safe
        print(f"{WARNING}      ⚠ No expiry field found in cert {cert.get('id')}; treating as active.{ENDC}")
        return True

    # Normalise: replace space separator with T, strip trailing Z for fromisoformat
    expiry_str = expiry_raw.strip().replace(" ", "T")
    if expiry_str.endswith("Z"):
        expiry_str = expiry_str[:-1] + "+00:00"

    try:
        expiry_dt = datetime.fromisoformat(expiry_str)
        # Make expiry timezone-aware if it isn't already
        if expiry_dt.tzinfo is None:
            expiry_dt = expiry_dt.replace(tzinfo=timezone.utc)
        now = datetime.now(tz=timezone.utc)
        return expiry_dt > now
    except ValueError:
        print(f"{WARNING}      ⚠ Could not parse expiry date '{expiry_raw}' for cert {cert.get('id')}; treating as active.{ENDC}")
        return True


# ─── STEP B: Get certificates for an edge ────────────────────────────────────
def get_edge_certificates(edge_id, enterprise_id):
    result = api_call(
        "edge/getEdgeCertificates",
        {"edgeId": edge_id, "enterpriseId": enterprise_id},
    )
    if not result or "result" not in result:
        print(f"{WARNING}    Could not retrieve certificates for edge {edge_id}.{ENDC}")
        return []
    return result["result"]


# ─── STEP C: Renew a certificate ─────────────────────────────────────────────
def renew_certificate(edge_id, cert_id):
    result = api_call(
        "pki/renewEdgeCertificate",
        {"edgeId": edge_id, "id": cert_id},
    )
    if not result or "result" not in result:
        print(f"{FAIL}      Renewal failed for cert {cert_id} on edge {edge_id}.{ENDC}")
        return None
    return result["result"]


# ─── STEP D: Validate new certificate exists ──────────────────────────────────
def validate_new_certificate(edge_id, enterprise_id, old_cert_id):
    certs = get_edge_certificates(edge_id, enterprise_id)
    new_certs = [c for c in certs if c["id"] != old_cert_id]
    if new_certs:
        for c in new_certs:
            print(f"{OKGREEN}      ✔ New certificate confirmed — ID: {c['id']}{ENDC}")
        return new_certs
    else:
        print(f"{WARNING}      ⚠ No new certificate found yet for edge {edge_id}.{ENDC}")
        return []


# ─── STEP E: Revoke old certificate ──────────────────────────────────────────
def revoke_certificate(edge_id, cert_id):
    result = api_call(
        "pki/revokeEdgeCertificate",
        {"edgeId": edge_id, "id": cert_id},
    )
    if not result or "result" not in result:
        print(f"{FAIL}      Revocation failed for cert {cert_id} on edge {edge_id}.{ENDC}")
        return False
    rows = result["result"].get("rows", 0)
    if rows >= 1:
        print(f"{OKGREEN}      ✔ Old certificate {cert_id} revoked successfully.{ENDC}")
        return True
    else:
        print(f"{WARNING}      ⚠ Revocation returned 0 rows for cert {cert_id}.{ENDC}")
        return False


# ─── MAIN: Renew all certificates for all edges ───────────────────────────────
def renew_all_edge_certificates(enterprise_id):
    print(f"\n{BOLD}{UNDERLINE}Force Edge Certificate Renewal{ENDC}")
    print(f"{BOLD}Enterprise ID: {enterprise_id}{ENDC}")
    print("=" * 60)

    # Step A — get all edges
    edges = get_all_edges(enterprise_id)
    if not edges:
        print(f"{FAIL}No edges found. Exiting.{ENDC}")
        return

    summary = []

    for edge in edges:
        edge_id   = edge["id"]
        edge_name = edge.get("name", "N/A")

        print(f"\n{HEADER}{BOLD}Processing Edge: {edge_name} (ID: {edge_id}){ENDC}")
        print("-" * 50)

        # Step B — get existing certificates
        print(f"{OKBLUE}  [Step B] Fetching certificates...{ENDC}")
        certs = get_edge_certificates(edge_id, enterprise_id)
        if not certs:
            print(f"{WARNING}  No certificates found for this edge. Skipping.{ENDC}")
            summary.append({"edge": edge_name, "edge_id": edge_id, "status": "SKIPPED — no certs"})
            continue

        for cert in certs:
            old_cert_id = cert["id"]
            expiry_display = (
                cert.get("expireTime")
                or cert.get("expiresOn")
                or cert.get("notAfter")
                or cert.get("validTo")
                or "Unknown"
            )

            # ── Skip expired certificates ──────────────────────────────────
            if not is_cert_active(cert):
                print(f"{WARNING}    Certificate ID: {old_cert_id} | Expires: {expiry_display} — EXPIRED, skipping.{ENDC}")
                summary.append({
                    "edge": edge_name, "edge_id": edge_id,
                    "old_cert": old_cert_id, "status": "SKIPPED — already expired"
                })
                continue

            print(f"{OKCYAN}    Certificate ID: {old_cert_id} | Expires: {expiry_display} — ACTIVE, renewing.{ENDC}")

            # Step C — renew
            print(f"{OKBLUE}  [Step C] Renewing certificate {old_cert_id}...{ENDC}")
            renewed = renew_certificate(edge_id, old_cert_id)
            if not renewed:
                summary.append({
                    "edge": edge_name, "edge_id": edge_id,
                    "old_cert": old_cert_id, "status": "FAILED — renewal error"
                })
                continue
            print(f"{OKGREEN}      ✔ Renewal request accepted.{ENDC}")

            # Step D — validate new cert exists
            print(f"{OKBLUE}  [Step D] Validating new certificate...{ENDC}")
            new_certs = validate_new_certificate(edge_id, enterprise_id, old_cert_id)
            if not new_certs:
                summary.append({
                    "edge": edge_name, "edge_id": edge_id,
                    "old_cert": old_cert_id, "status": "WARNING — new cert not confirmed"
                })
                continue

            # Step E — revoke old cert
            print(f"{OKBLUE}  [Step E] Revoking old certificate {old_cert_id}...{ENDC}")
            revoked = revoke_certificate(edge_id, old_cert_id)
            summary.append({
                "edge": edge_name, "edge_id": edge_id,
                "old_cert": old_cert_id,
                "new_cert": new_certs[0]["id"],
                "status": "SUCCESS" if revoked else "WARNING — revocation failed"
            })

    # ── Summary report ─────────────────────────────────────────────────────────
    print(f"\n{'=' * 60}")
    print(f"{BOLD}{UNDERLINE}Summary{ENDC}")
    print(f"{'=' * 60}")
    for s in summary:
        color = OKGREEN if s["status"] == "SUCCESS" else (FAIL if "FAILED" in s["status"] else WARNING)
        print(
            f"{color}  Edge: {s['edge']} (ID: {s['edge_id']}) | "
            f"Old Cert: {s.get('old_cert', 'N/A')} → "
            f"New Cert: {s.get('new_cert', 'N/A')} | "
            f"Status: {s['status']}{ENDC}"
        )
    print()


if __name__ == "__main__":
    renew_all_edge_certificates(enterprise_id)
