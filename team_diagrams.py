#!/usr/bin/env python3
"""One illustrated diagram per team, all in one page: out/teams.html (and, with --png, out/teams/Txx.png).

The flows come from team_flows.yaml (written by hand). Every run takes stock of the latest main:
  - each box with a `path` gets its last change; a box whose path is gone is drawn red and dashed;
  - topic folders that no box covers are listed under the diagram, so new work shows up by itself;
  - code that names another team's folder (imports, paths in scripts and configs) becomes a "uses code from" link.

    python3 team_diagrams.py            # fetch main, build out/teams.html
    python3 team_diagrams.py --png      # also one PNG per team (needs Google Chrome)
    python3 team_diagrams.py --no-fetch # use the main already fetched

Needs git and PyYAML. No GitHub token, nothing is uploaded, no names are written into the page.
"""
import argparse, datetime as dt, json, re, shutil, subprocess, sys
from collections import defaultdict
from pathlib import Path

import yaml

REPO = "theschoolofai/era-v5-lab"
GH = f"https://github.com/{REPO}"
REF = "refs/remotes/tracker/main"
HERE = Path(__file__).resolve().parent
ORDER = ["01", "02", "03", "04", "05", "06", "07", "08", "09", "10", "12", "11"]
NAMES = {"01": "Data A", "02": "Data B", "03": "Tokenizer", "04": "KE2 embedding", "05": "Architecture",
         "06": "Performance", "07": "Infrastructure", "08": "Monitoring", "09": "Evaluation",
         "10": "Post-training", "11": "Release", "12": "Quantization"}
PHASE = {"01": "Data", "02": "Data", "03": "Tokens", "04": "Tokens", "05": "Model", "06": "Model",
         "07": "Training run", "08": "Training run", "09": "Evaluation", "10": "Post-training",
         "12": "Ship", "11": "Ship"}
# What one team hands another (the lab plan's contracts)
CONTRACTS = [("01", "03", "clean corpus sample"), ("02", "03", "Indic and code packs"), ("01", "07", "token shards"),
             ("03", "04", "vocabulary, byte tables"), ("03", "10", "special token slots"), ("04", "06", "KE2 module"),
             ("05", "06", "config v1 shape"), ("06", "07", "step memory and speed"), ("05", "07", "config v1 layout"),
             ("07", "08", "run metrics and events"), ("07", "09", "committed checkpoints"), ("09", "05", "held-out scores"),
             ("09", "12", "eval-mini profile"), ("07", "10", "base checkpoint"), ("10", "12", "post-trained model"),
             ("12", "11", "quantized files, scores"), ("09", "11", "benchmark table"), ("09", "01", "fingerprints for F2"),
             ("02", "08", "data-run parts")]
SKIP_DIRS = {"tests", "test", "results", "__pycache__", "assets", "fixtures", "archive"}


sys.path.insert(0, str(Path(__file__).resolve().parent))
from build import find_lab_repo  # same lookup as build.py


def git(lab, *a):
    return subprocess.run(["git", *a], cwd=lab, capture_output=True, text=True, check=True).stdout


def clean(s):  # keep handles and e-mail addresses off the page
    return re.sub(r"\s+", " ", re.sub(r"\S+@\S+|@[\w-]+", "", s)).strip()


def team_dirs(lab):
    out = {}
    for line in git(lab, "ls-tree", "--name-only", REF, "teams/").split():
        m = re.match(r"teams/(\d\d)-", line)
        if m:
            out[m.group(1)] = line
    return out


def path_info(lab, path, since7, since14):
    kind = git(lab, "cat-file", "-t", f"{REF}:{path}").strip() if subprocess.run(
        ["git", "cat-file", "-e", f"{REF}:{path}"], cwd=lab, capture_output=True).returncode == 0 else None
    if not kind:
        return {"ok": False}
    sha, date, subj = (git(lab, "log", "-1", "--format=%h%x09%ad%x09%s", "--date=short", REF, "--", path).strip()
                       .split("\t") + ["", "", ""])[:3]
    n14 = int(git(lab, "rev-list", "--count", f"--since={since14}", REF, "--", path).strip() or 0)
    info = {"ok": True, "kind": kind, "sha": sha, "date": date, "subject": clean(subj)[:140], "n14": n14,
            "new": date >= since7, "url": f"{GH}/{'tree' if kind == 'tree' else 'blob'}/main/{path}"}
    if kind == "tree":
        files = [f[len(path) + 1:] for f in git(lab, "ls-tree", "-r", "--name-only", REF, "--", path + "/").split()]
        info["nfiles"] = len(files)
        info["files"] = [f for f in files if re.search(r"\.(py|sh|sbatch|ya?ml|sql|ipynb)$", f)
                         and not re.search(r"(^|/)(tests?|results|archive)/|(^|/)test_", f)][:10]
    return info


def code_links(lab, dirs):
    """team -> {other team: files that name the other team's folder}, from code and configs only."""
    pat = r"(teams/|\.\./)(0[1-9]|1[0-2])-[a-z0-9-]+"
    out = defaultdict(lambda: defaultdict(set))
    try:
        res = git(lab, "grep", "-I", "-l", "-E", pat, REF, "--", *[f"{d}/*.{e}" for d in dirs.values()
                                                                for e in ("py", "sh", "sbatch", "yaml", "yml", "toml", "ipynb")])
    except subprocess.CalledProcessError:
        return {}
    for line in res.splitlines():
        f = line.split(":", 1)[1]
        if re.search(r"(^|/)(tests?|results|archive|support)/|(^|/)test_", f):
            continue
        src = re.match(r"teams/(\d\d)-", f).group(1)
        body = git(lab, "show", f"{REF}:{f}")
        for m in re.finditer(pat, body):
            dst = m.group(2)
            if dst != src and dst in dirs:
                out[src][dst].add(f)
    return {s: {d: sorted(fs) for d, fs in ds.items()} for s, ds in out.items()}


def build(lab, flows):
    today = dt.date.today()
    since7, since14 = (today - dt.timedelta(days=7)).isoformat(), (today - dt.timedelta(days=14)).isoformat()
    dirs = team_dirs(lab)
    links = code_links(lab, dirs)
    teams, problems = {}, []
    for t in ORDER:
        spec = flows.get(t)
        d = dirs.get(t)
        if not spec or not d:
            problems.append(f"T{t}: no diagram in team_flows.yaml" if d else f"T{t}: no folder on main")
            continue
        covered = set()
        for sec in spec["sections"]:
            for g in sec["groups"]:
                for n in g["nodes"]:
                    if n.get("path"):
                        n["git"] = path_info(lab, n["path"], since7, since14)
                        if not n["git"]["ok"]:
                            problems.append(f"T{t}: {n['path']} is not on main")
                        rel = n["path"][len(d) + 1:]
                        covered.add(rel.split("/")[0])
        tops = git(lab, "ls-tree", REF, d + "/").splitlines()
        folders = [l.split("\t")[1][len(d) + 1:] for l in tops if " tree " in l]
        not_drawn = []
        for f in folders:
            if f in covered or f in SKIP_DIRS:
                continue
            info = path_info(lab, f"{d}/{f}", since7, since14)
            not_drawn.append({"name": f, "url": info["url"], "date": info["date"], "new": info["new"], "nfiles": info.get("nfiles", 0)})
        not_drawn.sort(key=lambda x: x["date"], reverse=True)
        last = git(lab, "log", "-1", "--format=%h%x09%ad", "--date=short", REF, "--", d).strip().split("\t")
        teams[t] = {**spec, "id": t, "name": NAMES[t], "phase": PHASE[t], "dir": d, "url": f"{GH}/tree/main/{d}",
                    "not_drawn": not_drawn, "last": {"sha": last[0], "date": last[1]},
                    "n14": int(git(lab, "rev-list", "--count", f"--since={since14}", REF, "--", d).strip() or 0),
                    "gets": [{"team": f, "what": w} for f, to, w in CONTRACTS if to == t],
                    "gives": [{"team": to, "what": w} for f, to, w in CONTRACTS if f == t],
                    "uses_code": [{"team": o, "files": fs[:6], "n": len(fs)} for o, fs in
                                  sorted(links.get(t, {}).items(), key=lambda kv: -len(kv[1]))],
                    "used_by": sorted([{"team": s, "n": len(ds[t])} for s, ds in links.items() if t in ds],
                                      key=lambda x: -x["n"])}
    head = git(lab, "log", "-1", "--format=%h%x09%ad", "--date=short", REF).strip().split("\t")
    return {"repo": GH, "order": [t for t in ORDER if t in teams], "teams": teams, "names": NAMES,
            "head": {"sha": head[0], "date": head[1]}, "built": dt.datetime.now().strftime("%d %b %Y %H:%M"),
            "problems": problems}


def chrome():
    for c in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", shutil.which("google-chrome") or "",
              shutil.which("chromium") or "", shutil.which("chrome") or ""):
        if c and Path(c).exists():
            return c
    return None


def pngs(page, outdir, ids):
    exe = chrome()
    if not exe:
        print("--png: Google Chrome not found, skipped")
        return
    outdir.mkdir(parents=True, exist_ok=True)
    for t in ["overview"] + [f"T{i}" for i in ids]:
        url = f"{page.as_uri()}?png#{t}"
        base = [exe, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--allow-file-access-from-files"]
        dom = subprocess.run(base + ["--window-size=1600,1000", "--virtual-time-budget=3000", "--dump-dom", url],
                             capture_output=True, text=True).stdout
        m = re.search(r'data-height="(\d+)"', dom)
        h = int(m.group(1)) if m else 1000
        subprocess.run(base + [f"--window-size=1600,{h}", "--virtual-time-budget=3000",
                               f"--screenshot={outdir / (t + '.png')}", url], capture_output=True)
        print(f"  {outdir / (t + '.png')}  1600x{h}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", "--lab", dest="lab", help="your era-v5-lab clone (default: $ERA_LAB_REPO, the parent or a sibling folder)")
    ap.add_argument("--flows", default=str(HERE / "team_flows.yaml"))
    ap.add_argument("--out", default=str(HERE / "out" / "teams.html"))
    ap.add_argument("--no-fetch", action="store_true")
    ap.add_argument("--png", action="store_true", help="also write out/teams/Txx.png with headless Chrome")
    a = ap.parse_args()
    lab = find_lab_repo(a.lab)
    if not a.no_fetch:
        git(lab, "fetch", "-q", f"https://github.com/{REPO}.git", f"+refs/heads/main:{REF}")
    flows = {str(k).zfill(2): v for k, v in yaml.safe_load(Path(a.flows).read_text()).items()}
    data = build(lab, flows)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tpl = (HERE / "team_template.html").read_text()
    out.write_text(tpl.replace("/*DATA*/null", json.dumps(data).replace("</", "<\\/")))
    print(f"wrote {out}: {len(data['teams'])} teams, main at {data['head']['sha']} ({data['head']['date']})")
    for p in data["problems"]:
        print("  check:", p)
    if a.png:
        pngs(out, out.parent / "teams", data["order"])


if __name__ == "__main__":
    sys.exit(main())
