#!/usr/bin/env python3
"""
Gemifi Command Center — data generator.

Reads optional companion-repo files for anything that can be counted, merges
in the hand-edited dashboard/inputs.json, and writes dashboard/data.js (the
file index.html loads). Missing companion files produce empty counts, so the
standalone repository remains runnable. Run after editing inputs.json or after
new data lands:

    python3 dashboard/build_data.py

Derived automatically (the stuff that actually flows):
  - Outreach funnel lead counts  -> enrichment CSV + Attio import report + FPA xlsx
  - Enterprise firm board         -> strategy/firm-approval-tracker.csv
  - Opportunities count           -> firms in active stages
  - Firm-driven action items      -> firm tracker target dates within the window
  - LinkedIn drafts count         -> channels/linkedin/drafts/*.md
Everything else (business metrics, weekly goals, KPI snapshots, conference copy,
workstream blurbs) comes from inputs.json.
"""

import csv
import json
import os
import re
import subprocess
from collections import Counter
from datetime import date, datetime

try:
    import connectors  # same dir
except ImportError:
    connectors = None

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def p(*parts):
    return os.path.join(ROOT, *parts)


def count_csv_rows(path):
    """Data rows (excludes header). Returns 0 if missing."""
    if not os.path.exists(path):
        return 0
    with open(path, newline="", encoding="utf-8") as f:
        return max(0, sum(1 for _ in f) - 1)


def count_xlsx_rows(path):
    if not os.path.exists(path):
        return 0
    try:
        import openpyxl
    except ImportError:
        print("  ! openpyxl not installed — FPA xlsx count unavailable (pip install openpyxl)")
        return 0
    wb = openpyxl.load_workbook(path, read_only=True)
    ws = wb.active
    n = 0
    for i, row in enumerate(ws.iter_rows(values_only=True)):
        if i == 0:
            continue  # header
        if any(c not in (None, "") for c in row):
            n += 1
    wb.close()
    return n


def load_json(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# ---- source files -----------------------------------------------------------
ENRICHED_CSV = p("sales_leads_exports_captures", "AICPA Engage 2026",
                 "enrichment", "engage26_icp_enriched.csv")
ATTIO_REPORT = p("exports", "attio_aicpa_engage_2026_import_report.json")
FPA_XLSX = p("sales_leads_exports_captures", "FPA Norcal 2026",
             "fpa-norcal-2026-scanned-leads (1).xlsx")
FIRM_CSV = p("strategy", "firm-approval-tracker.csv")
LINKEDIN_DRAFTS = p("channels", "linkedin", "drafts")
INPUTS = p("dashboard", "inputs.json")
OUT = p("dashboard", "data.js")
HISTORY = p("dashboard", "history.json")  # daily metric snapshots for trend/deltas
DEV_CACHE = p("dashboard", "dev_cache.json")  # Linear snapshot (PRs are pulled live)
CAL_CACHE = p("dashboard", "calendar_cache.json")  # Google Calendar snapshot (±7 days)
GH_REPO = os.environ.get("GEMIFI_GITHUB_REPO", "")


def fetch_prs():
    """Open PRs from GitHub via the gh CLI. Empty list if gh is unavailable."""
    if not GH_REPO:
        return []
    try:
        r = subprocess.run(
            ["gh", "pr", "list", "--repo", GH_REPO, "--state", "open", "--limit", "30",
             "--json", "number,title,author,isDraft,reviewDecision,url,updatedAt"],
            capture_output=True, text=True, timeout=30)
        return [{"number": x["number"], "title": x["title"],
                 "author": (x.get("author") or {}).get("login", "?"),
                 "draft": x.get("isDraft", False),
                 "review": x.get("reviewDecision") or "",
                 "url": x.get("url", "")} for x in json.loads(r.stdout or "[]")]
    except Exception as e:
        print(f"  ! gh PR fetch failed ({type(e).__name__}); Dev tab PRs empty")
        return []


MERGE_SKIP_AUTHORS = {"dependabot[bot]", "dependabot", "renovate[bot]", "renovate",
                      "github-actions[bot]", "github-actions"}


def _is_chore_pr(title):
    t = (title or "").lower()
    if re.match(r"^(chore|build|ci|deps|revert|release)[\s(:/]", t):
        return True
    return any(k in t for k in ("bump ", "dependab", "dependenc", "version bump",
                                "⬆️", "lockfile", "renovate", "update deps"))


def fetch_merged_prs(limit=10):
    """Most recent merged PRs that are real dev code (skip deps/chore/version bumps)."""
    if not GH_REPO:
        return []
    try:
        r = subprocess.run(
            ["gh", "pr", "list", "--repo", GH_REPO, "--state", "merged", "--limit", "80",
             "--json", "number,title,author,mergedAt,url"],
            capture_output=True, text=True, timeout=30)
        prs = json.loads(r.stdout or "[]")
        prs.sort(key=lambda x: x.get("mergedAt") or "", reverse=True)
        out = []
        for x in prs:
            author = (x.get("author") or {}).get("login", "?")
            if author in MERGE_SKIP_AUTHORS or _is_chore_pr(x.get("title", "")):
                continue
            out.append({"number": x["number"], "title": x.get("title", ""), "author": author,
                        "merged": (x.get("mergedAt") or "")[:10], "url": x.get("url", "")})
            if len(out) >= limit:
                break
        return out
    except Exception as e:
        print(f"  ! gh merged-PR fetch failed ({type(e).__name__})")
        return []


def build_dev(offline=False):
    cache = load_json(DEV_CACHE, {}) or {}
    live_issues = connectors.linear_issues(limit=30) if connectors and not offline else None
    issues = live_issues if live_issues is not None else cache.get("issues", [])
    prs = [] if offline else fetch_prs()
    todo = [i for i in issues if i.get("statusType") == "unstarted"]
    return {
        "linear_team": cache.get("team", "Gemifi"),
        "linear_pulled": "live" if live_issues is not None else cache.get("pulled", ""),
        "issues": issues,
        "prs": prs,
        "merged": [] if offline else fetch_merged_prs(),
        "stats": {
            "open_prs": len(prs),
            "drafts": sum(1 for x in prs if x["draft"]),
            "ready": sum(1 for x in prs if not x["draft"]),
            "changes_requested": sum(1 for x in prs if x["review"] == "CHANGES_REQUESTED"),
            "in_progress": sum(1 for i in issues if i.get("statusType") == "started"),
            "todo": len(todo),
            "urgent": sum(1 for i in todo if i.get("priority") == "Urgent"),
        },
    }


def build_inbox(live, dev, actions):
    """Unified daily queue: what needs Shane today, across every tab."""
    items = []
    demo = live.get("demo") or {}
    for u in demo.get("upcoming", []):
        items.append({"type": "demo", "title": f"Demo — {u['name']}", "area": "Sales", "due": u["date"]})
    for f in demo.get("followups", []):
        items.append({"type": "followup", "title": f"Follow up — {f['name']}", "area": "Sales", "due": f["date"]})
    for pr in dev.get("prs", []):
        if (not pr["draft"]) or pr["review"] == "CHANGES_REQUESTED":
            items.append({"type": "pr", "area": "Dev", "due": "", "url": pr["url"],
                          "title": f"Review PR #{pr['number']} — {pr['title']}"})
    urgent = [i for i in dev.get("issues", [])
              if i.get("statusType") == "unstarted" and i.get("priority") == "Urgent"][:6]
    for i in urgent:
        items.append({"type": "dev", "area": "Dev", "due": "", "url": i["url"],
                      "title": f"{i['id']} — {i['title']}"})
    for a in actions:
        if a.get("priority") in ("now", "high"):
            items.append({"type": "task", "title": a["title"], "area": a.get("area", ""),
                          "due": a["due"], "note": a.get("note")})

    def rank(it):
        d = it.get("due") or ""
        return (0, "") if d == "now" else ((1, d) if d else (2, ""))
    items.sort(key=rank)
    return items


def derive():
    inp = load_json(INPUTS, {})
    today = date.today()
    offline = os.environ.get("GEMIFI_NO_LIVE") == "1"

    # ---- lead counts ----
    enriched = count_csv_rows(ENRICHED_CSV)
    attio = load_json(ATTIO_REPORT, {}) or {}
    booth = attio.get("verified_list_entry_count") or attio.get("list_entries_upserted") or 0
    fpa = count_xlsx_rows(FPA_XLSX)

    # ---- live metrics (Stripe / Plausible / PostHog / Attio / demo / app DB); None when absent ----
    live = {"stripe": None, "plausible": None, "posthog": None, "attio": None,
            "demo": None, "appdb": None, "buttondown": None, "pherrors": None}
    if connectors and not offline:
        live = connectors.all_metrics()
    # booth = ENGAGE booth import snapshot (used for conference + captured math).
    # crm  = live total CRM pipeline size if Attio is wired, else the snapshot.
    crm = (live.get("attio") or {}).get("in_crm", booth) if live.get("attio") else booth
    in_crm = crm  # back-compat for downstream references

    # ---- firms ----
    firms = []
    if os.path.exists(FIRM_CSV):
        with open(FIRM_CSV, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                firms.append({
                    "firm": r["Firm"].strip(),
                    "tier": int(r["Tier"]) if r["Tier"].strip().isdigit() else r["Tier"].strip(),
                    "model": ("Indep BD" if "Independent" in r["Model"] else r["Model"]).strip(),
                    "stage": r["Current Stage"].strip(),
                    "target": r["Target Date"].strip(),
                    "next": r["Next Action"].strip(),
                })
    stage_counts = Counter(f["stage"] for f in firms)
    n_champion = stage_counts.get("Champion", 0)
    n_review = stage_counts.get("Security Review", 0)
    n_none = stage_counts.get("None", 0)
    opportunities = n_champion + n_review

    # ---- funnel ----
    fm = inp.get("funnel_manual", {})
    captured = enriched + booth + fpa
    funnel = [
        {"stage": "Leads captured", "value": captured,
         "hint": f"{enriched:,} enriched + {booth} ENGAGE booth + {fpa} FPA NorCal"},
        {"stage": "Enriched (Apollo)", "value": enriched, "hint": "engage26_icp_enriched.csv"},
        {"stage": "In CRM (Attio)", "value": crm,
         "hint": ("live Attio pipeline" if live.get("attio")
                  else f"ENGAGE booth imported; {fpa} FPA NorCal pending import")},
        {"stage": "Sequenced / sent", "value": fm.get("sequenced", 0),
         "hint": "4-touch sequence drafted; blocked on domain warm-up"},
        {"stage": "Replied", "value": fm.get("replied", 0), "hint": "—"},
        {"stage": "Demos booked", "value": fm.get("demos", 0), "hint": "target 10/mo"},
        {"stage": "Opportunities", "value": opportunities,
         "hint": "firms in champion / security-review stages"},
    ]

    # ---- linkedin drafts ----
    drafts = 0
    if os.path.isdir(LINKEDIN_DRAFTS):
        drafts = len([x for x in os.listdir(LINKEDIN_DRAFTS) if x.endswith(".md")])

    # ---- conferences (inject derived lead counts) ----
    conf_src = {"fpa_xlsx": fpa, "attio": booth}  # ENGAGE booth leads = import snapshot
    conferences = []
    for c in inp.get("conferences", []):
        c = dict(c)
        if "leads_from" in c:
            c["leads"] = conf_src.get(c.pop("leads_from"), c.get("leads", 0))
        conferences.append(c)
    conf_done = sum(1 for c in conferences if c["status"] == "done")
    conf_upcoming = sum(1 for c in conferences if c["status"] in ("signed", "proposed"))
    conf_leads = sum(c.get("leads", 0) for c in conferences)

    # ---- workstream auto-stats ----
    auto = {
        "auto:enriched": f"{enriched:,}", "auto:attio": str(in_crm),
        "auto:sequenced": str(fm.get("sequenced", 0)), "auto:drafts": str(drafts),
        "auto:firms_total": str(len(firms)), "auto:firms_champion": str(n_champion),
        "auto:firms_review": str(n_review), "auto:firms_none": str(n_none),
        "auto:conf_leads": str(conf_leads), "auto:conf_done": str(conf_done),
        "auto:conf_upcoming": str(conf_upcoming),
    }
    workstreams = []
    for w in inp.get("workstreams", []):
        w = json.loads(json.dumps(w))  # deep copy
        if w.get("status") == "auto":
            if w["key"] == "enterprise":
                w["status"] = f"{n_champion} champion · {n_review} in review"
            elif w["key"] == "conferences":
                w["status"] = f"{conf_done} done · {conf_upcoming} upcoming"
        for s in w.get("stats", []):
            s["v"] = auto.get(s["v"], s["v"])
        workstreams.append(w)

    # ---- actions: firm-derived (within window) + manual, sorted by date ----
    window = inp.get("firm_action_window_days", 30)
    prio_for_stage = {"Champion": "high", "Security Review": "high", "None": "med"}
    firm_actions = []
    for fr in firms:
        try:
            d = datetime.strptime(fr["target"], "%Y-%m-%d").date()
        except ValueError:
            continue  # skip vague targets like "2026-H2"
        days = (d - today).days
        if days <= window:
            firm_actions.append({
                "title": f"{fr['firm']} — {fr['next']}",
                "due": fr["target"],
                "priority": "now" if days < 0 else prio_for_stage.get(fr["stage"], "med"),
                "area": "Enterprise",
                "note": f"Stage: {fr['stage']} · Tier {fr['tier']} · {fr['model']}",
            })
    actions = inp.get("actions_manual", []) + firm_actions

    def sort_key(a):
        return (0, today) if a["due"] == "now" else (1, _parse(a["due"]))

    def _parse(s):
        try:
            return datetime.strptime(s, "%Y-%m-%d").date()
        except ValueError:
            return date(2099, 1, 1)
    actions.sort(key=sort_key)

    # ---- apply live overrides to business tiles + traffic KPI ----
    business = json.loads(json.dumps(inp.get("business", [])))
    kpis = json.loads(json.dumps(inp.get("kpis", [])))
    sources = {k: bool(live.get(k)) for k in
               ("stripe", "plausible", "posthog", "attio", "demo", "appdb", "buttondown")}

    def set_biz(label, value, sub=None):
        for b in business:
            if b["label"] == label:
                b["value"] = value
                b["placeholder"] = False
                b["live"] = True
                if sub:
                    b["sub"] = sub

    if live.get("stripe"):
        s = live["stripe"]
        set_biz("Paying users", s["paying_users"],
                sub=f"{s.get('customers', '?')} Stripe customers · {s['paying_users']} active")
        arr = s["mrr"] * 12
        set_biz("MRR", s["mrr"], sub=f"ARR ≈ ${arr/1000:.1f}K")
        # NOTE: Stripe "trials" intentionally NOT wired to the trials tile — free trials
        # are DB-tracked tenants, not Stripe trialing subs. Trials come from the app DB.
    if live.get("buttondown"):
        bd = live["buttondown"]
        for k in kpis:
            if k["label"].startswith("Newsletter"):
                k["current"] = bd["subscribers"]
                k["approx"] = False
                k["live"] = True
        for w in workstreams:
            if w["key"] == "newsletter":
                w["status"] = f"{bd['subscribers']} subscribers"
                w["statusKind"] = "good" if bd["subscribers"] else "warn"
                w["stats"] = [
                    {"k": "Subscribers", "v": f"{bd['subscribers']} / 250"},
                    {"k": "Issues sent", "v": str(bd["emails_sent"])},
                    {"k": "Drafted", "v": "1"},
                    {"k": "Open rate", "v": "—"},
                ]
    vis = (live.get("plausible") or live.get("posthog") or {}).get("visitors_per_day")
    if vis is not None:
        for k in kpis:
            if k["label"].startswith("Website visitors"):
                k["current"] = vis
                k["approx"] = False
                k["live"] = True
    if live.get("appdb"):
        a = live["appdb"]
        if "trials" in a:
            set_biz("Free trials (active)", a["trials"])
        if "conversion" in a:
            set_biz("Trial → paid", a["conversion"])
    if live.get("demo"):
        dm = live["demo"]
        for f in funnel:
            if f["stage"].startswith("Demos booked"):
                f["value"] = dm["total"]
                f["hint"] = (f"{dm['booked_upcoming']} upcoming · "
                             f"{dm['completed']} completed · {dm['won']} won")
        for w in workstreams:
            if w["key"] == "demos":
                w["status"] = f"{dm['total']} demos · {dm['booked_upcoming']} upcoming"
                w["statusKind"] = "good" if dm["total"] else "bad"
                w["stats"] = [
                    {"k": "Booked (all)", "v": str(dm["total"])},
                    {"k": "Upcoming", "v": str(dm["booked_upcoming"])},
                    {"k": "Completed", "v": str(dm["completed"])},
                    {"k": "Won", "v": str(dm["won"])},
                ]
                w["blocker"] = "Follow-ups + card collection — convert completed demos to paying."

    # ---- trend history: auto deltas + sparklines from prior daily snapshots ----
    hist = load_json(HISTORY, {}) or {}
    prior = sorted(d for d in hist if d < today.isoformat())
    for b in business:
        series = [hist[d].get("business", {}).get(b["label"]) for d in prior]
        series = [x for x in series if isinstance(x, (int, float))]
        if series:
            b["prev"] = series[-1]      # auto delta vs last recorded value
        b["spark"] = (series + [b["value"]])[-8:]
    for k in kpis:
        series = [hist[d].get("kpis", {}).get(k["label"]) for d in prior]
        series = [x for x in series if isinstance(x, (int, float))]
        k["spark"] = (series + [k["current"]])[-8:]

    dev = build_dev(offline=offline)
    inbox = build_inbox(live, dev, actions)
    analytics = inp.get("analytics", {})
    if live.get("pherrors"):
        analytics = {"errors": live["pherrors"]["errors"],
                     "total": live["pherrors"]["total"], "live": True}

    note_live = ", ".join(n for n, on in sources.items() if on) or "none yet"
    data = {
        "meta": {
            "asOf": today.isoformat(),
            "owner": inp.get("owner", "Shane Mason, CPA"),
            "sample": bool(inp.get("sample", False)),
            "note": "Auto-generated by build_data.py — optional companion files supply "
                    "funnel data; business/KPI tiles pull live when keys are set.",
            "generatedAt": today.isoformat(),
            "liveSources": sources,
            "liveSummary": f"live: {note_live}",
        },
        "business": business,
        "weekly": inp.get("weekly", {}),
        "kpis": kpis,
        "funnel": funnel,
        "actions": actions,
        "workstreams": workstreams,
        "firms": firms,
        "conferences": conferences,
        "dev": dev,
        "inbox": inbox,
        "principles": inp.get("principles", []),
        "principles_people": inp.get("principles_people", []),
        "pulse": inp.get("pulse", []),
        "hiring": inp.get("hiring", {}),
        "support": inp.get("support", {}),
        "analytics": analytics,
        "calendar": load_json(CAL_CACHE, {}),
    }
    return data, dict(enriched=enriched, in_crm=in_crm, fpa=fpa, captured=captured,
                      firms=len(firms), opps=opportunities, drafts=drafts,
                      actions=len(actions))


def main():
    data, stats = derive()
    header = (
        "/* ============================================================\n"
        " * AUTO-GENERATED by dashboard/build_data.py — DO NOT EDIT BY HAND.\n"
        " * Edit dashboard/inputs.json, then run: python3 dashboard/build_data.py\n"
        " * ============================================================ */\n"
        "window.GEMIFI = "
    )
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(header)
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write(";\n")

    # record today's snapshot (idempotent per day) for tomorrow's deltas/sparklines
    hist = load_json(HISTORY, {}) or {}
    hist[data["meta"]["asOf"]] = {
        "business": {b["label"]: b["value"] for b in data["business"]},
        "kpis": {k["label"]: k["current"] for k in data["kpis"]},
        "funnel": {f["stage"]: f["value"] for f in data["funnel"]},
    }
    with open(HISTORY, "w", encoding="utf-8") as f:
        json.dump({d: hist[d] for d in sorted(hist)}, f, ensure_ascii=False, indent=2)

    print("✓ wrote dashboard/data.js")
    print(f"  captured={stats['captured']:,}  enriched={stats['enriched']:,}  "
          f"attio={stats['in_crm']}  fpa={stats['fpa']}")
    print(f"  firms={stats['firms']}  opportunities={stats['opps']}  "
          f"linkedin_drafts={stats['drafts']}  actions={stats['actions']}")
    print(f"  {data['meta']['liveSummary']}  (set keys to go live — see .env.example)")


if __name__ == "__main__":
    main()
