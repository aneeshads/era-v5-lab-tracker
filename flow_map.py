#!/usr/bin/env python3
"""Build out/flow.html: the ERA V5 build as one flow, from data to release, with live git and PR data.

Run from the tracker folder, next to a clone of the lab repo:
    python3 flow_map.py [--repo PATH] [--no-fetch]
Needs git and an authenticated `gh`. Nothing is uploaded; the page stays in out/.
"""
import argparse, datetime as dt, json, re, subprocess, sys
from pathlib import Path

REPO = "theschoolofai/era-v5-lab"
GH = f"https://github.com/{REPO}"
REF = "refs/remotes/tracker/main"

# ---- The map. Each band is one phase; each team lists the parts a newcomer should know.
# (label, path, what it does in a few words)
BANDS = [
  {"id": "data", "n": 1, "title": "Data", "sub": "raw web, code and Indic text → clean, deduplicated, sharded corpus", "hue": "blue",
   "teams": {
     "01": [("Cleaning pipeline", "teams/01-data-a/pipeline", "streams packs, applies rules"),
            ("Rules spec", "teams/01-data-a/spec_v1_5", "what counts as clean"),
            ("Dedup", "teams/01-data-a/dedup", "MinHash near-duplicates"),
            ("Quality filters", "teams/01-data-a/quality", "scores and drops"),
            ("Shard writer", "teams/01-data-a/shards", "shard-v1 + manifest"),
            ("Data mix", "teams/01-data-a/mix", "weights per source")],
     "02": [("Indic supply", "teams/02-data-b/supply", "sources per language"),
            ("Indic rules", "teams/02-data-b/indic_rules", "script, language id"),
            ("Romanised", "teams/02-data-b/romanised", "Latin-script Indic"),
            ("Translation", "teams/02-data-b/translation", "parallel text"),
            ("Pipeline", "teams/02-data-b/pipeline", "runs the Indic packs")]}},
  {"id": "tokens", "n": 2, "title": "Tokens and embedding", "sub": "text → token ids → vectors the model reads", "hue": "purple",
   "teams": {
     "03": [("Tokenizer training", "teams/03-tokenizer/train", "learns the vocabulary"),
            ("Vocabulary v1", "teams/03-tokenizer/v1", "frozen vocab"),
            ("Encoder checks", "teams/03-tokenizer/encoder_checks", "round-trip, speed"),
            ("Release", "teams/03-tokenizer/release", "what others load")],
     "04": [("KE2 module", "teams/04-ke2/src", "Kronecker embedding"),
            ("Dictionary table", "teams/04-ke2/dictionary_table", "byte tables"),
            ("Handoff", "teams/04-ke2/handoff", "KAS v2 for T05/T06"),
            ("Trainer adapter", "teams/04-ke2/trainer_adapter.md", "how the trainer calls it")]}},
  {"id": "model", "n": 3, "title": "Model shape and speed", "sub": "pick the architecture, make one training step fast and correct", "hue": "teal",
   "teams": {
     "05": [("Config v1", "teams/05-architecture/configs/config_v1.yaml", "the model's shape"),
            ("Production trainer", "teams/05-architecture/production", "main-run code"),
            ("Harness", "teams/05-architecture/harness", "runs the arms"),
            ("Held-out v1", "teams/05-architecture/heldout_v1", "picks the arm"),
            ("Decisions", "teams/05-architecture/decisions.md", "why each choice")],
     "06": [("Perfkit", "teams/06-performance/perfkit", "times every part"),
            ("Kernels", "teams/06-performance/kernels", "fast attention, CE"),
            ("Correctness", "teams/06-performance/correctness", "fast = right"),
            ("Data IO", "teams/06-performance/dataio", "feeds the GPUs")]}},
  {"id": "run", "n": 4, "title": "Training run", "sub": "Slurm runs the job, saves and proves checkpoints, takes bad GPUs out, tells people", "hue": "green",
   "flow": [("Job script", "teams/07-infrastructure/slurm/mainrun.sbatch", "sbatch entry"),
            ("Job queue", "teams/07-infrastructure/queue/job_queue.py", "0/75/78 exit, crash-loop cap"),
            ("Parallel layout", "teams/07-infrastructure/layout/parallel_layout_v1.py", "fits model on GPUs"),
            ("Trainer × GPU", "teams/05-architecture/production", "one process per GPU"),
            ("Checkpointer", "teams/07-infrastructure/ckpt/ckpt.py", "save, commit, restore"),
            ("Checkpoint store", "teams/07-infrastructure/ckpt/store.py", "shared FS or S3")],
   "teams": {
     "07": [("Prolog", "teams/07-infrastructure/slurm/prolog.sh", "bad node? job goes back"),
            ("Health check", "teams/07-infrastructure/health/health_check.py", "every 30 s, drain"),
            ("Events", "teams/07-infrastructure/common/events.py", "JSON lines"),
            ("Watch", "teams/07-infrastructure/metrics/watch.py", "LOW/MEDIUM/HIGH")],
     "08": [("Alarms", "teams/08-monitoring/alarms/alarms.py", "rules → pager"),
            ("Metrics logger", "teams/08-monitoring/metrics_logger", "loss, tokens/s"),
            ("Grafana", "teams/08-monitoring/grafana", "dashboards"),
            ("Public page", "teams/08-monitoring/public-page", "loss chart")]}},
  {"id": "eval", "n": 5, "title": "Evaluation", "sub": "score every committed checkpoint, keep test data out of training", "hue": "amber",
   "teams": {
     "09": [("In-run eval", "teams/09-evaluation/in_run_eval", "scores during training"),
            ("val bpb", "teams/09-evaluation/val_bpb", "bits per byte"),
            ("Harness", "teams/09-evaluation/harness", "benchmarks"),
            ("Decontamination", "teams/09-evaluation/decontam", "fingerprints"),
            ("Firewall", "teams/09-evaluation/firewall", "who sees test sets"),
            ("Benchmarks v1", "teams/09-evaluation/benchmarks_v1.md", "the list")]}},
  {"id": "post", "n": 6, "title": "Post-training", "sub": "base model → chat model: SFT, then RL", "hue": "coral",
   "teams": {
     "10": [("Chat format", "teams/10-post-training/chat-format", "turn markers"),
            ("Special tokens", "teams/10-post-training/special-tokens", "slots from T03"),
            ("SFT", "teams/10-post-training/sft", "supervised tuning"),
            ("RL loop", "teams/10-post-training/rl-loop", "rollouts, rewards"),
            ("Eval", "teams/10-post-training/eval", "chat scores")]}},
  {"id": "ship", "n": 7, "title": "Quantize and release", "sub": "smaller files that keep quality, then the public model and cards", "hue": "pink",
   "teams": {
     "12": [("Quantize", "teams/12-quantization/quantize", "GGUF Q8 → Q2"),
            ("Chain", "teams/12-quantization/e2e/chain.py", "export → quant → score"),
            ("Eval mini", "teams/12-quantization/eval_mini", "quality per format"),
            ("Serving", "teams/12-quantization/serving", "llama.cpp, ollama")],
     "11": [("Model card", "teams/11-release/model_card/model_card_v0.md", "what it is"),
            ("Dataset card", "teams/11-release/release/dataset_card_v0.md", "what it read"),
            ("Model release", "teams/11-release/release/model_release/model_release.py", "packages files"),
            ("Evidence checks", "teams/11-release/checks", "hashes match")]}},
]
TEAM_NAMES = {"01": "Data A", "02": "Data B", "03": "Tokenizer", "04": "KE2 embedding", "05": "Architecture",
              "06": "Performance", "07": "Infrastructure", "08": "Monitoring", "09": "Evaluation",
              "10": "Post-training", "11": "Release", "12": "Quantization"}
TEAM_DIR = {t: f"teams/{t}-{d}" for t, d in [("01", "data-a"), ("02", "data-b"), ("03", "tokenizer"), ("04", "ke2"),
            ("05", "architecture"), ("06", "performance"), ("07", "infrastructure"), ("08", "monitoring"),
            ("09", "evaluation"), ("10", "post-training"), ("11", "release"), ("12", "quantization")]}
# Handovers between phases: (from, to, what). Same as plan.yaml's contracts.
CONTRACTS = [("01", "03", "clean corpus sample"), ("02", "03", "Indic and code packs"), ("01", "05", "shard-v1 corpus"),
             ("03", "04", "vocabulary, byte tables"), ("03", "10", "special token slots"), ("04", "06", "KE2 module"),
             ("05", "06", "config v1 shape"), ("06", "07", "step memory and speed"), ("05", "07", "config v1 layout"),
             ("07", "08", "run metrics and events"), ("07", "09", "committed checkpoints"), ("09", "05", "held-out scores"),
             ("09", "12", "eval-mini profile"), ("07", "10", "base checkpoint"), ("10", "12", "post-trained model"),
             ("12", "11", "quantized files, scores"), ("09", "11", "benchmark table")]


sys.path.insert(0, str(Path(__file__).resolve().parent))
from build import find_lab_repo  # same lookup as build.py


def sh(*a, cwd=None):
    return subprocess.run(a, cwd=cwd, capture_output=True, text=True, check=True).stdout


def team_of(path):
    m = re.match(r"teams/(\d\d)-", path)
    return m.group(1) if m else None


def clean(s):  # no personal handles on the page
    return re.sub(r"@\S+", "", s).strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", "--lab", dest="lab", help="your era-v5-lab clone (default: $ERA_LAB_REPO, the parent or a sibling folder)")
    ap.add_argument("--no-fetch", action="store_true")
    ap.add_argument("--out", default="out/flow.html")
    a = ap.parse_args()
    lab = find_lab_repo(a.lab)
    if not a.no_fetch:
        sh("git", "fetch", "-q", f"https://github.com/{REPO}.git", f"+refs/heads/main:{REF}", cwd=lab)
    today = dt.date.today()
    since14 = (today - dt.timedelta(days=14)).isoformat()

    def comp(label, path, what):
        out = sh("git", "log", "-1", "--format=%h|%ad|%s", "--date=short", REF, "--", path, cwd=lab).strip()
        h, d, s = (out.split("|", 2) + ["", "", ""])[:3] if out else ("", "", "")
        n14 = int(sh("git", "rev-list", "--count", f"--since={since14}", REF, "--", path, cwd=lab).strip() or 0)
        kind = "tree" if sh("git", "cat-file", "-t", f"{REF}:{path}", cwd=lab).strip() == "tree" else "blob"
        return {"label": label, "path": path, "what": what, "url": f"{GH}/{kind}/main/{path}", "kind": kind,
                "last": d, "sha": h, "subject": clean(s), "n14": n14, "prs": []}

    bands = []
    comps = []
    for b in BANDS:
        nb = {k: v for k, v in b.items() if k not in ("teams", "flow")}
        nb["flow"] = [comp(*c) for c in b.get("flow", [])]
        nb["teams"] = {t: [comp(*c) for c in cs] for t, cs in b["teams"].items()}
        comps += nb["flow"] + [c for cs in nb["teams"].values() for c in cs]
        bands.append(nb)

    # Activity per team per day, 14 days
    act = {t: [0] * 14 for t in TEAM_NAMES}
    for line in sh("git", "log", f"--since={since14}", "--format=@%ad", "--date=short", "--name-only", REF, "--", "teams", cwd=lab).splitlines():
        if line.startswith("@"):
            day = dt.date.fromisoformat(line[1:]); seen = set(); continue
        t = team_of(line)
        if t and t in act and t not in seen:
            i = 13 - (today - day).days
            if 0 <= i < 14: act[t][i] += 1
            seen.add(t)

    # PRs: open ones with files; merged in the last 30 days for handovers
    opn = json.loads(sh("gh", "pr", "list", "-R", REPO, "--state", "open", "--limit", "300",
                        "--json", "number,title,files,updatedAt,isDraft"))
    since30 = (today - dt.timedelta(days=14)).isoformat()
    mrg = json.loads(sh("gh", "pr", "list", "-R", REPO, "--state", "merged", "--limit", "1000", "--search",
                        f"merged:>={since30}", "--json", "number,title,files,mergedAt"))
    open_by_team = {t: 0 for t in TEAM_NAMES}
    for p in opn:
        files = [f["path"] for f in p.get("files", [])]
        for t in {team_of(f) for f in files} - {None}:
            if t in open_by_team: open_by_team[t] += 1
        for c in comps:
            if any(f == c["path"] or f.startswith(c["path"] + "/") for f in files):
                c["prs"].append({"n": p["number"], "t": clean(p["title"])[:110]})

    pat = re.compile(r"\b(?:T|Team ?)0?(\d{1,2})\b.{0,6}\bfor\b\s+(?:T|Team ?)0?(\d{1,2})\b", re.I)
    def pair(p):
        m = pat.search(p["title"])
        return (f"{int(m.group(1)):02d}", f"{int(m.group(2)):02d}") if m else None
    hand = []
    for f, t, what in CONTRACTS:
        hits = []
        for st, ps in (("open", opn), ("merged", mrg)):
            for p in ps:
                teams = {team_of(x["path"]) for x in p.get("files", [])}
                if pair(p) == (f, t) or (f in teams and t in teams):
                    hits.append({"n": p["number"], "t": clean(p["title"])[:110], "s": st,
                                 "d": (p.get("mergedAt") or p.get("updatedAt") or "")[:10]})
        hits.sort(key=lambda h: (h["s"] != "open", h["d"]), reverse=False)
        state = "flowing" if any(h["s"] == "merged" for h in hits) else ("in review" if hits else "quiet")
        hand.append({"from": f, "to": t, "what": what, "state": state, "prs": hits[:6],
                     "n_open": sum(h["s"] == "open" for h in hits), "n_merged": sum(h["s"] == "merged" for h in hits)})
    # Handovers seen in PR titles that the plan does not list
    known = {(f, t) for f, t, _ in CONTRACTS}
    extra = {}
    for p in opn + mrg:
        pr = pair(p)
        if pr and pr not in known and pr[0] != pr[1] and pr[0] in TEAM_NAMES and pr[1] in TEAM_NAMES:
            extra.setdefault(pr, []).append(p["number"])
    feed = sorted(opn, key=lambda p: p["updatedAt"], reverse=True)[:14]

    data = {"synced": dt.datetime.now().strftime("%d %b %Y %H:%M"), "repo": GH, "bands": bands, "teams": TEAM_NAMES,
            "teamdir": TEAM_DIR, "act": act, "open_by_team": open_by_team, "handovers": hand,
            "extra": [{"from": k[0], "to": k[1], "prs": v[:5]} for k, v in sorted(extra.items(), key=lambda kv: -len(kv[1]))],
            "feed": [{"n": p["number"], "t": clean(p["title"])[:120], "d": p["updatedAt"][:10],
                      "teams": sorted({team_of(f["path"]) for f in p.get("files", [])} - {None})} for p in feed],
            "stats": {"open": len(opn), "merged30": len(mrg), "head": sh("git", "log", "-1", "--format=%h %ad", "--date=short", REF, cwd=lab).strip()}}
    tpl = (Path(__file__).parent / "flow_template.html").read_text()
    out = Path(__file__).parent / a.out
    out.parent.mkdir(exist_ok=True)
    out.write_text(tpl.replace("/*DATA*/null", json.dumps(data)))
    print(f"wrote {out}  ({len(comps)} components, {len(opn)} open PRs, {len(mrg)} merged in 14 days)")


if __name__ == "__main__":
    sys.exit(main())
