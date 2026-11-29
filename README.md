# Wix Contacts Dashboard

A small, runnable example of managing a Wix site's **contacts** (list, add, edit, delete) from your own dashboard, using a **Wix API key** and the [Contacts API v5](https://dev.wix.com/docs/api-reference/crm/members-contacts/contacts/contacts-v5/introduction).

- **No dependencies.** Only the Python standard library — nothing to `pip install`.
- **The API key stays on the server.** The browser page never sees it.
- **One command to run:** `python3 server.py`

![Dashboard screenshot](screenshot.png)
---

## How it works

```
 ┌──────────────┐   /api/contacts    ┌──────────────┐   HTTPS + API key   ┌───────────────┐
 │  Browser     │ ─────────────────▶ │  server.py   │ ──────────────────▶ │  Wix          │
 │  index.html  │ ◀───────────────── │  (your PC)   │ ◀────────────────── │  Contacts API │
 └──────────────┘    JSON            └──────────────┘    JSON             └───────────────┘
```

**Why not call Wix directly from the page?** An API key is a long-lived admin credential. Anything in browser JavaScript can be read with DevTools, so the key is kept in a local `.env` file and only `server.py` uses it. The page talks to `server.py`, and `server.py` talks to Wix.

| Dashboard action | Local route | Wix API call |
|---|---|---|
| Load the list | `GET /api/contacts` | [Query Contacts](https://dev.wix.com/docs/api-reference/crm/members-contacts/contacts/contacts-v5/query-contacts) — `POST /contacts/v5/contacts/query` (follows cursor paging) |
| Add | `POST /api/contacts` | [Create Contact](https://dev.wix.com/docs/api-reference/crm/members-contacts/contacts/contacts-v5/create-contact) — `POST /contacts/v5/contacts` |
| Edit | `PATCH /api/contacts/{id}` | [Update Contact](https://dev.wix.com/docs/api-reference/crm/members-contacts/contacts/contacts-v5/update-contact) — `PATCH /contacts/v5/contacts/{id}` |
| Delete | `DELETE /api/contacts/{id}` | [Delete Contact](https://dev.wix.com/docs/api-reference/crm/members-contacts/contacts/contacts-v5/delete-contact) — `DELETE /contacts/v5/contacts/{id}` |

Every call to Wix sends two headers ([docs](https://dev.wix.com/docs/go-headless/authentication/admin/make-rest-api-calls-with-an-api-key)):

```
Authorization: <API_KEY>
wix-site-id:   <SITE_ID>
```

---

## Setup

### 1. Requirements
- Python 3.8 or newer. Check by running `python3 --version` in a terminal (on Windows: `python --version`).
- A Wix site you own (the site must be in the same Wix account that creates the API key).

### 2. Download the project
On this GitHub page, click **Code → Download ZIP**, then unzip it.
(Or, if you use Git: `git clone https://github.com/tiggererlich-boop/wix-contacts-dashboard.git`)

### 3. Create an API key (least privilege)
1. Open the [API Keys Manager](https://manage.wix.com/account/api-keys) → **Generate API Key**.
2. **Sites:** choose **Specific sites** and add only the site you want to manage.
3. **Permissions:** under **All site permissions → See all**, select only **Wix Contacts & Members**.
   Do **not** select "All account permissions" — this example doesn't need them.
4. Generate the key and copy it.

### 4. Find your site ID
Open the site's dashboard. The ID is the long value in the URL:
`https://manage.wix.com/dashboard/<SITE_ID>/home`

### 5. Add your key and site ID
In the project folder, create a file named **`.env`**. The easiest way is to copy the included template, `.env.example`, and rename the copy to `.env`. Then open it in any text editor and fill in:
```
WIX_API_KEY=your-api-key
WIX_SITE_ID=your-site-id
```
No spaces around `=` and no quotes. Save the file.

> `.env` stays on your computer. It's listed in `.gitignore`, so it's never uploaded to Git.
>
> **Tip (Mac):** files starting with a dot are hidden in Finder. Press **Cmd+Shift+.** to show them.
> Or create the file from the terminal (after step 6b): `cp .env.example .env` then `open -e .env`

### 6. Start the server
**a. Open a terminal**
- Mac: press **Cmd+Space**, type `Terminal` and press Enter.
- Windows: press the **Windows key**, type `cmd` and press Enter.

**b. Go to the project folder.** Type `cd ` (with a space), then drag the `wix-contacts-dashboard` folder into the terminal window — its location is filled in for you. Press Enter.
For example, if the folder is on your Desktop:
```bash
cd ~/Desktop/wix-contacts-dashboard                    # Mac
cd %USERPROFILE%\Desktop\wix-contacts-dashboard        # Windows
```

**c. Run the server:**
```bash
python3 server.py      # Mac
python server.py       # Windows
```
You should see: `Dashboard running at http://localhost:3000`. Keep this window open while you use the dashboard.

### 7. Open the dashboard
In your browser, go to **http://localhost:3000**.

To stop the server, go back to the terminal and press `Ctrl+C`.

---

## Using the dashboard
- **Search** filters the list by name, email, phone or company.
- **+ Add contact** — at least a name, email or phone is required (a Wix rule).
- **Edit** sends only the fields you changed, plus the contact's current `revision`.
- **Delete** asks for confirmation. Deleted contacts go to the Wix **trash bin** and can be restored for 90 days.
- Verify any change in your Wix dashboard under **Customers & Leads → Contacts**.

### Built-in handling of Wix rules
| Situation | What the dashboard does |
|---|---|
| Two people edit the same contact | Wix requires the current `revision`; a stale edit is rejected and you're asked to refresh. |
| Duplicate email or phone on create/edit | Sent with `allowDuplicates: false`; shows "A contact with this email or phone already exists." |
| Contact is a **site member** (e.g. the site owner) | Shown with a badge. Delete is disabled and email can't be edited, because Wix doesn't allow it through this API (members are managed by the Members API). |
| Contact data contains HTML | Escaped before display, so names like `<script>` show as text. |

---

## Troubleshooting
| Problem | Fix |
|---|---|
| `403` / "Wix refused the request" | The key is missing the **Wix Contacts & Members** permission, can't access this site, or `WIX_SITE_ID` is wrong. Note: the key must come from the account that owns the site. |
| "Missing configuration" | `.env` is missing or empty. Copy `.env.example` to `.env`, fill it in, restart the server. |
| "could not verify Wix's SSL certificate" (macOS) | Python from python.org needs its certificates installed once: open `Applications/Python 3.x/` and double-click **Install Certificates.command**. |
| `Address already in use` | Port 3000 is busy. Set `PORT=3001` in `.env` and open http://localhost:3001. |
| `python3: command not found` (Windows) | Use `python server.py`. |

The terminal running `server.py` logs each request and the full Wix error body, which helps when debugging.

---

## Project structure
```
server.py        Local server: serves the page and proxies requests to Wix
static/
  index.html     The dashboard (HTML, CSS and JavaScript in one file)
.env.example     Template for your API key and site ID
.gitignore       Keeps .env out of git
```

## Limitations (it's an example)
- Edits only the main fields: first/last name, email, phone, company. Clearing email/phone isn't supported here.
- Runs locally (`127.0.0.1`). It has no login of its own, so don't expose it to the internet as-is.
- Loads up to 5,000 contacts.

## Going further
- **Adding contacts automatically** from another system (a store checkout, a CRM): reuse the server code, but call [Upsert Contact](https://dev.wix.com/docs/api-reference/crm/members-contacts/contacts/contacts-v5/upsert-contact) instead of Create Contact. It updates the contact if it already exists (matched by email, phone or an external ID) and creates it if it doesn't, so a returning customer won't cause a duplicate error. It uses the same Manage Contacts permission, so the same API key works.
- Building an app for many sites (not just your own)? Use OAuth instead of API keys — [API keys aren't available for third-party apps](https://dev.wix.com/docs/overview/auth-permissions/authentication-methods).
