# Deploying on Oracle Cloud Always Free (Ampere A1)

This puts Vaani on Oracle's free ARM server in an Indian region, with HTTPS, in about 30 minutes. It runs
in **simulation mode**: no provider keys, no real calls, no running cost beyond the free server.

> Free-tier terms change. In 2026 several sources report the Always Free ARM allowance as **2 OCPU / 12 GB**
> (it was 4 OCPU / 24 GB). Vaani needs about 2–4 GB RAM, so either is enough. Check the limits shown in your
> own console.

## 1. Create the account

1. Sign up at <https://cloud.oracle.com>. A card is needed for identity verification.
2. **Home region:** choose **India South (Hyderabad)**. Mumbai is reported to often return "Out of capacity"
   for free ARM servers. You cannot change the home region later, and Always Free servers only run there.

## 2. Create the server

Compute → Instances → **Create instance**:

| Setting | Value |
| --- | --- |
| Image | **Canonical Ubuntu 24.04** (the aarch64 build is picked automatically for Ampere) |
| Shape | **Ampere → VM.Standard.A1.Flex**, 2 OCPU, 12 GB memory (or whatever your Always Free limit allows) |
| Networking | create a new VCN with a **public subnet**, and **assign a public IPv4 address** |
| SSH keys | "Generate a key pair for me" and **download the private key** (you need it to log in) |
| Boot volume | 100 GB (Always Free includes 200 GB of block storage in total) |

If creation fails with **"Out of capacity"**, try another availability domain in the same region, or retry
later. Capacity frees up during the day.

## 3. Open ports 80 and 443

Networking → Virtual cloud networks → your VCN → its subnet's **Security List** → **Add Ingress Rules**,
two rules:

- Source `0.0.0.0/0`, TCP, destination port `80`
- Source `0.0.0.0/0`, TCP, destination port `443`

(The setup script also opens these ports in the server's own firewall, which Oracle's Ubuntu images close
by default.)

## 4. A domain name (needed for HTTPS and for Exotel)

Any domain or subdomain works. Point its **A record** at the server's public IP. A free option is a
DuckDNS subdomain (e.g. `winfin-vaani.duckdns.org`). Wait until `ping your-domain` shows the server's IP.

You can skip this and use plain HTTP on the IP address for a first look. Browser microphone access
(browser voice) and Exotel streaming both require HTTPS, though.

## 5. Install Vaani

From your computer (use the key you downloaded):

```bash
chmod 600 ~/Downloads/ssh-key-*.key
ssh -i ~/Downloads/ssh-key-*.key ubuntu@<server-public-ip>
```

On the server:

```bash
git clone https://github.com/kaushik-i-b/winfin-vaani.git
cd winfin-vaani
git checkout feature/winfin-vaani-mvp      # until the pull request is merged into main
sudo DOMAIN=winfin-vaani.duckdns.org EMAIL=you@example.com ./scripts/deploy_server.sh
```

Without a domain: `sudo ./scripts/deploy_server.sh`, then open `http://<server-public-ip>/`.

The script:

1. installs Docker,
2. opens the firewall,
3. creates `.env` with newly generated secrets (only if no `.env` exists),
4. builds and starts the stack,
5. with `DOMAIN`, gets a Let's Encrypt certificate.

The first build takes roughly 5–15 minutes on the ARM server.

**Save the demo password the script prints.** Sign in at `https://<your-domain>` as `admin@winfin.demo`
with that password. It is also stored as `DEMO_PASSWORD` in `~/winfin-vaani/.env`, readable only by you.

## 6. Day-to-day

| Task | Command (in `~/winfin-vaani`) |
| --- | --- |
| Update to the latest code | `git pull && sudo ./scripts/deploy_server.sh` (keeps `.env`) |
| Status | `docker compose ps` and `curl -s localhost:8080/api/health` (`localhost/` without a domain) |
| Logs | `docker compose logs -f api` |
| Restart | `docker compose restart` |
| Backup the database | `docker compose exec -T postgres pg_dump -U winfin winfin_vaani \| gzip > vaani-$(date +%F).sql.gz` |
| Stop everything | `docker compose down` (add `-v` only if you want to delete the database) |

The containers restart automatically after a reboot. The certificate renews automatically (certbot's timer).

## 7. Going beyond simulation

Real calls stay off until you choose otherwise. Edit `.env`, then run `docker compose up -d`:

1. Add provider keys: `SARVAM_API_KEY` (speech), `OPENAI_API_KEY` or `GEMINI_API_KEY` (LLM).
   See [SARVAM_SETUP.md](SARVAM_SETUP.md) and [PROVIDERS.md](PROVIDERS.md).
2. For phone calls: the `EXOTEL_*` settings, `ALLOWED_TEST_NUMBERS`, then `ENABLE_REAL_CALLS=true`.
   See [EXOTEL_SETUP.md](EXOTEL_SETUP.md). Work through its checklist and [COMPLIANCE.md](COMPLIANCE.md) first.

## Notes

- Oracle may reclaim Always Free servers it considers idle. Reports say upgrading the account to Pay As You
  Go (Always Free resources stay free) avoids this. Check Oracle's current policy.
- The server runs a single API process, which is right for this MVP (see ROADMAP item 5 on scaling).
- The CI pipeline runs `scripts/deploy_server.sh` on an ARM (arm64) Ubuntu runner on every push, so the ARM
  build is tested continuously.
