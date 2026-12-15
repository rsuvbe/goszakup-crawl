"""Mask personal data in text before it is stored in the public data branch.

Tech specs sometimes contain a contact person's e-mail, phone or IIN.
Organization identifiers (BIN) are public and kept: in a BIN the 5th digit is
4, 5 or 6 (legal-entity type), so its "day" part is 40-69 and never a valid
date, while an IIN starts with a birth date YYMMDD followed by a 1-6 digit.
Names cannot be detected reliably with regexes and are not masked.
"""
import re

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"(?<![\d])(?:\+?7|8)[\s(-]*\d{3}[\s)-]*\d{3}[\s-]*\d{2}[\s-]*\d{2}(?![\d])")
TWELVE_DIGITS = re.compile(r"(?<!\d)\d{12}(?!\d)")


def is_iin(number: str) -> bool:
    month, day, century = int(number[2:4]), int(number[4:6]), number[6]
    return 1 <= month <= 12 and 1 <= day <= 31 and century in "123456"


def redact(text: str) -> str:
    text = EMAIL.sub("[email]", text)
    text = PHONE.sub("[телефон]", text)
    return TWELVE_DIGITS.sub(lambda m: "[ИИН]" if is_iin(m.group()) else m.group(), text)
