"""
Wix Contacts Dashboard - a small local server.

What it does:
  1. Serves the dashboard page (static/index.html) to your browser.
  2. Receives requests from that page (list / add / edit / delete contacts)
     and forwards them to the Wix Contacts API (v5), adding the API key.

Why a server at all?
  The Wix API key is a secret with admin-level access to your site.
  If it lived in the browser page, anyone could read it with DevTools.
  Here it stays on the server side, loaded from the .env file.

Uses only the Python standard library - nothing to install.
Run:  python3 server.py   then open http://localhost:3000
"""

import json
import os
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"


# ---------------------------------------------------------------------------
# Configuration (.env)
# ---------------------------------------------------------------------------

def load_env_file(path):
    """Read KEY=VALUE lines from a .env file into os.environ (no overwrite)."""
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key.strip(), value)


load_env_file(BASE_DIR / ".env")

WIX_API_KEY = os.environ.get("WIX_API_KEY", "").strip()
WIX_SITE_ID = os.environ.get("WIX_SITE_ID", "").strip()
PORT = int(os.environ.get("PORT", "3000"))
# Only overridden in tests (points the server at a mock API).
WIX_API_BASE = os.environ.get("WIX_API_BASE", "https://www.wixapis.com").rstrip("/")

CONTACTS_URL = f"{WIX_API_BASE}/contacts/v5/contacts"


def build_ssl_context():
    """Use certifi's certificates if available (helps on some macOS Python installs)."""
    try:
        import certifi  # optional
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


SSL_CONTEXT = build_ssl_context()


# ---------------------------------------------------------------------------
# Calling the Wix API
# ---------------------------------------------------------------------------

class WixApiError(Exception):
    def __init__(self, status, message, details=None):
        super().__init__(message)
        self.status = status
        self.message = message
        self.details = details or {}


# Friendly explanations for errors a dashboard user is likely to hit.
# Codes come from the Contacts v5 reference "Possible Errors" sections.
FRIENDLY_ERRORS = {
    "DUPLICATE_CONTACT_EXISTS": "A contact with this email or phone already exists.",
    "CANNOT_UPDATE_MEMBER_EMAIL": "This contact is a site member, so its email can't be changed here "
                                  "(it is managed through the Members API).",
    "CANNOT_DELETE_WIX_USERS_MEMBER": "The site owner or a contributor can't be deleted.",
    "CANNOT_DELETE_MEMBER": "This contact is a site member and can't be deleted from here.",
    "UNAUTHORIZED_DELETE_MEMBER": "Deleting a site member's contact isn't allowed.",
    "INSUFFICIENT_CONTACT_DATA": "A contact needs at least a name, an email or a phone number.",
    "CANNOT_DELETE_CONTACT_WITH_BILLING_SUBSCRIPTION": "This contact has an active billing subscription "
                                                       "and can't be deleted.",
}


def explain_error(status, body):
    """Turn a Wix error response into a short, human-readable message."""
    details = body.get("details", {}) if isinstance(body, dict) else {}
    app_code = ""
    if isinstance(details, dict):
        app_code = (details.get("applicationError") or {}).get("code", "")
    if app_code in FRIENDLY_ERRORS:
        return FRIENDLY_ERRORS[app_code]
    if status == 401:
        return "Wix rejected the API key (401). Check WIX_API_KEY in your .env file."
    if status == 403:
        return ("Wix refused the request (403). Check that the API key has the "
                "'Wix Contacts & Members' permission and access to this site, "
                "and that WIX_SITE_ID is correct.")
    if status == 404:
        return "Contact not found (404). It may have been deleted already - try refreshing."
    if status == 409:
        return "Conflict (409): the contact was probably changed elsewhere. Refresh and try again."
    message = body.get("message") if isinstance(body, dict) else ""
    return message or f"Wix returned an error ({status})."


def wix_request(method, url, payload=None):
    """Send one request to Wix with the API key + site ID headers. Returns parsed JSON."""
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("Authorization", WIX_API_KEY)
    request.add_header("wix-site-id", WIX_SITE_ID)
    request.add_header("Content-Type", "application/json")
    request.add_header("Accept", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=20, context=SSL_CONTEXT) as response:
            text = response.read().decode("utf-8")
            return json.loads(text) if text else {}
    except urllib.error.HTTPError as err:
        text = err.read().decode("utf-8", errors="replace")
        try:
            body = json.loads(text) if text else {}
        except json.JSONDecodeError:
            body = {"message": text[:300]}
        log(f"Wix error {err.code} on {method} {url}: {text[:500]}")
        raise WixApiError(err.code, explain_error(err.code, body), body)
    except urllib.error.URLError as err:
        reason = str(err.reason)
        if "CERTIFICATE_VERIFY_FAILED" in reason:
            message = ("Python could not verify Wix's SSL certificate. On macOS, run the "
                       "'Install Certificates.command' file in your Python folder (see README).")
        else:
            message = f"Could not reach Wix: {reason}"
        log(message)
        raise WixApiError(502, message)


def list_all_contacts():
    """Query contacts page by page (max 100 per page) and return them all."""
    contacts, cursor = [], None
    for _ in range(50):  # safety cap: up to 5,000 contacts
        paging = {"limit": 100}
        if cursor:
            paging["cursor"] = cursor
        result = wix_request("POST", f"{CONTACTS_URL}/query", {"query": {"cursorPaging": paging}})
        contacts.extend(result.get("contacts", []))
        meta = result.get("pagingMetadata", {})
        cursor = (meta.get("cursors") or {}).get("next")
        if not meta.get("hasNext") or not cursor:
            break
    return contacts


def build_contact_fields(form):
    """Map the simple form fields from the page to the Wix contact structure.

    Only fields present in `form` are included, so an edit sends only what changed.
    """
    contact = {}
    name = {}
    if "first" in form:
        name["first"] = form["first"].strip()
    if "last" in form:
        name["last"] = form["last"].strip()
    if name:
        contact["name"] = name
    if form.get("email", "").strip():
        contact["email"] = {"email": form["email"].strip()}
    if form.get("phone", "").strip():
        contact["phone"] = {"phone": form["phone"].strip()}
    if "company" in form:
        contact["company"] = {"name": form["company"].strip()}
    return contact


def simplify(contact):
    """Keep only what the dashboard shows, in a flat shape."""
    member = contact.get("memberInfo") or {}
    return {
        "id": contact.get("id"),
        "revision": contact.get("revision"),
        "first": (contact.get("name") or {}).get("first", ""),
        "last": (contact.get("name") or {}).get("last", ""),
        "email": (contact.get("email") or {}).get("email", ""),
        "phone": (contact.get("phone") or {}).get("phone", ""),
        "company": (contact.get("company") or {}).get("name", ""),
        "createdDate": contact.get("createdDate", ""),
        "nickname": (member.get("profileInfo") or {}).get("nickname", ""),
        "isMember": bool(member),
        "role": (member.get("userInfo") or {}).get("role", ""),
    }


# ---------------------------------------------------------------------------
# Local HTTP server (talks to the browser)
# ---------------------------------------------------------------------------

def log(message):
    print(f"[server] {message}", file=sys.stderr, flush=True)


class Handler(BaseHTTPRequestHandler):
    server_version = "WixContactsDashboard/1.0"

    # --- helpers ---------------------------------------------------------
    def send_json(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_error_json(self, status, message):
        self.send_json(status, {"error": message})

    def read_json(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length == 0:
            return {}
        if length > 100_000:
            raise ValueError("Request too large")
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def contact_id_from_path(self):
        parts = self.path.split("?")[0].strip("/").split("/")
        # expected: api / contacts / <id>
        if len(parts) == 3 and parts[0] == "api" and parts[1] == "contacts":
            return urllib.parse.quote(parts[2], safe="-")
        return None

    def log_message(self, fmt, *args):  # quieter default logging
        log(f"{self.command} {self.path.split('?')[0]} -> {args[1] if len(args) > 1 else ''}")

    def check_config(self):
        if not WIX_API_KEY or not WIX_SITE_ID:
            self.send_error_json(500, "Missing configuration: set WIX_API_KEY and WIX_SITE_ID "
                                      "in the .env file, then restart the server.")
            return False
        return True

    def run(self, action):
        """Run an API action and translate errors into JSON responses."""
        if not self.check_config():
            return
        try:
            action()
        except WixApiError as err:
            self.send_error_json(err.status, err.message)
        except (ValueError, json.JSONDecodeError) as err:
            self.send_error_json(400, f"Bad request: {err}")
        except Exception as err:  # unexpected - log it, don't crash the server
            log(f"Unexpected error: {err!r}")
            self.send_error_json(500, "Unexpected server error. See the terminal for details.")

    # --- routes ----------------------------------------------------------
    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            page = (STATIC_DIR / "index.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)
        elif path == "/api/contacts":
            def list_contacts():
                contacts = [simplify(c) for c in list_all_contacts()]
                # Newest first (ISO dates sort correctly as text).
                contacts.sort(key=lambda c: c["createdDate"], reverse=True)
                self.send_json(200, {"contacts": contacts})
            self.run(list_contacts)
        else:
            self.send_error_json(404, "Not found")

    def do_POST(self):
        if self.path.split("?")[0] != "/api/contacts":
            return self.send_error_json(404, "Not found")

        def create():
            form = self.read_json()
            contact = build_contact_fields(form)
            if not contact:
                raise ValueError("Enter at least a name, an email or a phone number.")
            result = wix_request("POST", CONTACTS_URL,
                                 {"contact": contact, "allowDuplicates": False})
            self.send_json(201, {"contact": simplify(result.get("contact", {}))})

        self.run(create)

    def do_PATCH(self):
        contact_id = self.contact_id_from_path()
        if not contact_id:
            return self.send_error_json(404, "Not found")

        def update():
            form = self.read_json()
            revision = str(form.pop("revision", "")).strip()
            if not revision:
                raise ValueError("Missing revision - refresh the list and try again.")
            contact = build_contact_fields(form)
            contact["revision"] = revision  # required by Wix to prevent overwrites
            result = wix_request("PATCH", f"{CONTACTS_URL}/{contact_id}",
                                 {"contact": contact, "allowDuplicates": False})
            self.send_json(200, {"contact": simplify(result.get("contact", {}))})

        self.run(update)

    def do_DELETE(self):
        contact_id = self.contact_id_from_path()
        if not contact_id:
            return self.send_error_json(404, "Not found")

        def delete():
            # Deleted contacts go to Wix's trash bin and can be restored for 90 days.
            wix_request("DELETE", f"{CONTACTS_URL}/{contact_id}")
            self.send_json(200, {"deleted": contact_id})

        self.run(delete)


def main():
    if not WIX_API_KEY or not WIX_SITE_ID:
        log("WARNING: WIX_API_KEY or WIX_SITE_ID is missing. Copy .env.example to .env and fill it in.")
    # 127.0.0.1 = only reachable from this computer, not from the network.
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    log(f"Dashboard running at http://localhost:{PORT}  (press Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        log("Stopped.")


if __name__ == "__main__":
    main()
