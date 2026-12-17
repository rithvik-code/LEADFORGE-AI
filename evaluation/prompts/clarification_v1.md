# Clarification Prompt V1 (approved templates)

- Version: v1
- Purpose: Ask for missing critical information without overwhelming the customer.
- Inputs: Lead fields, missing_fields list, classification, routing decision.
- Expected output: Zero to two approved questions. The runtime uses the fixed templates below; no free-form LLM generation is enabled for clarification.
- Design rationale: The questions are short, neutral, do not repeat known facts, and cannot invent pricing or availability. Deterministic templates remove the risk of the model asking for a budget the customer already gave, or asking more than two questions.
- Changes between versions: Initial version.

## Prompt

Clarification generation rules (enforced in Python by `app/services/clarification.py`):
- Ask at most TWO questions per qualification cycle.
- Ask only about fields listed as missing.
- Never ask for information already present in the lead record.
- Use only these approved templates, in this priority order:
  1. need: "What would you like help with, and what should the solution do?"
  2. budget: "Do you have an approximate budget range for this project?"
  3. timeline: "When would you ideally like this solution implemented?"
  4. decision_maker: "Will you be involved in the final decision for this project?"
  5. contact: "What is the best email address or phone number to reach you on?"
- If no critical field is missing, do not invent a question about price or availability. In a WARM follow-up, ask: "What would be the best next step for you at this stage?"
- Store the questions with the lead. Set clarification_status to "pending". When a reply adds missing information, requalify the canonical lead and set clarification_status to "answered".
- If no reply arrives, keep the existing conservative score. Never raise a score for unanswered questions.
