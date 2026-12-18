# ERA V5 Lab tracker

One HTML page that shows how every team in the ERA V5 lab is moving: a status for each team, weekly
activity, PRs with links, planned tasks, who depends on whom, a runbook for building a small model with
agents, and short learning notes.

Two more pages come from the same repo, for people who want the whole picture rather than the status:

| Page | Script | What it shows |
|---|---|---|
| `out/index.html` | `build.py` | Status of every team: activity, PRs, tasks, dependencies, runbook |
| `out/teams.html` | `team_diagrams.py` | **One diagram per team** (what it does, step by step, with links to the code), and an overview that joins all 12 |
| `out/flow.html` | `flow_map.py` | The build from data to release as one map: every part of the code, and the handovers between teams with the PRs that carry them |

The page is built on your own machine from three things: your clone of
[theschoolofai/era-v5-lab](https://github.com/theschoolofai/era-v5-lab), the lab's PRs on GitHub, and two
YAML files in this repo. Nothing is uploaded anywhere. The generated page holds GitHub logins, so it stays
in `out/` and is never committed.

## Get access

This repo is private. Ask the owner to add your GitHub account as a collaborator
(**Settings → Collaborators → Add people**), then accept the invite from your email or
https://github.com/notifications.

## Set up (once)

You need git, Python 3.8 or newer, and a clone of the lab repo. Put the two folders side by side:

```bash
cd ~/workspace                                    # any folder
git clone https://github.com/theschoolofai/era-v5-lab.git     # skip if you already have it
git clone https://github.com/sureshmantha/era-v5-lab-tracker.git
cd era-v5-lab-tracker
python3 -m pip install -r requirements.txt        # PyYAML only
```

Your lab clone can be a fork with any remote names: the tracker fetches the lab by its URL into its own refs
(`refs/remotes/tracker/*`) and does not touch your branches or remotes.

## Run

```bash
python3 build.py --my-team 07        # use your team number; it is starred on the page
open out/index.html                  # macOS; on Linux: xdg-open out/index.html; on Windows: start out\index.html
```

The first run fetches every PR head, which takes a minute. Later runs take about 15 seconds.

If the lab clone is not next to this folder, tell the tracker where it is:

```bash
python3 build.py --repo /path/to/era-v5-lab
export ERA_LAB_REPO=/path/to/era-v5-lab    # or set it once in your shell profile
```

| Option | What it does |
|---|---|
| `--my-team NN` | Star your team on the page |
| `--repo PATH` | Where your era-v5-lab clone is (default: `$ERA_LAB_REPO`, then the parent folder, then a sibling `era-v5-lab` folder) |
| `--offline` | No network: use the last fetch and the cached API answers in `cache/` |
| `--no-fetch` | Skip `git fetch`, still call the GitHub API |
| `--reviews` | Also read each open PR's review state and last comment. Needs a token (below) |

### GitHub API limit and the optional token

Without a token GitHub allows 60 API calls an hour, and one build uses about 10, so normal use needs no
token. For `--reviews` (one call per open PR) create a read-only fine-grained token at
https://github.com/settings/tokens with access to public repositories only, and pass it in the environment:

```bash
GITHUB_TOKEN=<your token> python3 build.py --reviews
```

The token is read from the environment only and never written to a file. Do not put it in a script you commit.

## What is on the page

| Tab | What it shows |
|---|---|
| Overview | Numbers for the week, the 10 stages from data to release with each team's status, what is working and what needs attention, merges per team per week, a dependency matrix, planned tasks, recent and long-open PRs |
| A page per team | Why its status is what it is, its tasks, PRs and issues, open items and TODOs from its files, its documents, what it receives from and gives to other teams, learning notes |
| Runbook | Each stage of building a small model: what it takes and gives, the gate that proves it, pitfalls, and a prompt to start an agent |
| Learn | How the lab works (one task one PR, contracts first, the 3-day rule, determinism), a glossary, how to read the page |
| All PRs | Every PR, filtered by state, team folder or text |

## Where each piece comes from

| Source | Read with | Gives |
|---|---|---|
| The lab's `main` | `git ls-tree`, `git cat-file` | files, docs and their titles, tests, TSAI job requests, TODO comments, "Open items / Risks / Next steps" sections, mentions of other teams |
| `refs/pull/*/head` | `git fetch` and `git diff base...head` | the files each PR changes; the team of a PR comes from its folders, not its title |
| GitHub REST API | `pulls`, `issues` | titles, authors, states, dates, comment counts, issues |
| `plan.yaml` (edit by hand) | YAML | weeks and gates, stages, contracts between teams, planned tasks with their file paths and due dates |
| `learn.yaml` (edit by hand) | YAML | principles, glossary, runbook with agent prompts, a note for each team |

## How the status is computed

- **needs help (red):** a planned task is past due, or 3 or more PRs are past 3 days, or nothing merged in 7 days while 2 or more PRs are open.
- **watch (amber):** any other warning: a PR past 3 days, a PR with no comment after a day, no merge into the team folder for 4 days.
- **on track (green):** no warning.
- **A task** is done when its file is on main (and contains the `check:` text when one is given), in review when an open PR touches the file, late when the due date has passed. PR titles such as "week 2 task 6" also become tasks.

The rules live in `build.py` (look for `signals per team`).

## Team diagrams: what each team does, in one picture

```bash
python3 team_diagrams.py              # fetch main, write out/teams.html
python3 team_diagrams.py --png        # also out/teams/T01.png ... T12.png and overview.png (needs Google Chrome)
open out/teams.html
```

Each team gets a diagram in the style of Team 7's Slurm flow picture: three numbered phases, each step a box with
an icon, arrows between steps, and dashed purple boxes for the parts that belong to another team (click one to open
that team's diagram). The overview puts the 12 teams in build order and shows who uses whose code.

**What is drawn by hand, and what comes from git.** Which step feeds which is a human decision, so it is written
in `team_flows.yaml`. Everything else is read from the latest `main` on every run:

| On the diagram | From |
|---|---|
| A box's link, last-change date, and the files in its folder (on hover) | `git log` / `git ls-tree` on the box's `path` |
| Green **updated** badge | the path changed in the last 7 days |
| Red dashed box, **not on main** | the path is gone: fix that line of `team_flows.yaml` (the run prints which) |
| "In the team folder but not on this diagram" | topic folders no box covers, newest first: new work shows up by itself |
| "Uses code from / used by" and the overview's matrix | code and config files (`.py`, `.sh`, `.yaml`, ...) that name another team's folder |
| Gets from / gives to | the handovers listed in `team_diagrams.py` (the same as `plan.yaml`'s contracts) |

No GitHub token is needed and no names are written into the page.

**Change a diagram.** Edit your team's entry in `team_flows.yaml` (the format is at the top of the file), run the
script, and look at your page. A team lead should check their team's flow: the first drafts were written from the
READMEs and the folder layout.

## Flow map: the whole build as one map

```bash
python3 flow_map.py                   # needs `gh` signed in; writes out/flow.html (about 50 seconds)
```

Seven phases from data to release, 61 parts of the code with their activity and open PRs, and the handovers
between teams coloured by whether PRs carrying them merged in the last 14 days. It also lists handovers that PR
titles show ("T01 for T07") but the plan does not. It holds PR titles, so it stays in `out/` like the main page.

## Contributing

The page is only as good as `plan.yaml` and `learn.yaml`. Please send changes as PRs to this repo:

1. Add your team's tasks for the week from the lab plan sheet to `plan.yaml`, with the file path each task creates. Use roles (Member A, Lead), not names.
2. Add a week's theme and gate under `weeks:` when the plan sheet has them.
3. Add a learning note to `learn.yaml` when you learn something worth sharing.
4. End your team's documents in the lab repo with an `## Open items` section; it shows up on your team page.

Do not commit `out/` or `cache/`: they hold GitHub logins of lab members (both are in `.gitignore`).

## Rebuild every morning (optional)

macOS or Linux, with cron (`crontab -e`), adjusting the paths:

```
0 7 * * * cd $HOME/workspace/era-v5-lab-tracker && /usr/bin/python3 build.py --my-team 07 >> out/build.log 2>&1
```

On macOS a launchd agent also works, and runs a missed job when the Mac wakes.

## Files

| File | Purpose |
|---|---|
| `build.py` | Collects the data, computes the signals, writes `out/index.html` and `out/data.json` |
| `template.html` | The page (plain HTML, CSS and JavaScript, no libraries); the data is embedded at build time |
| `plan.yaml` | What the lab plans |
| `learn.yaml` | Learning notes and the runbook |
| `team_diagrams.py` | Writes `out/teams.html` (and `--png` images): one diagram per team, checked against `main` |
| `team_flows.yaml` | The flow of each team's diagram (edit by hand) |
| `team_template.html` | The team diagrams page (no libraries, icons drawn inline) |
| `flow_map.py` | Writes `out/flow.html`: the whole build as one map, with handovers and PRs |
| `flow_template.html` | The flow map page |

