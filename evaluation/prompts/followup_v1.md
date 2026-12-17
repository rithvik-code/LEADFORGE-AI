# Follow-up Prompt V1 (approved templates)

- Version: v1
- Purpose: Produce safe, personalised follow-up messages for HOT and WARM leads.
- Inputs: Lead name, source, extracted need, budget, currency, timeline, clarification questions, configured booking URL.
- Expected output: One short outbound message built by fixed Python templates in `app/services/actions.py`. Delivery is simulated by default and labelled `[SIMULATED ...]`.
- Design rationale: Follow-ups are customer-facing. Deterministic templates guarantee that pricing, appointment availability, discounts, staffing and delivery commitments are never invented. The message may only refer to facts stored on the lead. A pluggable delivery adapter allows real email or WhatsApp sandbox delivery later without changing the workflow.
- Changes between versions: Initial version.

## Prompt

Approved follow-up rules (enforced in Python):
- HOT / consultation invitation:
  - Greet by first name if known, otherwise "Hello,".
  - Refer to the stored need, stated budget and stated timeline only when present.
  - Invite the customer to a short consultation.
  - Include the configured BOOKING_URL. Do not state or imply specific available slots, response times or guaranteed outcomes.
  - If BOOKING_URL is empty, ask the customer to reply with a time that suits them; do not invent a link.
- WARM / clarification follow-up:
  - Greet by first name if known.
  - Refer to the stored need only when present.
  - Include one or two approved clarification questions from clarification_v1. Ask no more than two.
  - If nothing is missing, ask "What would be the best next step for you at this stage?"
- COLD:
  - No message. Park for low-touch nurture.
- HUMAN REVIEW / SENSITIVE:
  - No automated message. A human decides the next step.
- OPTED OUT:
  - No message under any circumstance.
- Global constraints:
  - Never mention a price, discount, discount percentage, deadline, guarantee, client name or appointment slot that is not stored on the lead or configured by the operator.
  - Label every generated message with "[SIMULATED EMAIL]" or "[SIMULATED INSTAGRAM DM]" while the simulated adapter is active.
  - Maximum three automated messages per lead (MAX_AUTOMATED_MESSAGES, default 3). Every attempt is stored.
  - Use deterministic idempotency keys (`lead:{lead_id}:auto:{n}`) and retry a failed message in place; never create a duplicate message or lead.
  - A human may approve or trigger simulated sending from the Conversations page when AUTO_SEND_FOLLOWUPS is false.

Example HOT message (facts from lead):
"[SIMULATED EMAIL] Hi Rahul, thank you for reaching out to LEADFORGE about your requirement for AI chatbot. We have noted your stated budget of 80000 INR. We have also noted your timeline: within 2 weeks. A short consultation is the best next step to understand the scope together. You can choose a time that works for you here: <BOOKING_URL> If the link does not open, reply with a time that suits you."
