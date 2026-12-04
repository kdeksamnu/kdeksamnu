import string
import sys

def route_ticket(ticket_text: str) -> str:
    # 1. Lowercase and strip punctuation (like commas and periods)
    cleaned = ticket_text.lower().translate(str.maketrans("", "", string.punctuation))
    
    # 2. Build ticket_words from the cleaned text
    ticket_words = set(cleaned.split())
    
    security_keywords = {"password", "login", "auth", "reset", "account"}
    app_keywords = {"app", "mobile", "ios", "android"}
    billing_keywords = {"invoice", "charge", "refund", "card", "billing"}
    
    # 3. Check set intersections for robust whole-word matching
    if ticket_words & security_keywords:
        return "Category: Security & Access"
    elif ticket_words & app_keywords:
        return "Category: Mobile/App Support"
    elif ticket_words & billing_keywords:
        return "Category: Billing"
    
    return "Category: General"

if __name__ == "__main__":
    if len(sys.argv) > 1:
        sample_text = " ".join(sys.argv[1:])
    else:
        sample_text = "Password, password, password."
    
    print(f"Ticket: \"{sample_text}\"")
    print(f"-> Routed to: {route_ticket(sample_text)}")
