# Gmail API Setup Guide

This guide walks you through creating Gmail OAuth credentials so G-Assistant can access your inbox.

---

## Overview

G-Assistant uses **OAuth 2.0** to access Gmail. This means:
- You authorise the app once through Google's own login page
- Google issues a token that is stored locally in `credentials/token.json`
- The app never sees your Google password
- You can revoke access at any time from your Google Account settings

---

## Step 1 — Create a Google Cloud Project

1. Go to [https://console.cloud.google.com](https://console.cloud.google.com)
2. Click **Select a project** (top-left) → **New Project**
3. Give it any name (e.g. `G-Assistant`) and click **Create**
4. Make sure this new project is selected in the top bar

---

## Step 2 — Enable the Gmail API

1. In the left sidebar, go to **APIs & Services** → **Library**
2. Search for **Gmail API**
3. Click on it → click **Enable**

---

## Step 3 — Configure the OAuth Consent Screen

1. Go to **APIs & Services** → **OAuth consent screen**
2. Choose **External** (so you can use your personal Gmail) → click **Create**
3. Fill in the required fields:
   - **App name**: `G-Assistant` (or anything you like)
   - **User support email**: your Gmail address
   - **Developer contact email**: your Gmail address
4. Click **Save and Continue** through the Scopes and Test Users screens (defaults are fine)
5. On the **Test users** screen, click **Add users** and add your own Gmail address
6. Click **Save and Continue** → **Back to Dashboard**

> **Important:** While the app is in "Testing" mode, only the email addresses you add as test users can authorise it. This is fine for personal use.

---

## Step 4 — Create OAuth 2.0 Credentials

1. Go to **APIs & Services** → **Credentials**
2. Click **Create Credentials** → **OAuth client ID**
3. For **Application type**, select **Desktop app**
4. Give it a name (e.g. `G-Assistant Desktop`) → click **Create**
5. A dialog appears — click **Download JSON**
6. This downloads a file named something like `client_secret_....json`

---

## Step 5 — Place the Credentials File

Rename and move the downloaded file:

```
credentials/
└── credentials.json    ← rename to exactly this
```

From the project root:

```bash
# Create the credentials folder if it doesn't exist
mkdir credentials

# Move and rename the downloaded file
mv ~/Downloads/client_secret_*.json credentials/credentials.json
```

> **Never commit this file.** It is already in `.gitignore`.

---

## Step 6 — First Run & Authorisation

Start G-Assistant for the first time:

```bash
python -m app.main
```

A browser window will automatically open to Google's login page. You will see:

1. **Choose an account** — select your Gmail account (the one you added as a test user)
2. **Google hasn't verified this app** — click **Continue** (this is expected for apps in testing mode)
3. **G-Assistant wants access to your Google Account** — review and click **Allow**
4. The browser shows `"The authentication flow has completed"` — you can close it

A `token.json` file is now saved in `credentials/token.json`. Future runs skip this step entirely.

---

## Permissions (OAuth Scope)

G-Assistant requests only:

```
https://www.googleapis.com/auth/gmail.modify
```

This allows:
- Reading emails (inbox, labels, threads, attachments)
- Sending emails and drafts
- Creating and managing labels
- Moving to trash and restoring
- Marking as read/unread, starring

It does **NOT** allow permanent email deletion (that requires a broader scope).

---

## Revoking Access

If you want to disconnect G-Assistant from your Gmail:

1. Go to [https://myaccount.google.com/permissions](https://myaccount.google.com/permissions)
2. Find **G-Assistant** → click **Remove Access**
3. Delete `credentials/token.json` from your local machine

---

## Troubleshooting

### "Access blocked: G-Assistant has not completed the Google verification process"
- This is normal. Click **Advanced** → **Go to G-Assistant (unsafe)** to proceed.
- This warning appears because the app is in Testing mode and hasn't gone through Google's verification (which is only needed for public apps).

### "invalid_scope: Bad Request"
- Your `token.json` was generated with a different scope. Delete `credentials/token.json` and re-run to re-authorise.

### "credentials.json not found"
- Make sure the file is at `credentials/credentials.json` (not the project root, not a different name).

### "Token has been expired or revoked"
- Delete `credentials/token.json` and re-run to get a fresh token.

### Browser doesn't open automatically
- Copy the URL printed in the terminal and paste it into your browser manually.

---

## Token Refresh

The token auto-refreshes silently. You don't need to re-authorise unless:
- You delete `token.json`
- You revoke access from Google's account settings
- The OAuth client credentials change
