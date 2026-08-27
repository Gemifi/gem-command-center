# Post-Demo Sequences — Paste-Ready Copy for Attio

**Last updated: June 24, 2026**
**This file:** `strategy/templates/post-demo-sequences-attio.md`
**Build steps:** `strategy/templates/attio-post-demo-buildout.md` (§3)
**Source prose:** `strategy/templates/post-demo-followup.md`

> The 8 emails (2 sequences × 4 steps), tokenized for Attio's sequence builder. Paste each into the matching step.

**Legend**
- `{{field}}` = **Attio variable** — insert via the variable picker; auto-fills from the People record. Available: `{{first_name}}`, `{{unique_hook}}`, `{{client_scenario}}`, `{{firm_type}}`, `{{agreed_next_step}}`.
- `[bracket]` = **manual fill before send** — not a CRM field (e.g., the advisor's *client's* name, the firm name, the two demo callbacks). Only appears in **Step 1**, which is a manual/approval send anyway.
- Set links (trust page, resource) **once** in the sequence — same for every recipient.

---

## SEQUENCE A — `Post-Demo · Independent RIA`
*(Firm type = Independent RIA or CPA firm)*

### Step 1 — Day 0 — **MANUAL SEND**
**Subject:** Your Gemifi demo — and putting your client's data in it

Hi {{first_name}},

Thanks for the time yesterday. The piece that stuck with me: {{unique_hook}}. That's exactly what Gemifi is built for.

Quick recap of what we walked through:

- [workflow #1 they reacted to]
- [workflow #2]

The fastest way to know if it fits your practice is to try it on your own data, not my sample. Send me a de-identified custodian export for one real client (E-Trade, Shareworks, Carta — messy is fine) and I'll import it and send back the structured records plus the planning view, usually within [X] business days. Then you're looking at your client, not a demo account.

[Reply with the file, or want to grab 30 minutes next week to go through it together?]

Security & compliance overview: [trust page link]

Talk soon,
Shane

Shane Mason, CPA · Founder, Gemifi

### Step 2 — +3 days — auto
**Subject:** Re: Your Gemifi demo

Hi {{first_name}},

Circling back on loading one of your real client files into Gemifi — still happy to do it whenever you've got a de-identified export handy. No rush; just didn't want it to slip.

Shane

### Step 3 — +4 days (Day 7) — auto
**Subject:** A resource for your equity-comp clients

Hi {{first_name}},

No ask here — just something useful. Most advisors underestimate how often an AMT or cost-basis issue is hiding in a client's equity history; here's a short read on what to look for: [resource link].

Given {{client_scenario}}, it may be relevant. Whenever you want to see how it plays out on your own client data, send a de-identified file and I'll turn it around.

Shane

### Step 4 — +7 days (Day 14) — auto
**Subject:** Should I close the loop?

Hi {{first_name}},

I don't want to keep nudging if the timing isn't right — totally fine to say "not now" and I'll check back down the road.

If it is worth a look, the quickest next step is still one real (de-identified) client file, and I'll show you your own data in Gemifi. Either way, a one-line reply and I'll respect it.

Thanks again,
Shane

---

## SEQUENCE B — `Post-Demo · Captive/BD`
*(Firm type = Captive / BD)*

### Step 1 — Day 0 — **MANUAL SEND**
**Subject:** Your Gemifi demo — and the fastest path to using it at [firm]

Hi {{first_name}},

Thanks for the time yesterday — {{unique_hook}}. You clearly have the clients this is built for.

One honest note on logistics, because it'll save you time: at a firm like [firm], the home office generally has to clear an outside vendor before you can use it with client data — even more so since the SEC's 2024 Reg S-P vendor rules. The good news is we're built for that review, and the fastest path is usually advisor-initiated.

Here's where we stand:

- **SOC 2 Type I** complete (Jan 2026).
- A full security/compliance packet ready — DPA with the required ≤72-hour breach notice, pen-test summary, infosec program, IR and BCP/DR docs, encryption and access-control overviews, subprocessor list.
- Any questionnaire your firm sends, we return within **48 hours**.

If you open an **"outside vendor / non-firm technology" review** with your compliance/risk team, they'll send a security questionnaire and I'll handle all of it. Want me to send a short blurb you can forward internally to kick it off?

Thanks again — this is the kind of planning problem we're built around.

Shane

Shane Mason, CPA · Founder, Gemifi
[trust page link]

### Step 2 — +3 days — auto
**Subject:** Re: Your Gemifi demo

Hi {{first_name}},

Circling back — if it's easier to start on the compliance side, just say the word and I'll send the short, forwardable blurb to kick off your firm's outside-vendor review. We turn their questionnaire around in 48 hours.

Shane

### Step 3 — +4 days (Day 7) — auto
**Subject:** Making the vendor review easy for your firm

Hi {{first_name}},

No ask — just a heads-up that we keep a public trust page your compliance team can self-serve: security overview, subprocessor list, and our DPA template with the ≤72-hour breach clause the Reg S-P rules now require. [trust page link]

Given {{client_scenario}}, the clients are clearly there — happy to make the approval part painless whenever you're ready.

Shane

### Step 4 — +7 days (Day 14) — auto
**Subject:** Should I close the loop?

Hi {{first_name}},

I don't want to keep nudging if the timing — or the firm-approval path — isn't right just now. Totally fine to say "not yet" and I'll check back.

If it is worth moving on, one reply and I'll send the forwardable blurb to start your firm's vendor review. Either way, thanks for the time.

Shane

---

## RELATED DOCS
- `strategy/templates/attio-post-demo-buildout.md` — where these get pasted (§3)
- `strategy/templates/post-demo-followup.md` — the cadence + rationale
- `strategy/trust-packet-checklist.md` — what Sequence B's links point to
