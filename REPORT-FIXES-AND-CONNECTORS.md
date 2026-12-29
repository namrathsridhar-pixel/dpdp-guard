# Report: fixes and connectors

29 December 2026. Two branches: `fix/after-research` (SPEC 1, pushed) and `feat/connectors` (SPEC 2, starts at the end of the first,
**not pushed**). Nothing is merged and there is no pull request.

## In short

- The six fixes are built. Lost access can no longer look like a repair.
- Databases: four steps, twelve tiles, a test that says each point, a choice of tables, an encrypted line on request.
- Repositories: accounts at GitHub and GitLab, also on a company's own server. Bitbucket and Azure DevOps are not built.
- **No real cloud database and no real GitHub or GitLab account was used.** What was real is in the table below.

## Checks at the end, all on `feat/connectors`

| Check | Result |
|---|---|
| All tests, run once, with the browser tests | 5,521 passed, 0 failed, 39 skipped |
| Benchmark, 731 made-up cases, Quick, Standard and In-depth | 0 false Failed, 0 false Passed, 0 leaks. The same as before this work: 155 of 164 problems found in Standard and In-depth, 94 in Quick |
| Database tests on the two real servers, encryption on | 6 passed |
| The tests that depend on time or on several threads, 20 times | 20 of 20 clean |
| ruff, ruff format, mypy, validate-pack | Clean. 76 rules, 59 duties |

The skipped tests need a database server that was not given to that run, or cannot run as the administrator of this computer (root). Six
of them are the ones that I ran apart on the two real servers. The benchmark ran before the last changes of the page (colours, dates and
one button); the scanner did not change after it. The part "blind" of the accuracy file was not opened.

## SPEC 1: the fixes

| Fix | What was wrong | What it does now | What it cannot do |
|---|---|---|---|
| 1. Lost access | A table that the account could not see any more looked repaired | A gap closes only when every place where it was open was read again. Else it stays "Not checked again" until a person says that the table was deleted on purpose; then it "No longer applies", never fixed. Row rules: that table is only partly read and never passes; what failed stays failed; each table is decided by itself | SQL Server: an account without the right to see the rules only leads to a note. A gap is one check on one source, so the same gap in two tables waits for both |
| 2. Names | The documents named websites and repositories we only tested | Neutral names; a test looks for the old ones | The names stay in the old Git history. Only a private repository hides them |
| 3. Correction and Rule 5 | The correction of 10 December 2025 and the duty for benefits of the State were missing | The correction opens beside the Act and the Rules. New duty L3 with one question that decides whether it applies, and six about the standards | No scan can prove it. "No" to a standard makes the answer check Failed |
| 4. One year | An advice to delete could go against Rule 8(3) | A limit below one year gets a hint. No text advises to delete younger rows | It never fails a check |
| 5. Several uses | Two uses of one type wrote over each other | Each use is its own entry with its own purpose and limit. The import asks, and nothing is chosen beforehand | A scan does not know which row belongs to which use, so it compares with the longest limit and names it |
| 6. Numbers and words | Each case was counted three times, and misses were not named | 731 cases, each counted once, 0 false alarms, 155 of 164 problems found, 9 missed. "As per the DPDP Act and Rules" everywhere | |

More limits of fix 1: checks that compare two tables wait until every table was read. When the time ran out, a limit was reached or a
person stopped the scan, nothing closes. A gap with more than 2,000 places closes only when everything was read again.

## SPEC 2: what was tested against what

| Connector | Tested against | Not tested |
|---|---|---|
| PostgreSQL | **Real server**, version 16, in this work's computer: with encryption, right and wrong certificate, without encryption | |
| MariaDB | **Real server**, version 10.11, the same | |
| MySQL | A stand-in | A real server |
| SQL Server, Oracle, MongoDB | Stand-ins | Real servers |
| Amazon RDS and Aurora, Azure, Google Cloud SQL, Supabase, Neon, MongoDB Atlas | The driver of that kind as above; the hints come from the documentation | Every real cloud service |
| GitHub.com, GitHub Enterprise Server | A stand-in, a small HTTPS server on the same computer. The real Git program downloaded from it | The real service |
| GitLab.com, own GitLab server | The same stand-in with the answers of GitLab | The real service |

### Official pages read before building

Where the site itself could not be reached from here, I read the same text in the public repository of the company.

- GitHub: [user access token and device flow](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-a-user-access-token-for-a-github-app),
  [refreshing user access tokens](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/refreshing-user-access-tokens),
  rate limits, pagination, and the description of the REST API.
- GitLab: [OAuth 2.0 API](https://docs.gitlab.com/api/oauth2/), [access token scopes](https://docs.gitlab.com/security/tokens/access_token_scopes/),
  REST API, projects, branches, personal access tokens.
- Amazon: [server name and port](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/CHAP_CommonTasks.Connect.EndpointAndPort.html),
  [encryption](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/UsingWithRDS.SSL.html). Google:
  [Cloud SQL encryption](https://docs.cloud.google.com/sql/docs/postgres/configure-ssl-instance).
- Azure: [PostgreSQL](https://learn.microsoft.com/en-us/azure/postgresql/security/security-tls),
  [SQL connections](https://learn.microsoft.com/en-us/azure/azure-sql/database/connectivity-architecture?view=azuresql).
- Supabase: [encryption](https://supabase.com/docs/guides/platform/ssl-enforcement),
  [connecting](https://supabase.com/docs/guides/database/connecting-to-postgres). Neon:
  [connect securely](https://neon.com/docs/connect/connect-securely).
- MongoDB Atlas: [security](https://www.mongodb.com/docs/atlas/reference/faq/security/). A second page
  ([connecting](https://www.mongodb.com/docs/atlas/driver-connection/)) is named in the program, but I did not open it.
- Oracle: [what the driver can do](https://python-oracledb.readthedocs.io/en/latest/user_guide/appendix_b.html).
- Row rules: Microsoft on [security policies](https://learn.microsoft.com/en-us/sql/relational-databases/system-catalog-views/sys-security-policies-transact-sql?view=sql-server-ver17)
  and [row level security](https://learn.microsoft.com/en-us/sql/relational-databases/security/row-level-security?view=sql-server-ver17);
  Oracle on [ALL_POLICIES](https://docs.oracle.com/en/database/oracle/oracle-database/19/refrn/ALL_POLICIES.html).

### Points that the spec could not confirm

- GitLab: `read_repository` is enough to download over HTTPS, says the documentation. Not tried on the real service.
- GitLab: the page about the sign-in with a code does not say whether renewing needs one more field (`redirect_uri`). We leave it out. If
  GitLab refuses it, the account says "Connect again" after about two hours; an access token does not have this risk.
- Bitbucket and Azure DevOps: not looked at, because they are not built.

### Where I left the spec, and why

- `connection` and `branch` are in the settings of a source, not in own columns. So they belong to the version of the source.
- The certificate choice for Oracle is not offered: we could not prove encryption with our driver.
- A branch name that looks like a person's name or address is not saved and not shown. The result says that it was hidden. Such a
  branch can be scanned once, not saved as a source.
- A repository with other repositories inside does not pass the checks that read code. The spec asked only for "Not read".
- A repository that moved: with a token we follow nobody, so the scan does not start and says so. Before, it was followed.
- "Paste a link" works for GitHub and GitLab only, like the accounts.

### What it cannot do

- The lists of allowed servers compare names, not addresses. Who controls the name of an allowed server can point it elsewhere.
- The list of an account shows every repository that the account can read, to every Admin and Engineer. The page says so.
- At most 2,000 repositories, 1,000 branches of one repository, 20 repositories at a time.
- A fine-grained GitHub token does not say whether it can also write. For it there is no warning.
- A database checked once, without saving it, cannot be scanned again: its password is never kept.

## Tests that changed

SPEC 1 changed the expected values in nine old test files, each because the rule itself changed: test_other_answers (58 to 59 duties),
test_sample_app_scan, test_scenarios_and_detection, test_declarations_trust, test_owned_or_external, test_sharing,
test_finding_four_parts, test_classification, test_points. **SPEC 2 changed no old test.** No test was skipped or deleted.

PyMySQL must be 1.2 or newer now. Older versions went on without encryption and did not say so.

## For the owner, before release (not done)

- [ ] GitHub: register the app, set `DPDP_GITHUB_CLIENT_ID`, sign in, scan one private repository
- [ ] GitHub: the same with a fine-grained token
- [ ] GitLab: one real token and one private project; scan it, and scan it again after more than two hours when you signed in with a code
- [ ] One real cloud database with made-up data
- [ ] Open a copy of your own old database file with this version
- [ ] Decide about Bitbucket and Azure DevOps
- [ ] Make the repository private: the old history still holds the names of fix 2

Type tokens and passwords only into the page of DPDP Guard, never into a chat.
