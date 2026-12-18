# CareerPilot

A tool that takes over the routine of a job search: it collects new vacancies from several boards, filters them against the candidate's criteria, and keeps only the ones worth answering. The candidate's profile and rules live separately, outside the repository.

## What problem it solves

Searching for work by hand is a daily pipeline: check a few boards, open vacancies one by one, compare them against your own criteria (rate, location, format, freshness), and remember where you already applied. There are few decisions in this work and a lot of attention, and attention runs out quickly: vacancies go stale within a day, and checking five boards in sequence eats an hour.

CareerPilot runs this pipeline itself:

1. Collects vacancies from four sources: Upwork, LinkedIn, RemoteOK and We Work Remotely. For boards with bot protection it uses a browser; for the rest, APIs and RSS.
2. Passes them through two filters: hard rules (rate floors, geography, freshness) from configuration files, and a semantic match score against the candidate profile, judged by the agent (Qwen) following the Match rules.
3. Remembers vacancies it has seen, so the same posting does not come back in the next run.
4. Writes a report with the matching vacancies and sends a summary to Telegram.

Everything runs on a schedule. If a board blocks the collector or a match score never lands, the run records it: the vacancy gets Pending status, and the person gets a notification instead of silence.

Rules and thresholds live in configuration files, not in code and not in someone's head: change the minimum rate or the freshness window and the next run follows the new rules. Personal data (profile, CV, contacts) never enters the repository in any form.

## Job sources

| Source | Method | Notes |
|---|---|---|
| Upwork | Opera CDP (logged-in session, through VPN) | client fields, budget, proposals tier; Fresh <2h |
| LinkedIn | Opera CDP (guest API, direct) | guest markup; единый гейт: Posted Date |
| RemoteOK | JSON API | location from feed |
| We Work Remotely | RSS | location from `<region>` |

## Pipeline

```
fetch (4 sources)
  → per-source fault tolerance: one retry per source, then skip it (error=1
    in the summary) and continue with the next source — no single service
    can abort the run
  → CF-guard (Cloudflare/bot-challenge/soft-block: notification + 2 retries within 5 min)
  → dedup (dead_urls.json)
  → hard filters (rules from Obsidian Config/Filters/*.md, parsed at runtime)
  → Match: the agent (Qwen) scores candidates against Config/MATCH_FILTER.md
    (weights and threshold from that file; recording via filtering.cli score)
  → statuses Pass / Skip / Pending
  → report Jobs/YYYY-MM-DD.md (Pass only, Match 70-100%, one file per date)
  → Telegram summary (notify)
```

Filtering rules are single-source-of-truth Obsidian MD files; Python holds no duplicate thresholds. Unknown does not mean passed: missing data becomes Pending, the queue lives in `Config/pending.json`, and retry goes through `python -m filtering.cli retry`.

## Structure (uv workspace)

```
CareerPilot/
├── pyproject.toml              ← workspace (shared .venv)
├── scripts/
│   ├── run_e2e.py              ← E2E orchestrator: fetch and report phases
│   ├── careerpilot.sh          ← unified MCP start/stop/status (:8933)
│   └── lifecycle.sh            ← lifecycle components: opera, cron
├── packages/
│   ├── shared-browser/         ← shared CDP client (Opera) + cloudflare guard
│   ├── dedup/                  ← URL deduplication (dead_urls.json)
│   ├── filtering/              ← multi-level filtering (MD hard filters + agent-scored Match)
│   ├── adapter-upwork/         ← Upwork adapter (search, details, RemoteOK/WWR)
│   ├── adapter-linkedin/       ← LinkedIn adapter (guest API)
│   ├── careerpilot-mcp/        ← unified MCP server (:8933, 19 tools)
│   ├── careerpilot-core/       ← fetch/report core (pipeline, stores)
│   ├── store-layer/            ← store layer (atomic writes, locks)
│   ├── reporting/              ← run reports (Jobs/YYYY-MM-DD.md)
│   ├── notify/                 ← Telegram notifications
├── IDEA.md                     ← plan, architecture and system status (outside git)
├── SKILLS.md
└── README.md
```

Documentation: `IDEA.md` §9 for the current system state; `SKILLS.md` as the runbook (CF-guard, cron, dataless risks); `IDEA.md` for plan and architecture (outside git).

## Step-by-step launch

### 0. Requirements

- macOS and [uv](https://docs.astral.sh/uv/) (workspace Python manager).
- Opera (the project browser; Chrome is not used) with a profile logged in to Upwork.
- Hermes Agent with Qwen3.6-35B-A3B: the match score is produced by the agent, so no separate local model server is needed.
- Obsidian vault with the `Agent/CareerPilot/Config/` folder: `Filters/*.md`, `MATCH_FILTER.md`, `settings.md`, `prompts/`. The path is overridable via `CAREERPILOT_CONFIG_DIR`.
- Telegram credentials (optional, for notifications): `CAREERPILOT_TG_BOT_TOKEN`, `CAREERPILOT_TG_CHAT_ID` in the environment or in `~/.hermes/.env`.

### 1. Clone and sync dependencies

```bash
git clone https://github.com/233gme/CareerPilot.git
cd CareerPilot
uv sync
```

### 2. Start Opera with CDP port 9222

Auto-recovery: `scripts/ensure_opera.py` checks :9222 and, when the port is
dead, TRIES to launch Opera with `--remote-debugging-port=9222` WITHOUT
terminating already-running processes. The ownership record is created only
when process ownership is proven; if the launch is handed to an existing
single-instance Opera process, ownership is not confirmed and no record is
created — a live CDP endpoint alone does not prove the process belongs to
CareerPilot. The cron run and the fetch phase call it; if CDP is still dead,
the run degrades to RemoteOK + We Work Remotely (no browser) and sends a
Telegram notification instead of aborting. Stopping the browser is done only
by `scripts/lifecycle.sh down opera`, which stops the instance only with a
proven ownership record (otherwise it refuses with a non-zero exit code).

Manual start (fallback):

```bash
"/Applications/Opera.app/Contents/MacOS/Opera" \
  --remote-debugging-port=9222 \
  --user-data-dir="$HOME/Library/Application Support/com.operasoftware.Opera" \
  --no-first-run --no-default-browser-check &
curl -s http://127.0.0.1:9222/json/version   # check: JSON response = ok
```

Upwork opens through Opera VPN, LinkedIn directly (split tunneling in the Opera VPN settings). The Upwork session has to be logged in manually.

### 3. Unified start/stop

`scripts/careerpilot.sh start|stop|status` controls the unified MCP server
only (:8933, 19 tools). External dependencies are managed by the universal
lifecycle orchestrator `scripts/lifecycle.sh {up|down|status} [component...]`
(components: `opera`, `cron`, configuration `scripts/lifecycle.conf`);
`scripts/lifecycle.sh down opera` stops the browser only with a proven
ownership record. Manual two-phase runs (next section) are independent of
these scripts.

### 4. Manual run (two phases)

```bash
# phase 1: fetch → dedup → hard filters; prints candidates for scoring
uv run python scripts/run_e2e.py fetch --limit 5 --query "backend"

# phase 2: the agent scores each candidate against Config/MATCH_FILTER.md
uv run python -m filtering.cli score --url <url> --match <N> [--reason "..."]

# phase 3: report from scores (+ Telegram summary)
uv run python scripts/run_e2e.py report --notify
```

Result: report `Jobs/YYYY-MM-DD.md` in the vault (Pass only, one file per date), skip URLs in `dead_urls.json`, pending in `pending.json`, scores in `Config/scores.json`.

### 5. Tests

```bash
uv run pytest
```

Browser tests skip themselves when Opera CDP :9222 is down, so the suite is green without a live environment.

### 6. Scheduled runs (cron)

Runs are set up as a Hermes cronjob (example schedule: every 90 minutes): CDP check → query rotation from the Query patterns in `settings.md` → `run_e2e.py fetch` → agent scores candidates → `run_e2e.py report --notify` → cover letter drafts for Pass vacancies (`Jobs/<date>/drafts/<HH-MM>/`, write-like-human; sending is done by a person only). Runbook: `SKILLS.md` §11. Management: `cronjob_manage` (list → pause/resume/run).