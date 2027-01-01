# Let other people test it

This puts one test copy of DPDP Guard on the internet, behind a password. It is for trying the product with **made-up data**. It is not
a set-up for real customer data: for that, install it inside your own network and use your company's sign-in (see the README).

## Before you start

- **Everybody with the password shares one account.** Each tester sees the saved sources, scans and answers of the others.
- **Real personal data must never go in.** Give testers [made-up-customers.csv](examples/made-up-customers.csv). Every person in it is
  invented.
- **Testers may scan only websites and repositories that belong to them**, or that they have permission to scan.
- Never set `DPDP_ALLOW_PRIVATE` on a copy that is on the internet: scans could then reach addresses inside the server's network.
  `DPDP_DEMO_SITE` is not needed either. The two demo databases are there without it.
- Ask your company first if the code or the name belongs to it.

## Way 1: Render (no server to look after)

The file `render.yaml` holds the whole set-up. The `standard` plan has 2 GB of memory, which the browser for website scans needs. Look at
the current price on Render's page before you confirm. You can delete the service when the test is over.

1. Sign in at render.com with your GitHub account.
2. Choose **New**, then **Blueprint**, and select the `dpdp-guard` repository.
3. Render asks for `DPDP_PASSWORD`. Make a long one with a password manager (20 characters or more).
4. Choose **Apply** and wait until the service is live. The first time takes several minutes.
5. Open the address that Render shows. Any user name works; the password is the one from step 3. Tell testers to type their own first
   name as the user name, so the audit log shows who did what.

## Way 2: a Linux server of your company

It needs Docker, 2 processors and 4 GB of memory, with an Intel or AMD processor (not ARM).

Get the code:

```bash
git clone https://github.com/namrathsridhar-pixel/dpdp-guard && cd dpdp-guard
```

Build it:

```bash
docker build -t dpdp-guard .
```

Choose a password. It is not shown while you type:

```bash
read -rsp "Password: " DPDP_PASSWORD && export DPDP_PASSWORD
```

Start it. It answers only on the server itself:

```bash
docker run -d --name dpdp-guard --restart unless-stopped --shm-size 1g -p 127.0.0.1:8000:8000 -v dpdp-data:/data -e DPDP_PASSWORD dpdp-guard
```

Inside, the app runs as an ordinary user and not as root. The browser that opens websites has walls of its own (a sandbox), and Docker
does not allow them in its usual settings. To switch them on, save the settings that Playwright publishes for this:

```bash
curl -fsSLo seccomp_profile.json https://raw.githubusercontent.com/microsoft/playwright/v1.49.0/utils/docker/seccomp_profile.json
```

and add `--security-opt seccomp=seccomp_profile.json` to the command that starts the app. Without it the app works, and its log says "The
browser runs without its own sandbox".

Then ask your IT team to put it behind an address with **https**. Never give people a plain `http://` address: the password would travel
readable.

Behind such a proxy also set two things. `DPDP_PUBLIC_URL` is the address that people open, for example `https://guard.example.in`.
`FORWARDED_ALLOW_IPS` is the address of the proxy, so that the app believes what the proxy says about https. Never write `*` there when
the app can be reached without the proxy.

## Sign in with GitHub or GitLab

Without this, people connect an account with an access token, and that is enough to start. For the button "Sign in with …" the owner
registers DPDP Guard once at the service and sets the number it gets. This number is not secret. No client secret is needed: do not
make one.

| Setting | What it is |
|---|---|
| `DPDP_GITHUB_CLIENT_ID` | The Client ID of a GitHub App with "Contents: Read-only", with "Enable Device Flow" on and the webhook off |
| `DPDP_GITHUB_APP_SLUG` | The name in the address of that app. It gives people the link to choose more repositories |
| `DPDP_GITLAB_CLIENT_ID` | The Application ID of a GitLab application that is not "Confidential", with `read_api` and `read_repository` |
| `DPDP_CODE_ALLOWED_HOSTS` | Names of your own GitHub or GitLab servers, separated by commas. An Admin or Engineer can also allow one on the page |

For a server of your own, write `name=number`, for example `DPDP_GITLAB_CLIENT_ID=git.example.in=abc123`. Several are separated by
commas. DPDP Guard must reach these addresses with https: `github.com` and `api.github.com`, `gitlab.com`, or your own server.

Keep the file `secret-key` beside the database, or set `DPDP_SECRET_KEY`. Without it, saved passwords and accounts must be entered
again.

## What to send to testers

> Please test DPDP Guard for 15 minutes. Address: … User name: your first name. Password: I send it separately.
>
> Please use only made-up data. Everybody who tests can see what you enter.
>
> 1. Choose **Files** and upload the file made-up-customers.csv. Do you understand the result?
> 2. Open the first problem. Do you understand what is wrong and what should be there instead?
> 3. Scan a website that belongs to you. Is something wrong in the result?
> 4. Open **DPDP questionnaire** and answer a few questions.
>
> Then tell me: What did you not understand? What was wrong? What was missing? Would you use it at work, and for what?

## When the test is over

Delete the service in Render (Settings, at the bottom), or remove it from the server. The second command deletes all scans and answers:

```bash
docker rm -f dpdp-guard
```

```bash
docker volume rm dpdp-data
```
