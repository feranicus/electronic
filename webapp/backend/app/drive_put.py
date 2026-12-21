"""drive_put.py - put one file into a Google Drive folder, as the folder's owner.

    docker exec -i colt-web python3 -m app.drive_put --name F --folder ID < file

Used by the CVE watch (deploy/cvewatch/remote.py) to deliver the daily scan2html report to the
operator's "SBOM Herkos" folder. It runs INSIDE colt-web because the Google service account lives
there (GMAIL_SA_B64) and never on the PC or in git.

HOW IT AUTHENTICATES. The same service account that sends mail, with domain-wide delegation,
impersonating the folder's owner (the first address in colt_auth.ADMIN_EMAILS, or DRIVE_OWNER).
That needs ONE console step by a Workspace admin, done once: Admin console -> Security -> Access
and data control -> API controls -> Domain-wide delegation -> the service account's client id ->
add the scope https://www.googleapis.com/auth/drive next to the Gmail scopes already there. Until
then Google answers `unauthorized_client`, and this prints exactly that, with the client id.

SAME NAME, SAME FILE. A report with the same name in the folder is UPDATED, not duplicated, so a
second run on one day replaces the morning's copy instead of adding a twin.
Never prints a token. Exit 0 only when Google confirmed the file.
"""
import argparse
import base64
import json
import os
import sys

SCOPE = "https://www.googleapis.com/auth/drive"
API = "https://www.googleapis.com/drive/v3/files"
UPLOAD = "https://www.googleapis.com/upload/drive/v3/files"


def owner():
    if os.environ.get("DRIVE_OWNER"):
        return os.environ["DRIVE_OWNER"].strip()
    sys.path.insert(0, "/opt")
    try:
        import colt_auth
        return sorted(colt_auth.ADMIN_EMAILS)[0]
    except Exception:
        return ""


def credentials(subject):
    from google.oauth2 import service_account
    from google.auth.transport.requests import Request
    info = json.loads(base64.b64decode(os.environ.get("GMAIL_SA_B64", "")))
    creds = service_account.Credentials.from_service_account_info(info, scopes=[SCOPE], subject=subject)
    creds.refresh(Request())
    return creds, info.get("client_id", "?")


def multipart(meta, data, mime, boundary="herkos_drive_boundary_7f3a"):
    body = (("--%s\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n%s\r\n--%s\r\nContent-Type: %s\r\n\r\n"
             % (boundary, json.dumps(meta), boundary, mime)).encode("utf-8") + data
            + ("\r\n--%s--\r\n" % boundary).encode("utf-8"))
    return body, "multipart/related; boundary=%s" % boundary


def put(name, folder, data, mime="text/html", session=None, creds=None):
    """-> (ok, message). Update the same-named file in the folder, else create it."""
    import requests
    session = session or requests
    h = {"Authorization": "Bearer " + creds.token}
    q = "name = '%s' and '%s' in parents and trashed = false" % (name.replace("'", "\\'"), folder)
    r = session.get(API, headers=h, timeout=30,
                    params={"q": q, "fields": "files(id,name)", "supportsAllDrives": "true",
                            "includeItemsFromAllDrives": "true"})
    if r.status_code != 200:
        return False, "list HTTP %d: %s" % (r.status_code, r.text[:200])
    found = (r.json().get("files") or [])
    if found:
        body, ctype = multipart({"name": name}, data, mime)
        r = session.patch("%s/%s" % (UPLOAD, found[0]["id"]), headers=dict(h, **{"Content-Type": ctype}),
                          params={"uploadType": "multipart", "supportsAllDrives": "true",
                                  "fields": "id,webViewLink"}, data=body, timeout=120)
        verb = "updated"
    else:
        body, ctype = multipart({"name": name, "parents": [folder], "mimeType": mime}, data, mime)
        r = session.post(UPLOAD, headers=dict(h, **{"Content-Type": ctype}),
                         params={"uploadType": "multipart", "supportsAllDrives": "true",
                                 "fields": "id,webViewLink"}, data=body, timeout=120)
        verb = "created"
    if r.status_code not in (200, 201):
        return False, "upload HTTP %d: %s" % (r.status_code, r.text[:200])
    j = r.json()
    return True, "%s %s (%d KB) %s" % (verb, name, len(data) // 1024, j.get("webViewLink", j.get("id", "")))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--folder", required=True)
    ap.add_argument("--mime", default="text/html")
    a = ap.parse_args(argv)
    data = sys.stdin.buffer.read()
    if not data:
        print("drive_put: FAILED empty input")
        return 1
    who = owner()
    if not who:
        print("drive_put: FAILED no folder owner (DRIVE_OWNER unset and colt_auth.ADMIN_EMAILS unreadable)")
        return 1
    try:
        creds, client_id = credentials(who)
    except Exception as e:
        msg = str(e)
        if "unauthorized_client" in msg:
            cid = "?"
            try:
                cid = json.loads(base64.b64decode(os.environ.get("GMAIL_SA_B64", ""))).get("client_id", "?")
            except Exception:
                pass
            print("drive_put: FAILED unauthorized_client - one-time console step: Admin console -> Security -> "
                  "API controls -> Domain-wide delegation -> client id %s -> add scope %s" % (cid, SCOPE))
        else:
            print("drive_put: FAILED auth %s: %s" % (type(e).__name__, msg[:200]))
        return 1
    try:
        ok, msg = put(a.name, a.folder, data, a.mime, creds=creds)
    except Exception as e:
        ok, msg = False, "%s: %s" % (type(e).__name__, e)
    print("drive_put: %s %s" % ("ok" if ok else "FAILED", msg))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
