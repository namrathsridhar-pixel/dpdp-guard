# Let other people test it

This puts one test copy of DPDP Guard on the internet, behind a password. It is for trying the product with **made-up data**. It is not
a set-up for real customer data: for that, install it inside your own network and use your company's sign-in (see the README).

## Before you start

- **Everybody with the password shares one account.** Each tester sees the saved sources, scans and answers of the others.
- **Real personal data must never go in.** Give testers [made-up-customers.csv](examples/made-up-customers.csv). Every person in it is
  invented.
- **Testers may scan only websites and repositories that belong to them**, or that they have permission to scan.
- Never set `DPDP_DEMO_SITE` or `DPDP_ALLOW_PRIVATE` on a copy that is on the internet. They open files and addresses of the server.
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
docker run -d --name dpdp-guard --restart unless-stopped --shm-size 1g -p 127.0.0.1:8000:8000 -v dpdp-data:/data -e DPDP_PASSWORD -e DPDP_VIEW=guided dpdp-guard
```

Then ask your IT team to put it behind an address with **https**. Never give people a plain `http://` address: the password would travel
readable.

## What to send to testers

> Please test DPDP Guard for 15 minutes. Address: … User name: your first name. Password: I send it separately.
>
> Please use only made-up data. Everybody who tests can see what you enter.
>
> 1. Choose **Files** and upload the file made-up-customers.csv. Do you understand the result?
> 2. Open **Fix**, choose **Scan something of ours** and enter a website that belongs to you. (Or start a scan and tick **Owned by our
>    organisation** under **More options**.) Is something wrong in the result?
> 3. Open **Fix** again. Do you understand the first problem and what to do?
> 4. Open **Prove** and answer five questions.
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
