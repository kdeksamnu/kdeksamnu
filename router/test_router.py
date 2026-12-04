def route(ticket_text: str) -> str:
    text = ticket_text.lower()

    # ACCEPT: Tickets that mention an "invoice" AND at least one payment method ("credit card" or "payment").
    # REJECT: Tickets missing an invoice keyword, or tickets with an invoice that mention neither credit card nor payment.
    if "invoice" in text and ("credit card" in text or "payment" in text):
        return "billing"
    
    return "general"

# Test cases
tests = [
    ("Can you please send an invoice for my credit card?", "billing"),
    ("Here is the requested invoice and payment confirmation.", "billing"),
    ("I need help resetting my password.", "general"),
    ("I lost my invoice.", "general")
]

for ticket, expected in tests:
    result = route(ticket)
    print(f"Ticket: \"{ticket}\"")
    print(f"-> Routed to: {result} (Expected: {expected})\n")
