"""
WhatsApp Chat Parser.

Parses exported WhatsApp chat .txt files and extracts
cash/text-based expense transactions like:
  - "I paid ₹20 for tea"
  - "Spent 500 rs on groceries"
  - "Paid $50.00 to electrician"
  - "Bill was 1200"
"""

import re
from dataclasses import dataclass, field

from src.core.logging_config import get_logger
from src.schemas.expense import ChatExpense

logger = get_logger(__name__)

# WhatsApp message line pattern (handles multiple date formats)
# Format: "DD/MM/YY, HH:MM - Sender: Message"
# or:     "DD/MM/YYYY, HH:MM:SS am/pm - Sender: Message"
# or:     "[DD/MM/YY, HH:MM:SS] Sender: Message"
MESSAGE_PATTERNS = [
    # Standard WhatsApp format: DD/MM/YY, HH:MM - Sender: Message
    re.compile(
        r'^(\d{1,2}/\d{1,2}/\d{2,4}),?\s+(\d{1,2}:\d{2}(?::\d{2})?(?:\s*[AaPp][Mm])?)\s*[-–]\s*(.*?):\s*(.*)',
        re.MULTILINE,
    ),
    # Bracket format: [DD/MM/YY, HH:MM:SS] Sender: Message
    re.compile(
        r'^\[(\d{1,2}/\d{1,2}/\d{2,4}),?\s+(\d{1,2}:\d{2}(?::\d{2})?(?:\s*[AaPp][Mm])?)\]\s*(.*?):\s*(.*)',
        re.MULTILINE,
    ),
]

# Expense keywords (case-insensitive)
EXPENSE_KEYWORDS = [
    "paid", "spent", "cost", "bill", "bought", "purchased",
    "expense", "payment", "charged", "debited", "transferred",
    "send", "sent", "gave", "received",
]

# Amount extraction patterns
AMOUNT_PATTERNS = [
    # ₹500, ₹ 1,234.56
    re.compile(r'₹\s*([\d,]+\.?\d*)'),
    # Rs 500, Rs. 1234, rs 500
    re.compile(r'(?:Rs\.?|rs\.?)\s*([\d,]+\.?\d*)'),
    # INR 500
    re.compile(r'INR\s*([\d,]+\.?\d*)', re.IGNORECASE),
    # $50, $ 50.00
    re.compile(r'\$\s*([\d,]+\.?\d*)'),
    # USD 50
    re.compile(r'USD\s*([\d,]+\.?\d*)', re.IGNORECASE),
    # "paid 500", "spent 1200", etc. (amount after keyword)
    re.compile(r'(?:paid|spent|cost|bill|gave|sent|send|received|transferred)\s+(?:of\s+)?(?:[₹$]?\s*)?([\d,]+\.?\d*)', re.IGNORECASE),
    # "500 rupees", "1200 rs"
    re.compile(r'([\d,]+\.?\d*)\s*(?:rupees?|rs\.?|bucks)', re.IGNORECASE),
]


@dataclass
class ChatParseResult:
    """Result of parsing a WhatsApp chat file."""

    total_messages: int = 0
    expense_messages: int = 0
    expenses: list[ChatExpense] = field(default_factory=list)
    image_references: list[dict] = field(default_factory=list)


def parse_whatsapp_chat(chat_file_path: str) -> ChatParseResult:
    """
    Parse a WhatsApp exported chat file and extract expense transactions.

    Args:
        chat_file_path: Path to the _chat.txt file

    Returns:
        ChatParseResult with extracted expenses
    """
    result = ChatParseResult()

    try:
        with open(chat_file_path, "r", encoding="utf-8") as f:
            content = f.read()
    except UnicodeDecodeError:
        # Try latin-1 as fallback
        with open(chat_file_path, "r", encoding="latin-1") as f:
            content = f.read()

    # Parse all messages
    messages = _parse_messages(content)
    result.total_messages = len(messages)

    logger.info(f"Parsed {len(messages)} messages from chat file")

    for msg in messages:
        # Skip system messages
        if _is_system_message(msg["sender"]):
            continue

        # Check if message references an image (attached media)
        if _is_media_message(msg["message"]):
            result.image_references.append({
                "sender": msg["sender"],
                "date": msg["date"],
                "time": msg["time"],
                "message": msg["message"],
            })
            continue

        # Check if message contains expense information
        expense = _extract_expense(msg)
        if expense:
            result.expenses.append(expense)
            result.expense_messages += 1

    logger.info(
        f"Found {result.expense_messages} expense messages, "
        f"{len(result.image_references)} image references"
    )
    return result


def _parse_messages(content: str) -> list[dict]:
    """Parse raw chat text into structured message dicts."""
    messages = []

    for pattern in MESSAGE_PATTERNS:
        matches = pattern.findall(content)
        if matches:
            for match in matches:
                date, time, sender, message = match
                messages.append({
                    "date": date.strip(),
                    "time": time.strip(),
                    "sender": sender.strip(),
                    "message": message.strip(),
                })
            break  # Use the first pattern that works

    # If no pattern matched, try simple line-by-line fallback
    if not messages:
        messages = _fallback_parse(content)

    return messages


def _fallback_parse(content: str) -> list[dict]:
    """Fallback parser for non-standard chat formats."""
    messages = []
    for line in content.split("\n"):
        line = line.strip()
        if not line:
            continue
        # Try to find any date-like pattern at the start
        date_match = re.match(r'^(\d{1,2}/\d{1,2}/\d{2,4})', line)
        if date_match:
            messages.append({
                "date": date_match.group(1),
                "time": "",
                "sender": "Unknown",
                "message": line[date_match.end():].strip(" -:"),
            })
    return messages


def _is_system_message(sender: str) -> bool:
    """Check if the sender is a WhatsApp system message."""
    system_keywords = [
        "messages and calls are end-to-end encrypted",
        "created group",
        "added",
        "removed",
        "changed",
        "left",
        "security code",
    ]
    sender_lower = sender.lower()
    return any(kw in sender_lower for kw in system_keywords)


def _is_media_message(message: str) -> bool:
    """Check if message is a media attachment reference."""
    media_keywords = ["<media omitted>", "image omitted", "video omitted", "audio omitted",
                       "sticker omitted", ".jpg", ".jpeg", ".png", ".webp", "(file attached)"]
    msg_lower = message.lower()
    return any(kw in msg_lower for kw in media_keywords)


def _extract_expense(msg: dict) -> ChatExpense | None:
    """Try to extract an expense from a chat message."""
    message = msg["message"]
    msg_lower = message.lower()

    # Check if message contains expense-related keywords
    has_keyword = any(kw in msg_lower for kw in EXPENSE_KEYWORDS)

    # Check if message contains a currency symbol or amount pattern
    has_amount = bool(re.search(r'[₹$]|rs\.?|rupees?|inr|usd|\d+', msg_lower, re.IGNORECASE))

    if not (has_keyword and has_amount):
        return None

    # Extract amount
    amount = _extract_amount(message)
    if amount is None or amount <= 0:
        return None

    # Determine currency
    currency = "INR"
    if "$" in message or "usd" in msg_lower:
        currency = "USD"

    # Extract description (the rest of the message after removing amount/currency)
    description = _extract_description(message)

    # Determine payment mode
    payment_mode = "Cash"
    digital_keywords = ["upi", "gpay", "phonepe", "paytm", "online", "card", "neft", "imps", "transfer"]
    if any(kw in msg_lower for kw in digital_keywords):
        payment_mode = "Digital"

    return ChatExpense(
        sender=msg["sender"],
        timestamp=f"{msg['date']} {msg['time']}".strip(),
        message=message,
        amount=amount,
        currency=currency,
        description=description,
        payment_mode=payment_mode,
        confidence=0.75,
    )


def _extract_amount(text: str) -> float | None:
    """Extract monetary amount from text using multiple patterns."""
    for pattern in AMOUNT_PATTERNS:
        match = pattern.search(text)
        if match:
            try:
                amount_str = match.group(1).replace(",", "")
                amount = float(amount_str)
                if 0 < amount < 10_000_000:  # Sanity check: up to 1 crore
                    return amount
            except (ValueError, IndexError):
                continue
    return None


def _extract_description(text: str) -> str:
    """Extract description from message by removing amount/currency patterns."""
    desc = text
    # Remove currency and amount patterns
    desc = re.sub(r'[₹$]\s*[\d,]+\.?\d*', '', desc)
    desc = re.sub(r'(?:Rs\.?|rs\.?|INR|USD)\s*[\d,]+\.?\d*', '', desc, flags=re.IGNORECASE)
    desc = re.sub(r'[\d,]+\.?\d*\s*(?:rupees?|rs\.?)', '', desc, flags=re.IGNORECASE)
    # Remove common keywords
    desc = re.sub(r'\b(?:paid|spent|cost|gave|sent)\b', '', desc, flags=re.IGNORECASE)
    # Clean up
    desc = re.sub(r'\s+', ' ', desc).strip(" -,.:;")
    return desc if len(desc) > 2 else text[:100]
