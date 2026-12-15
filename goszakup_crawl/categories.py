"""Procurement categories used to decide which announcements get full processing."""
import re

# MVP category: computers, office and network equipment, software.
# Matched against announcement titles and lot names (ru + kk word stems).
IT = re.compile(
    r"компьютер|ноутбук|принтер|мфу|монитор|сервер|картридж|оргтехник|программн|"
    r"сетев|коммутатор|маршрутизатор|планшет|проектор|\bIT\b|\bИТ\b|ИТ-|"
    r"компьютерлік|бағдарламалық",
    re.I,
)


def is_it(text: str) -> bool:
    return bool(IT.search(text or ""))
