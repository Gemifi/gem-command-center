#!/usr/bin/env python3
"""
Live-data connectors for the Command Center.

Each function returns a dict of metrics, or None if its key is missing or the
call fails. build_data.py calls these and falls back to inputs.json on None, so
the dashboard NEVER breaks when a credential is absent.

stdlib only (urllib) — no pip installs required. Secrets are read from the
environment; see .env.example for where to put them. We never print
secret values.
"""

import json
import os
import subprocess
import urllib.error
import urllib.parse
import urllib.request

# Active free trials, per the gem schema discovered 2026-06-26:
# trial state lives on tenants.subscription_status + subscription_expires_at.
TRIALS_SQL_DEFAULT = (
    "SELECT count(*) FROM tenants "
    "WHERE subscription_status::text ILIKE '%trial%' "
    "AND (subscription_expires_at IS NULL OR subscription_expires_at > now())"
)


def _pg_count(sql):
    """Run a read-only count via psql against $DATABASE_URL. None on failure."""
    url = os.environ.get("DATABASE_URL")
    if not url:
        return None
    try:
        r = subprocess.run(["psql", url, "-At", "-c", sql],
                           capture_output=True, text=True, timeout=20)
        out = (r.stdout or "").strip()
        return int(out) if r.returncode == 0 and out.isdigit() else None
    except Exception as e:
        print(f"  ! trials DB query failed ({type(e).__name__}); using manual value")
        return None

TIMEOUT = 20


# ---------------------------------------------------------------------------
# env loading: process env  ->  $GEMIFI_DASHBOARD_ENV  ->  dashboard/.env.local
# ---------------------------------------------------------------------------
def load_env():
    here = os.path.dirname(os.path.abspath(__file__))
    repo_root = os.path.dirname(here)
    candidates = [os.environ.get("GEMIFI_DASHBOARD_ENV"),
                  os.path.join(here, ".env.local"),
                  os.path.join(repo_root, ".env")]  # convenient but Drive-synced; relocate later
    for path in candidates:
        if not path or not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k, v = k.strip(), v.strip().strip('"').strip("'")
                # real process env wins; only fill what isn't already set
                if k and k not in os.environ:
                    os.environ[k] = v


def _get_json(url, headers=None, data=None, method=None):
    body = None
    headers = dict(headers or {})
    if data is not None:
        body = json.dumps(data).encode()
        headers.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read().decode())


# ---------------------------------------------------------------------------
# Stripe — paying users + MRR (computed from active subscriptions)
# ---------------------------------------------------------------------------
def stripe_metrics():
    key = (os.environ.get("STRIPE_API_KEY") or os.environ.get("STRIPE_AGENT_KEY")
           or os.environ.get("STRIPE_PRIVATE_KEY") or os.environ.get("STRIPE_SECRET_KEY"))
    if not key:
        return None
    try:
        headers = {"Authorization": f"Bearer {key}"}
        interval_to_month = {"day": 30, "week": 52 / 12, "month": 1, "year": 1 / 12}
        mrr_cents = 0.0
        customers = set()
        starting_after = None
        for _ in range(50):  # up to 5,000 subs
            qs = {"status": "active", "limit": 100}
            if starting_after:
                qs["starting_after"] = starting_after
            url = "https://api.stripe.com/v1/subscriptions?" + urllib.parse.urlencode(qs)
            page = _get_json(url, headers=headers)
            for sub in page.get("data", []):
                customers.add(sub.get("customer"))
                for it in sub.get("items", {}).get("data", []):
                    price = it.get("price") or {}
                    rec = price.get("recurring") or {}
                    amt = (price.get("unit_amount") or 0) * (it.get("quantity") or 1)
                    factor = interval_to_month.get(rec.get("interval"), 1)
                    count = rec.get("interval_count") or 1
                    mrr_cents += amt * factor / count
            if not page.get("has_more"):
                break
            starting_after = page["data"][-1]["id"]
        # active free trials = subscriptions currently in 'trialing'
        trials, starting_after = 0, None
        for _ in range(50):
            qs = {"status": "trialing", "limit": 100}
            if starting_after:
                qs["starting_after"] = starting_after
            url = "https://api.stripe.com/v1/subscriptions?" + urllib.parse.urlencode(qs)
            page = _get_json(url, headers=headers)
            trials += len(page.get("data", []))
            if not page.get("has_more"):
                break
            starting_after = page["data"][-1]["id"]
        # total customers (for context on the paying-users tile)
        cust_total, starting_after = 0, None
        for _ in range(50):
            qs = {"limit": 100}
            if starting_after:
                qs["starting_after"] = starting_after
            page = _get_json("https://api.stripe.com/v1/customers?" + urllib.parse.urlencode(qs),
                             headers=headers)
            cust_total += len(page.get("data", []))
            if not page.get("has_more"):
                break
            starting_after = page["data"][-1]["id"]
        return {"paying_users": len(customers), "mrr": round(mrr_cents / 100),
                "trials": trials, "customers": cust_total}
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read().decode()).get("error", {}).get("message", "")
        except Exception:
            msg = ""
        print(f"  ! stripe HTTP {e.code}: {msg or 'request rejected'} (using manual value)")
        return None
    except Exception as e:
        print(f"  ! stripe connector failed ({type(e).__name__}); using manual value")
        return None


# ---------------------------------------------------------------------------
# PostHog — unique website visitors / day (last 7 days)
# ---------------------------------------------------------------------------
def posthog_metrics():
    key = os.environ.get("POSTHOG_API_KEY")
    pid = os.environ.get("POSTHOG_PROJECT_ID")
    if not key or not pid:
        return None
    host = os.environ.get("POSTHOG_HOST", "https://us.posthog.com").rstrip("/")
    try:
        query = ("SELECT count(DISTINCT person_id) FROM events "
                 "WHERE event = '$pageview' AND timestamp > now() - INTERVAL 7 DAY")
        url = f"{host}/api/projects/{pid}/query/"
        res = _get_json(url, headers={"Authorization": f"Bearer {key}"},
                        data={"query": {"kind": "HogQLQuery", "query": query}})
        total = res["results"][0][0]
        return {"visitors_per_day": round(total / 7)}
    except Exception as e:
        print(f"  ! posthog connector failed ({type(e).__name__}); using manual value")
        return None


# ---------------------------------------------------------------------------
# Plausible — website visitors / day (avg over last 7 days)
# ---------------------------------------------------------------------------
def plausible_metrics():
    key = os.environ.get("PLAUSIBLE_API_KEY")
    site = os.environ.get("PLAUSIBLE_SITE_ID")
    if not key or not site:
        return None
    host = os.environ.get("PLAUSIBLE_HOST", "https://plausible.io").rstrip("/")
    try:
        qs = urllib.parse.urlencode({"site_id": site, "period": "7d", "metrics": "visitors"})
        url = f"{host}/api/v1/stats/aggregate?{qs}"
        res = _get_json(url, headers={"Authorization": f"Bearer {key}"})
        total = res["results"]["visitors"]["value"]
        return {"visitors_per_day": round(total / 7)}
    except Exception as e:
        print(f"  ! plausible connector failed ({type(e).__name__}); using manual value")
        return None


# ---------------------------------------------------------------------------
# Attio — live CRM pipeline counts (optional; overrides import-report snapshot)
# ---------------------------------------------------------------------------
def attio_metrics():
    key = os.environ.get("ATTIO_API_KEY") or os.environ.get("ATTIO_KEY")
    list_id = os.environ.get("ATTIO_PIPELINE_LIST_ID")
    if not key or not list_id:
        return None
    try:
        headers = {"Authorization": f"Bearer {key}"}
        url = f"https://api.attio.com/v2/lists/{list_id}/entries/query"
        total = 0
        offset = 0
        for _ in range(50):
            page = _get_json(url, headers=headers,
                             data={"limit": 500, "offset": offset})
            rows = page.get("data", [])
            total += len(rows)
            if len(rows) < 500:
                break
            offset += 500
        return {"in_crm": total}
    except Exception as e:
        print(f"  ! attio connector failed ({type(e).__name__}); using manual value")
        return None


# ---------------------------------------------------------------------------
# App DB — free trials (+ optional conversion) via Supabase/PostgREST
# Config-driven so it works the moment we know the table/filter; no schema
# guessing baked in. Set SUPABASE_URL + key + TRIALS_QUERY in the env file.
# ---------------------------------------------------------------------------
def app_db_metrics():
    # Postgres path (gem app DB): enable with TRIALS_DB_LIVE=1 once DATABASE_URL
    # points at PRODUCTION. Gated so the local dev DB (0 trials) can't show a wrong 0.
    if os.environ.get("TRIALS_DB_LIVE") == "1" and os.environ.get("DATABASE_URL"):
        n = _pg_count(os.environ.get("TRIALS_SQL", TRIALS_SQL_DEFAULT))
        if n is not None:
            return {"trials": n}

    base = os.environ.get("SUPABASE_URL") or os.environ.get("APP_DB_URL")
    key = (os.environ.get("SUPABASE_SERVICE_KEY") or os.environ.get("SUPABASE_KEY")
           or os.environ.get("APP_DB_KEY"))
    trials_q = os.environ.get("TRIALS_QUERY")  # e.g. "subscriptions?status=eq.trialing&select=id"
    if not base or not key or not trials_q:
        return None
    try:
        base = base.rstrip("/")
        headers = {"apikey": key, "Authorization": f"Bearer {key}",
                   "Prefer": "count=exact", "Range": "0-0"}
        req = urllib.request.Request(f"{base}/rest/v1/{trials_q}", headers=headers)
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            cr = r.headers.get("Content-Range", "")  # "0-0/123" or "*/123"
        total = int(cr.split("/")[-1]) if "/" in cr and cr.split("/")[-1].isdigit() else None
        out = {}
        if total is not None:
            out["trials"] = total
        conv = os.environ.get("TRIAL_CONVERSION")  # optional precomputed fraction, e.g. 0.27
        if conv:
            out["conversion"] = float(conv)
        return out or None
    except Exception as e:
        print(f"  ! app-db connector failed ({type(e).__name__}); using manual value")
        return None


# ---------------------------------------------------------------------------
# Attio Demo Pipeline — stage breakdown for the demo -> paid funnel
# ---------------------------------------------------------------------------
DEMO_OPEN_STAGES = {"Demo Booked", "Demo Completed", "Following Up", "Trial Started"}


def attio_demo_pipeline():
    key = os.environ.get("ATTIO_KEY") or os.environ.get("ATTIO_API_KEY")
    list_id = os.environ.get("ATTIO_DEMO_PIPELINE_LIST_ID")
    if not key or not list_id:
        return None
    try:
        url = f"https://api.attio.com/v2/lists/{list_id}/entries/query"
        hdr = {"Authorization": f"Bearer {key}"}
        by_stage, total, value, offset = {}, 0, 0.0, 0
        upcoming, followups = [], []
        for _ in range(20):
            page = _get_json(url, headers=hdr, data={"limit": 500, "offset": offset})
            rows = page.get("data", [])
            for e in rows:
                ev = e.get("entry_values", {})
                st = ev.get("stage") or []
                title = ((st[0].get("status") or {}).get("title") if st else None) or "Unstaged"
                by_stage[title] = by_stage.get(title, 0) + 1
                mv = ev.get("monthly_value") or []
                if title in DEMO_OPEN_STAGES and mv:
                    value += mv[0].get("currency_value") or mv[0].get("value") or 0
                rid = e.get("parent_record_id")
                ddate = (ev.get("demo_date") or [{}])[0].get("value")
                nfu = (ev.get("next_follow_up") or [{}])[0].get("value")
                if title == "Demo Booked" and ddate:
                    upcoming.append({"rid": rid, "date": ddate})
                if nfu:
                    followups.append({"rid": rid, "date": nfu})
            total += len(rows)
            if len(rows) < 500:
                break
            offset += 500
        # resolve names only for the small subset that surfaces in the inbox
        names = {}
        for rid in {x["rid"] for x in upcoming} | {x["rid"] for x in followups}:
            try:
                pr = _get_json(f"https://api.attio.com/v2/objects/people/records/{rid}", headers=hdr)
                names[rid] = ((pr.get("data", {}).get("values", {}).get("name") or [{}])[0]
                              .get("full_name") or "(unnamed)")
            except Exception:
                names[rid] = "(unnamed)"
        upcoming = sorted(({"name": names.get(x["rid"], "?"), "date": x["date"]} for x in upcoming),
                          key=lambda z: z["date"])
        followups = sorted(({"name": names.get(x["rid"], "?"), "date": x["date"]} for x in followups),
                           key=lambda z: z["date"])
        g = by_stage.get
        won = g("Won — Card Collected (Paying)", 0)
        return {
            "total": total, "by_stage": by_stage,
            "booked_upcoming": g("Demo Booked", 0),
            "completed": g("Demo Completed", 0),
            "won": won, "no_show": g("No-Show", 0), "lost": g("Lost", 0),
            "held": g("Demo Completed", 0) + g("Following Up", 0) + g("Trial Started", 0) + won,
            "opportunities": g("Following Up", 0) + g("Trial Started", 0),
            "pipeline_value": round(value),
            "upcoming": upcoming, "followups": followups,
        }
    except Exception as e:
        print(f"  ! demo pipeline connector failed ({type(e).__name__}); skipping")
        return None


LINEAR_PRIORITY = {0: "None", 1: "Urgent", 2: "High", 3: "Medium", 4: "Low"}


def linear_issues(team="Gemifi", limit=40):
    """Live Linear issues (started + todo) for the Dev tab. None if no key/failure."""
    key = (os.environ.get("LINEAR_API_KEY") or os.environ.get("LINEAR_API_TOKEN")
           or os.environ.get("LINEAR_TOKEN"))
    if not key:
        return None
    query = ("query($team:String!){issues(first:%d,orderBy:updatedAt,"
             "filter:{team:{name:{eq:$team}},state:{type:{in:[\"started\",\"unstarted\"]}}}){"
             "nodes{identifier title priority url state{name type} assignee{name} "
             "labels{nodes{name}}}}}" % limit)
    try:
        req = urllib.request.Request(
            "https://api.linear.app/graphql",
            data=json.dumps({"query": query, "variables": {"team": team}}).encode(),
            headers={"Authorization": key, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            body = json.loads(r.read().decode())
        nodes = (((body.get("data") or {}).get("issues") or {}).get("nodes")) or []
        out = []
        for n in nodes:
            state = n.get("state") or {}
            out.append({
                "id": n.get("identifier", "?"), "title": n.get("title", ""),
                "status": state.get("name", "—"), "statusType": state.get("type", ""),
                "priority": LINEAR_PRIORITY.get(n.get("priority", 0), "None"),
                "assignee": (n.get("assignee") or {}).get("name", "—"),
                "labels": [l["name"] for l in (n.get("labels") or {}).get("nodes", [])],
                "url": n.get("url", ""),
            })
        return out
    except Exception as e:
        print(f"  ! linear connector failed ({type(e).__name__}); using snapshot")
        return None


def posthog_errors():
    """Recent session errors (last 7d) grouped by issue, from PostHog error tracking."""
    key = os.environ.get("POSTHOG_API_KEY") or os.environ.get("POSTHOG_PERSONAL_API_KEY")
    pid = os.environ.get("POSTHOG_PROJECT_ID")
    if not key or not pid:
        return None
    host = os.environ.get("POSTHOG_HOST", "https://us.posthog.com").rstrip("/")
    # $exception_types / $exception_values are JSON-string arrays -> JSONExtractString(…, 1)
    hql = ("SELECT JSONExtractString(properties.$exception_types, 1) AS type, "
           "JSONExtractString(properties.$exception_values, 1) AS message, "
           "count() AS cnt, max(timestamp) AS last, "
           "arrayStringConcat(arrayFilter(x -> x != '', "
           "groupUniqArray(coalesce(tenant.properties.name, ''))), ', ') AS tenants "
           "FROM events WHERE event = '$exception' AND timestamp > now() - INTERVAL 7 DAY "
           "GROUP BY properties.$exception_issue_id, type, message ORDER BY cnt DESC LIMIT 10")
    try:
        res = _get_json(f"{host}/api/projects/{pid}/query/",
                        headers={"Authorization": f"Bearer {key}"},
                        data={"query": {"kind": "HogQLQuery", "query": hql}})
        rows = res.get("results", [])
        errors = [{"title": r[0] or "Error", "message": r[1] or "",
                   "count": r[2], "last": (r[3] or "")[:10],
                   "tenant": r[4] if len(r) > 4 else ""} for r in rows]
        return {"errors": errors, "total": sum(r[2] for r in rows)}
    except Exception as e:
        print(f"  ! posthog errors connector failed ({type(e).__name__}); skipping")
        return None


def buttondown_metrics():
    """Newsletter subscribers + emails sent from Buttondown."""
    key = (os.environ.get("BUTTONDOWN_KEY") or os.environ.get("BUTTONDOWN_API_KEY")
           or os.environ.get("BUTTONDOWN_TOKEN"))
    if not key:
        return None
    try:
        h = {"Authorization": f"Token {key}"}
        subs = _get_json("https://api.buttondown.email/v1/subscribers?type=regular", headers=h)
        emails = _get_json("https://api.buttondown.email/v1/emails", headers=h)
        return {"subscribers": subs.get("count", 0), "emails_sent": emails.get("count", 0)}
    except Exception as e:
        print(f"  ! buttondown connector failed ({type(e).__name__}); using manual value")
        return None


def all_metrics():
    """Load env, run every connector, return {source: metrics-or-None}."""
    load_env()
    return {
        "stripe": stripe_metrics(),
        "plausible": plausible_metrics(),
        "buttondown": buttondown_metrics(),
        "pherrors": posthog_errors(),
        "posthog": posthog_metrics(),
        "attio": attio_metrics(),
        "demo": attio_demo_pipeline(),
        "appdb": app_db_metrics(),
    }


if __name__ == "__main__":
    # quick connectivity check — prints metric values, never secrets
    for name, m in all_metrics().items():
        print(f"{name:8} -> {m if m is not None else 'no key / unavailable (manual fallback)'}")
