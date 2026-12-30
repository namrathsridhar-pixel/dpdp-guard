# 19. Connect an account at GitHub or GitLab

On Scans, Code repository: paste a link to a public repository, or connect an account, choose repositories and their branches, and
scan them. A connected account can be used again without typing anything.

## What is offered

A service is one file in `connectors/` (`github.py`, `gitlab.py`) and one entry in `repositories.SERVICES`.

| Service | Sign in with the browser | Access token | What we tested against |
|---|---|---|---|
| GitHub.com | When our app is registered (`DPDP_GITHUB_CLIENT_ID`) | Yes | A stand-in only |
| GitHub Enterprise Server | When an app is registered there (`server=number` in the same setting) | Yes | A stand-in only |
| GitLab.com and an own GitLab server | The same, with `DPDP_GITLAB_CLIENT_ID` | Yes | A stand-in only |

The stand-in (`tests/unit/code_host.py`) is a small HTTPS server made from the public documentation. It gives real downloads to the
real Git program. It is not GitHub and not GitLab. Bitbucket and Azure DevOps are not built, so the page does not show them.

## Sign in with the browser

The page shows a code. The person opens the page of the service and types it there. Nobody needs a public address for DPDP Guard,
and no secret of ours lies in the program. We ask the service not faster than it allows, and slower when it says so. The address of
that page is built here; an address in the answer of a server is never shown.

The access ends after some hours. It is renewed with a second secret that works once. So there is one lock for each account, and the
new pair is saved before it is used. While a download runs, nothing renews the access, unless less than 30 seconds are left.

## Where the secret goes

- Only to the exact server and port it was entered for, in a header, over an encrypted line with a checked certificate.
- No redirect is followed, neither by us nor by Git. A repository that moved gives "This repository has another address now".
- The server must be on the list of allowed code servers (`/settings/databases`, second part, or `DPDP_CODE_ALLOWED_HOSTS`).
  github.com and gitlab.com are always on it. This list is separate from the list of databases, and it is read before every use.
- It is kept encrypted (`vault.py`), never shown, and in no log, address, command, page or export.

## Who may do what

| | Permission |
|---|---|
| Connect, replace, disconnect | `source.credentials` |
| See the list of an account and choose | `source.manage` |
| Allow a code server | `settings.databases` |

The list shows every repository that the account can read, and the page says so. A finer rule comes with the roles, later.

## What is saved

- Table `connections`: the account, the server, the way, both secrets (encrypted), the end, who made it and when, the state.
- A source keeps `connection` and `branch` in its settings, not in own columns: so they belong to the version of the source, like the
  tables of a database. The branch is kept only when it is not the main branch.
- Without "Owned by our organisation" there is no source, only one scan for each repository. It can run again through the account.
- The same account connected again brings its sources back.
- "Disconnect" deletes both secrets here. Sources stay and say "Connect again". We say that the right at the service itself stays
  until the person takes it away there, and give the link.

## The branch

Exactly the chosen branch is read. When it is gone, or a tag has its name, the scan is "Not started". Scans of two branches are not
compared: other code is not a fix. The result names the branch and the commit.

A branch name can hold the name or the address of a person. Such a name is not saved and not shown, and the result says that it was
hidden. It cannot become a source.

## What is not read

Other repositories inside a repository (Git submodules) and large files kept elsewhere (Git LFS) are not downloaded. The result says
how many other repositories were not read, and the checks that read code do not pass then. This is also so for a local folder.

## Limits

- At most 2,000 repositories of an account are listed, and 1,000 branches of a repository. The page says when there are more.
- At most 20 repositories at a time.
- The list of allowed servers compares names, not addresses.
- A GitHub fine-grained token cannot tell us whether it can also write. For such a token there is no warning.

Sources from before with their own token work as before. New: with a token, a repository that moved is no longer followed.
