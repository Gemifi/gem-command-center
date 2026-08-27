# Post-Demo Follow-Up — Email Templates & Workflow

**Last updated: June 22, 2026**
**This file:** `strategy/templates/post-demo-followup.md`
**Build-out runbook:** `strategy/templates/attio-post-demo-buildout.md` (Attio + Granola setup)

> **The thesis:** The demo doesn't close — the *follow-up* does. The single highest-converting post-demo move is not "let's book a next call," it's **"send me one real client file and I'll put their data in Gemifi for you."** That turns an abstract demo into the advisor looking at *their own client*, and it exercises Gemifi's strongest workflow (messy custodian file → structured grant/action records → tax-aware planning). Everything below is built around that one offer.
>
> Branch on advisor type. An **independent RIA** can adopt directly — drive to a working session on real data. A **captive / broker-dealer advisor** hits firm approval first — their follow-up hands off into the champion play (`firm-approval-playbook.md`) and the Trust Packet (`trust-packet-checklist.md`). Sending a captive advisor a "start your trial" email is a wasted touch.

---

## A. SEQUENCE AT A GLANCE

| When | Touch | Goal | Skip if… |
|---|---|---|---|
| **T+0** (same day, within 4 hrs) | The recap email (Section C) | Thank, recap the *specific* moment that landed, make the one ask | — |
| **T+2–3** | Soft bump / resource (Section D.1) | Re-surface the ask, add one piece of value | They already replied / sent a file |
| **T+7** | Value-add nudge (Section D.2) | Give before asking — a relevant resource tied to their client situation | They're already in a trial/working session |
| **T+14** | The honest close (Section D.3) | Get a yes/no/not-now so the pipeline stays clean | They're actively moving |
| **T+30+** | Nurture (newsletter + occasional 1:1) | Stay warm; re-engage on a trigger (vest, deadline, new hire) | They opted out |

**Rule of thumb:** stop the sequence the moment they take the action. Move them to the relevant next workflow (onboarding, working session, or firm-approval) and out of the chase cadence.

---

## B. BEFORE YOU SEND (every time)

1. **Log the demo in Attio** — contact, firm, firm *type* (independent RIA vs. captive/BD vs. CPA), date, and the **one client scenario** they described. That scenario is the hook for every later touch.
2. **Capture the moment that landed.** What made them lean in — the AMT catch? The concentration view? The import speed? The same-day email references it by name.
3. **Pick the branch:** Independent → Section C, Variant A. Captive/BD → Variant B (and log in `firm-approval-tracker.csv`, not just Attio).
4. **Confirm the SOC 2 status line** is still accurate before pasting it ("Type I complete"; do not mention Type II, which has not started).
5. **Have the links ready:** trust page, the relevant one-pager/resource, and the agreed next-step link (calendar, trial, or file-drop).
6. **Outward-facing send rule:** Shane sends, or the Gmail tool sends **with explicit per-send approval**. Nothing goes out unconfirmed.

---

## C. THE SAME-DAY RECAP EMAIL (T+0)

### Variant A — Independent RIA (can adopt directly)

**Subject:** Your Gemifi demo — and putting [client first name]'s data in it

Hi [First name],

Thanks for the time today. The piece that stuck with me was [specific callback — e.g., *"the AMT exposure on your client's ISO exercise — exactly the kind of thing that's easy to miss when the equity history and the 1040 live in different places"*]. That's the whole reason Gemifi exists.

Quick recap of what we walked through:

- [Workflow #1 they reacted to — e.g., importing a messy Shareworks export into clean grant/action records]
- [Workflow #2 — e.g., the concentration view across grants + outside holdings]

Here's the fastest way to know if this fits your practice: **try it on your own data, not my sample.** Send me a de-identified custodian export for one real client (E-Trade, Shareworks, Carta — messy is fine), and I'll import it and send back the structured records plus the planning view, usually within [X] business days. Then you're looking at your client, not a demo account.

[**One** clear next step — pick one: *"Want to grab 30 minutes next week to go through it together?"* / *"Reply with the file and I'll take it from there."*]

A couple of resources in the meantime:

- Security & compliance overview: [trust page link]
- [One relevant resource — one-pager, a use-case write-up, or pricing if discussed]

Talk soon,

Shane

Shane Mason, CPA
Founder, Gemifi
[trust page link]

---

### Variant B — Captive / Broker-Dealer advisor (firm approval first)

**Subject:** Your Gemifi demo — and the fastest path to using it at [firm]

Hi [First name],

Thanks for the time today — [specific callback to the client situation they raised]. You clearly have the clients this is built for.

One honest note on logistics, because it'll save you time: at a firm like [firm], the home office generally has to clear an outside vendor before you can use it with client data — even more so since the SEC's 2024 Reg S-P vendor rules. The good news is we're built for exactly that review, and the fastest path is usually **advisor-initiated**.

Here's where we stand so you have the real picture:

- **SOC 2 Type I** complete (Jan 2026).
- We keep a full security/compliance packet ready — DPA with the required ≤72-hour breach notice, pen-test summary, infosec program, IR and BCP/DR docs, encryption and access-control overviews, subprocessor list.
- Any questionnaire your firm sends, we return within **48 hours**.

If you open an **"outside vendor / non-firm technology" review** with your compliance/risk team, they'll send a security questionnaire and I'll handle all of it. I can send you a short blurb you can forward internally to kick it off — want me to?

In parallel, if it's allowed at your firm, I'm happy to import a **de-identified** sample client file so you can see your own data in Gemifi while the review runs.

Thanks again — this is the kind of planning problem we're built around.

Shane

Shane Mason, CPA
Founder, Gemifi
[trust page link]

---

### Short version (LinkedIn DM / text — either branch)

> Really enjoyed the walkthrough today — [one-line callback to their client situation]. Fastest way to see if it fits: send me a de-identified custodian file for one real client and I'll put their data in Gemifi so you're looking at your own case, not my sample. Want to do that, or grab 30 min next week?
>
> *(Captive advisors, swap the last line for:)* The one wrinkle is firm approval — happy to send a short blurb you can forward to compliance to start the outside-vendor review. We turn their questionnaire around in 48 hrs.

---

## D. THE FOLLOW-UP TOUCHES

### D.1 — Soft bump (T+2–3, if no reply)

**Subject:** Re: Your Gemifi demo

Hi [First name],

Circling back on the offer to load one of your real client files into Gemifi — still happy to do it whenever you've got a de-identified export handy. No rush; just didn't want it to get buried.

[If captive: *"And if it's easier to start with the compliance side, say the word and I'll send the forwardable blurb for your firm's vendor review."*]

Shane

### D.2 — Value-add nudge (T+7, give before asking)

**Subject:** [Relevant hook tied to their client situation]

Hi [First name],

Thought of you — [share one genuinely useful thing tied to the client scenario from the demo: a short explainer, a deadline they should watch, a relevant newsletter issue]. No ask attached.

Whenever you want to see how this plays out on your actual client data, the offer stands — send a file and I'll turn it around.

Shane

### D.3 — The honest close (T+14)

**Subject:** Should I close the loop?

Hi [First name],

I don't want to keep nudging if the timing isn't right. Totally fine to say "not now" — I'll just check back down the road.

If it *is* worth a look, the quickest next step is still one real (de-identified) client file, and I'll show you your own data in Gemifi. Either way, a one-line reply and I'll respect it.

Thanks again for the time,

Shane

---

## E. BRANCHING LOGIC

```
Demo done
   │
   ├─ Independent RIA / CPA firm ──► Variant A
   │        │
   │        ├─ Sends a file ──► Import + working session ──► trial/onboarding (exit cadence)
   │        └─ No reply ──► D.1 → D.2 → D.3 → nurture
   │
   └─ Captive / BD advisor ──► Variant B
            │
            ├─ Opens vendor review ──► firm-approval-playbook.md (champion play)
            │                          + log in firm-approval-tracker.csv
            └─ No movement ──► D.1 (compliance-blurb angle) → D.2 → D.3 → nurture
```

---

## F. TRACKING

> **Build-out:** `strategy/templates/attio-post-demo-buildout.md` operationalizes this cadence in Attio (fed by Granola) — reuses the existing `Demo'd Gemifi` stage and conference-list follow-up fields, and covers what Claude can automate via MCP vs. what's set up in the Attio UI.

- **Demo pipeline:** log every demo + follow-up touch in **Attio** (CRM). Stage moves: Demo'd → File requested → Trial/working session → Firm review → Won/Lost/Nurture.
- **Firm-approval branch:** captive advisors who open a review go in **`firm-approval-tracker.csv`** as well, so the compliance turnaround clock is visible.
- **Stop-the-chase discipline:** when an advisor takes the action, exit the cadence and move them to the next workflow. The sequence is for non-responders only.

---

## RELATED DOCS

- `strategy/product-use-case-map.md` — anchor every recap to a real workflow; don't invent capabilities
- `strategy/firm-approval-playbook.md` — where captive advisors go after Variant B
- `strategy/trust-packet-checklist.md` — the evidence bundle Variant B references
- `strategy/templates/nwm-advisor-response.md` — the captive champion-recruiting reply
- `strategy/firm-approval-tracker.csv` — log captive-advisor firm reviews here
