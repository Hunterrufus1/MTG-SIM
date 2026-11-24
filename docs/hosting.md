# Hosting on a near-zero budget

Everything runs from `docker-compose.yml` on one machine. No part of the stack needs a paid service.

## The machine

**Oracle Cloud Always Free** gives an Arm VM with up to 4 OCPUs and 24 GB of memory, plus 200 GB of
block storage, at no cost.
- Sign-up needs a card for identity checks, and some regions run out of free Arm capacity, so try
  another region if creation fails.
- Forge is plain Java, so it runs on Arm unchanged. The Python and Node images are multi-arch.

Any other spare machine works the same way.

## Pieces and what they cost

| Piece | Choice | Cost |
| --- | --- | --- |
| Web, API, worker, Postgres, Redis | docker compose on the VM | free |
| HTTPS and a public address | Cloudflare Tunnel (`cloudflared`), no open ports needed | free |
| Domain | a cheap domain, or a free subdomain | about $10/year, or free |
| Email (sign-in links, run finished) | plain SMTP: Brevo free tier (300/day) or a Gmail app password | free |
| Sign in with Google | a Google Cloud OAuth client | free |
| Browser push | Web Push with our own VAPID keys (`mtgsim vapid`) | free |
| Game logs | the VM's disk (`/storage` volume) | free |

## Settings to set in `.env` next to `docker-compose.yml`

```
MTGSIM_WEB_URL=https://your.domain
MTGSIM_COOKIE_SECURE=true
MTGSIM_SMTP_URL=smtp://LOGIN:PASSWORD@smtp-relay.brevo.com:587?starttls=1
MTGSIM_EMAIL_FROM=mtg-sim <you@your.domain>
MTGSIM_GOOGLE_CLIENT_ID=...            # optional; redirect URI is https://your.domain/api/auth/google/callback
MTGSIM_GOOGLE_CLIENT_SECRET=...
MTGSIM_VAPID_PRIVATE_KEY=...           # from `mtgsim vapid`
MTGSIM_VAPID_PUBLIC_KEY=...
MTGSIM_VAPID_SUBJECT=mailto:you@your.domain
MTGSIM_BRIDGES=4                       # engine processes in the worker; ~1.3 GB of memory each
MTGSIM_DEEP_RUNS_PER_DAY=2
```

Change the Postgres password in `docker-compose.yml` before exposing anything. The compose file only
binds ports to 127.0.0.1, and the tunnel reaches the web container.

## Capacity

A 4-player game takes about 30 to 45 s of one CPU core, so a 1,000-game run is about 9 to 12
CPU-hours.

On a 4-core free VM with 4 bridges:

| Run size | Time |
| --- | --- |
| 10 games | about 2 minutes |
| 100 games | about 15 to 20 minutes |
| 1,000 games | about 2.5 to 3.5 hours |

So the whole site manages roughly 7 to 10 deep runs a day. The queue runs one run at a time, in
order, and the run page shows each user's place in it. The daily limit (2 deep runs per user) stops one
person filling the queue.

More capacity, still free: run `mtgsim worker` on any other machine that can reach the same Postgres,
Redis and storage, such as a desktop at home over the tunnel. This is the plan's "desktop runner".
