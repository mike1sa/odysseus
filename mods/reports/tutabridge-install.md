# TutaBridge sidecar — install + Odysseus wiring (2026-12-21)

**Verdict: INSTALLED, READY-FOR-CREDS.** The bridge runs, has working outbound
HTTPS to Tuta, is reachable only inside `odysseus_default`, and the Odysseus
account-creation path is validated against the app's own source. Login, folder
listing and the self-addressed test mail are blocked on real credentials — the
only ones on disk are placeholders.

## What was installed

| Piece | Value |
|---|---|
| Image | `ghcr.io/spartanz51/tutabridge:0.2.0-rc.5` (latest tag was an rc; pinned) |
| Container | `odysseus-tutabridge-1` (`restart: unless-stopped`, `cap_drop: ALL`, `no-new-privileges`) |
| Data volume | `odysseus_tutabridge-data` → `/data` (session in `pass`, GPG key, SQLCipher cache, TLS cert) |
| Bridge listeners | IMAP `1143`, SMTP `1025`, **implicit TLS, self-signed cert with SAN=localhost only**, inside the container only |
| Front | `odysseus-tutabridge-plain-1` (`alpine/socat@sha256:9377a8c0…`) — accepts **plain** IMAP/SMTP on the compose network and re-encrypts to `tutabridge:1143/1025` with `verify=0` |
| Host ports | **none** (`docker port odysseus-tutabridge-1` is empty). Reachable only by containers on `odysseus_default`. No UFW change. |
| Credentials input | `/home/game/intel/secrets/tuta.env` (mode 0600, comments + empty keys), mounted as `env_file` |

### Why the socat front exists
Odysseus verifies mail TLS strictly (`ssl.create_default_context()` in
`/app/routes/email/email_helpers.py:197`, `_PolicyIMAP4_SSL`), and TutaBridge's
certificate is self-signed for `localhost`/`127.0.0.1`
(`crates/bridge/src/tls.rs:generate_self_signed`). Odysseus cannot be given a
new CA without recreating the container (which this task forbids), so the socat
pod presents a plain endpoint on the private Docker bridge network and the
bridge's TLS is terminated on the other side. Plaintext never leaves
`odysseus_default`; no host or tailnet listener is created. This is the
"documented stunnel approach" shape adapted to no-extra-port requirements.

Odysseus *supports* this natively: with `imap_starttls=false` and a port other
than 993 it opens plain `imaplib.IMAP4` (`_open_imap_connection`,
`email_routes.py` comments at the account-test handler), and `smtp_security:
"none"` gives plain `smtplib.SMTP`. Use `tutabridge-plain:1143` / `:1025`,
never `tutabridge:1143`.

## Compose diff

File: `/home/game/intel/odysseus-patches/compose-work/docker-compose.yml`
(this is the live project file per the `odysseus-odysseus-1` labels; the
in-sandbox `/home/game/odysseus` path does not exist). Applied by
`/home/game/intel/scripts/compose_add_tutabridge.py` (idempotent; the live file
is owned by `nobody`, so it rewrites via temp file + rename).

```yaml
  tutabridge:
    image: ghcr.io/spartanz51/tutabridge:0.2.0-rc.5
    restart: unless-stopped
    env_file:
      - /home/game/intel/secrets/tuta.env
    volumes:
      - tutabridge-data:/data
    stop_grace_period: 20s
    security_opt: [no-new-privileges:true]
    cap_drop: [ALL]

  tutabridge-plain:
    image: docker.io/alpine/socat@sha256:9377a8c05fe81402d2f68885eb417d485c02c1456b9ca6b8b60ce09064252908
    restart: unless-stopped
    depends_on: [tutabridge]
    entrypoint: ["/bin/sh", "-c"]
    command: ["socat TCP-LISTEN:1143,fork,reuseaddr OPENSSL:tutabridge:1143,verify=0 & socat TCP-LISTEN:1025,fork,reuseaddr OPENSSL:tutabridge:1025,verify=0 & wait"]
    read_only: true
    security_opt: [no-new-privileges:true]
    cap_drop: [ALL]

volumes:
  tutabridge-data:
```

Started with the existing project name (`-p odysseus`); the composed `odysseus`
service was **not** touched or recreated.

```sh
export DOCKER_HOST=unix:///run/docker.sock
cd /home/game/intel/odysseus-patches/compose-work
docker compose -p odysseus up -d tutabridge tutabridge-plain
```

**Always pass `-p odysseus`.** Without it Compose derives the project name from
the directory (`compose-work`) and creates a duplicate `compose-work-tutabridge`
on a throwaway network. (I hit exactly that once and removed it.)

## Verification done

- `docker compose config --services` → `tutabridge`, `tutabridge-plain` present, file parses.
- Containers running, attached to `odysseus_default` with aliases `tutabridge` / `tutabridge-plain`.
- Egress from the sidecar: `openssl s_client -connect app.tuta.com:443` →
  `CONNECTION ESTABLISHED … Peer certificate: CN = app.tuta.com … Verification: OK`
  (the *new* sidecar has normal NAT egress; the old app-container egress
  problem does not apply).
- Proxy path proven before any account existed: a throwaway `openssl s_server`
  on `tutabridge:1143` answered plaintext `HTTP/1.0 200 ok` when fetched from
  `odysseus-odysseus-1` via `tutabridge-plain:1143`.
- `docker port odysseus-tutabridge-1` → empty (no host exposure).
- Bridge health is **unhealthy/starting by design** until login:
  `Waiting for configuration; run tutabridge init`.

## Status: READY-FOR-CREDS

`/home/game/intel/secrets/tuta.env` exists (0600) with empty keys. The only
other credentials on the box, `/app/data/agent_workspace/tuta-credentials.txt`,
are verbatim placeholders (`your-tuta-address@tuta.com` / `your-password-here`)
and were ignored. No Tuta login has been attempted, so no rate-limit budget was
spent.

**What the user must provide** (one file, exact format):

```sh
install -m 600 /dev/null /home/game/intel/secrets/tuta.env
cat > /home/game/intel/secrets/tuta.env <<'EOF'
TUTA_EMAIL=user@tuta.com
TUTA_PASSWORD=the-account-password
TUTA_TOTP_SECRET=BASE32SECRET   # only if 2FA is on; omit/leave empty otherwise
EOF
```

Then run the single bootstrap script:

```sh
python3 /home/game/intel/scripts/tutabridge_bootstrap.py
```

It: drives `tutabridge init` over a pty (email → password → TOTP generated from
the base32 secret; TOTP implementation verified against the RFC 6238 vector
`94287082`), waits for health, saves the generated **bridge password** to
`/home/game/intel/secrets/tutabridge-bridge-password` (0600, never logged),
creates the Odysseus account via `POST /api/email/accounts` (admin login from
the compose `.env`), then sends one SMTP message **to the same Tuta address**
subject `tuta bridge test` and polls IMAP until it appears. It is idempotent and
will not retry a failed login (4s sleep, single `init`).

Odysseus account it creates: name `Tuta`, owner `admin`, `enabled`, **not
default** (Gmail stays default), `imap_host=tutabridge-plain`, `imap_port=1143`,
`imap_starttls=false`, `smtp_host=tutabridge-plain`, `smtp_port=1025`,
`smtp_security=none`, from/display = the Tuta address.

Manual equivalent if you prefer the UI: Settings → Email → Add account, host
`tutabridge-plain`, ports 1143/1025, **no STARTTLS**, SMTP security **none**,
username = Tuta address, password = output of
`docker exec odysseus-tutabridge-1 tutabridge password`.

## Breakage risk

- **`client_outdated` gating (main risk).** Tuta only accepts clients above a
  moving minimum version. The bridge announces the SDK version it embeds; when
  Tuta bumps the minimum, IMAP/SMTP stop with `Tuta rejects this version` until
  the image is updated (`docker compose -p odysseus pull tutabridge && up -d
  tutabridge`). Pinned tag = manual updates; switch to `:latest` to follow
  releases automatically.
- **Session invalidation.** Password change or 2FA reset ⇒ `Saved session
  rejected`; re-run `init`.
- **RC image.** `0.2.0-rc.5` is the newest published release; no stable tag yet.
- **TLS trust.** Anything that insists on verifying the bridge cert (instead of
  using `tutabridge-plain`) will fail. The cert is regenerated only if
  `/data/config/tutabridge/cert.pem` is lost.
- **Plaintext segment.** IMAP/SMTP credentials + mail bodies cross the
  `odysseus_default` bridge network unencrypted between Odysseus and
  `tutabridge-plain`; only same-network containers can see it.
- **Volume contains the account.** `/data` holds an unpassphrased GPG key plus
  the encrypted session, i.e. full mailbox access. Back it up only while
  stopped, and treat it like the account password.
- **`env_file` is read by Compose only.** The TutaBridge image itself does not
  consume `TUTA_*`; they exist for the bootstrap script. Empty values are
  harmless to the container.

## Rollback

```sh
export DOCKER_HOST=unix:///run/docker.sock
cd /home/game/intel/odysseus-patches/compose-work
docker compose -p odysseus stop tutabridge tutabridge-plain
docker compose -p odysseus rm -f tutabridge tutabridge-plain
# then delete the two service blocks + `tutabridge-data:` volume entry
# (or re-run compose_add_tutabridge.py after reverting the file), and:
docker volume rm odysseus_tutabridge-data   # destroys session + cache
```

Removing the Odysseus account: Settings → Email → delete the `Tuta` row (or
`DELETE /api/email/accounts/{id}`).

## How Odysseus chat uses it

The account shows up as **`Tuta`** in `list_email_accounts`. Chat tools accept
`account: "Tuta"` (or the Tuta address / row id) on `list_emails`,
`search_emails`, `read_email`, `send_email`, `reply_to_email`, `draft_email`,
`move`/`archive`/`delete`, etc. Calls without `account` keep using the default
(Gmail), so Tuta mail is private to Gmail unless the user names the account.

## Artifacts

- `scripts/compose_add_tutabridge.py` — idempotent compose edit
- `scripts/tutabridge_bootstrap.py` — init + bridge-password capture + account creation + smoke test
- `scripts/tutabridge-proxy-test.sh` — socat front check (uses a throwaway s_server)
- `secrets/tuta.env` — credential slot (empty)
- `tutabridge/README.md`, `tutabridge/DOCKER.md` — pinned upstream docs for this version
