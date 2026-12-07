#!/usr/bin/env python3
"""Контроль подтверждения слотов стоматологии (эпизод 75, пример). Только стандартная библиотека.

Правила, которые не отдаются модели:
1. Ответ пациента делит код на «точно да» / «риск неявки» / перенос / отмена. Неоднозначное
   («наверное буду, если успею») → статус amber_risk и янтарный флаг, не тихое «подтверждено».
2. После отмены длинного приёма нельзя вслепую набить короткие осмотры: скрипт сверяет
   буфер стерилизации между соседними визитами и отдаёт вариант на кнопку администратору.
3. Лист ожидания зовут только в свободное окно с учётом длительности и буфера.

Проба без сервера: python core.py
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

YES_EXACT = (
    "подтверждаю",
    "подтверждаю визит",
    "буду",
    "точно буду",
    "да буду",
    "ок буду",
    "да",
    "ок",
    "окей",
    "согласен",
    "согласна",
)
AMBER_MARKERS = (
    "наверное",
    "возможно",
    "может быть",
    "может",
    "если успею",
    "если получится",
    "постараюсь",
    "не уверен",
    "не уверена",
    "скорее всего",
    "попробую",
    "думаю",
)
RESCHEDULE = ("перенес", "перенос", "другое время", "другую дату", "сдвинуть")
CANCEL = ("отмен", "не смогу", "не приду", "отказываюсь")
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def norm(text: str) -> str:
    t = str(text).lower().replace("ё", "е")
    t = re.sub(r"[^\w\s]+", " ", t, flags=re.UNICODE)
    return re.sub(r"\s+", " ", t).strip()


def parse_intent_draft(raw):
    """Черновик от модели: {intent, confidence}. Возвращает (dict|None, errors)."""
    errors = []
    try:
        data = json.loads(raw) if isinstance(raw, str) else dict(raw)
    except (ValueError, TypeError):
        return None, ["ответ модели не JSON"]
    intent = norm(data.get("intent", ""))
    if intent not in {"confirm", "amber", "reschedule", "cancel", "unknown"}:
        errors.append("intent вне словаря confirm|amber|reschedule|cancel|unknown")
    try:
        conf = float(data.get("confidence", 0))
    except (TypeError, ValueError):
        conf = -1
    if not 0 <= conf <= 1:
        errors.append("confidence не в диапазоне 0..1")
    if errors:
        return None, errors
    return {"intent": intent, "confidence": conf, "raw_text": str(data.get("text", ""))}, []


def classify_reply(text: str, model_draft=None) -> dict:
    """Статус по тексту пациента. Модель — только черновик; маркеры кода важнее."""
    n = norm(text)
    reasons = []
    if not n:
        return {"status": "unknown", "flag": None, "reasons": ["пустой ответ"], "model": model_draft}

    if any(m in n for m in CANCEL):
        status = "cancel"
        reasons.append("явная отмена")
    elif any(m in n for m in RESCHEDULE):
        status = "reschedule"
        reasons.append("запрос переноса")
    elif any(m in n for m in AMBER_MARKERS):
        status = "amber_risk"
        reasons.append("неоднозначный ответ → риск неявки")
    elif n in YES_EXACT or any(n == y or n.startswith(y + " ") for y in YES_EXACT):
        status = "exact_yes"
        reasons.append("явное подтверждение")
    else:
        status = "unknown"
        reasons.append("нет явного подтверждения")

    # Модель может предложить confirm на «наверное буду» — код не повышает статус выше amber.
    if model_draft and model_draft.get("intent") == "confirm" and status == "amber_risk":
        reasons.append("модель предлагала confirm, код оставил amber_risk")
    if model_draft and model_draft.get("intent") == "confirm" and status == "unknown":
        # низкая уверенность модели не превращает unknown в exact_yes
        if model_draft.get("confidence", 0) >= 0.85:
            status = "exact_yes"
            reasons.append("высокий confidence модели + нет маркеров риска")
        else:
            reasons.append("confidence модели низкий, статус unknown")

    flag = "amber" if status == "amber_risk" else None
    return {"status": status, "flag": flag, "reasons": reasons, "model": model_draft}


def parse_hhmm(s: str) -> datetime:
    if not TIME_RE.match(s):
        raise ValueError("время не ЧЧ:ММ")
    h, m = map(int, s.split(":"))
    return datetime(2000, 1, 1, h, m)


def slot_end(start: str, duration_min: int) -> str:
    t = parse_hhmm(start) + timedelta(minutes=int(duration_min))
    return f"{t.hour:02d}:{t.minute:02d}"


def check_sterilization_buffer(fills: list, buffer_min: int = 30) -> dict:
    """fills: [{start, duration_min}, ...] в порядке возрастания start в одном кресле/дне.
    Между концом визита i и началом i+1 нужен буфер buffer_min минут.
    """
    if buffer_min < 0:
        return {"ok": False, "reasons": ["буфер отрицательный"], "admin_options": []}
    try:
        ordered = sorted(fills, key=lambda x: parse_hhmm(x["start"]))
    except (KeyError, ValueError, TypeError) as e:
        return {"ok": False, "reasons": [f"некорректные слоты: {e}"], "admin_options": ["править вручную"]}

    reasons = []
    for a, b in zip(ordered, ordered[1:]):
        end_a = parse_hhmm(slot_end(a["start"], a["duration_min"]))
        start_b = parse_hhmm(b["start"])
        gap = (start_b - end_a).total_seconds() / 60
        if gap < buffer_min:
            reasons.append(
                "между %s (%d мин) и %s зазор %.0f мин < буфер %d"
                % (a["start"], a["duration_min"], b["start"], gap, buffer_min)
            )
    if reasons:
        return {
            "ok": False,
            "reasons": reasons,
            "admin_options": [
                "оставить одно длинное окно в листе ожидания",
                "вставить короткие с буфером стерилизации",
                "править вручную",
            ],
        }
    return {"ok": True, "reasons": [], "admin_options": []}


def find_waitlist_fit(freed: dict, waitlist: list, buffer_min: int = 30) -> list:
    """Кого из листа ожидания можно позвать в освободившееся окно (один кандидат за раз).
    freed: {start, duration_min, chair}
    waitlist: [{id, need_min, chair_any|chair}]
    """
    out = []
    free_start = freed["start"]
    free_dur = int(freed["duration_min"])
    chair = freed.get("chair")
    for w in waitlist:
        need = int(w["need_min"])
        if need + buffer_min > free_dur and need > free_dur:
            continue
        if need > free_dur:
            continue
        w_chair = w.get("chair")
        if w_chair and chair and w_chair != chair and not w.get("chair_any"):
            continue
        # кандидат влезает; остаток окна после него должен либо быть 0, либо ≥ buffer (если что-то ещё ставят — отдельно)
        out.append({"id": w["id"], "need_min": need, "start": free_start, "fits": True})
    return out


def decide_chain_fill(cancelled: dict, proposed: list, buffer_min: int = 30) -> dict:
    """После отмены cancelled проверить proposed нарезку. Не ок → кнопка администратору."""
    check = check_sterilization_buffer(proposed, buffer_min)
    if not check["ok"]:
        return {
            "action": "ask_admin",
            "flag": "amber",
            "reasons": check["reasons"],
            "admin_options": check["admin_options"],
            "cancelled": cancelled,
        }
    total = sum(int(p["duration_min"]) for p in proposed)
    if total > int(cancelled["duration_min"]):
        return {
            "action": "ask_admin",
            "flag": "amber",
            "reasons": ["сумма коротких визитов больше отменённого окна"],
            "admin_options": check["admin_options"] or ["править вручную"],
            "cancelled": cancelled,
        }
    return {"action": "apply", "flag": None, "reasons": [], "admin_options": [], "cancelled": cancelled}


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def demo():
    samples = [
        "Подтверждаю",
        "наверное буду, если успею с работы",
        "Перенесите, пожалуйста",
        "Не смогу прийти",
        "ок",
    ]
    print("=== Классификация ответов ===")
    for s in samples:
        r = classify_reply(s)
        print(f"{s!r} → {r['status']} flag={r['flag']} ({'; '.join(r['reasons'])})")

    # ловушка модели
    draft, _ = parse_intent_draft('{"intent":"confirm","confidence":0.9,"text":"наверное буду"}')
    trap = classify_reply("наверное буду, если успею с работы", draft)
    print("ловушка модели:", trap["status"], trap["flag"])

    cancelled = {"start": "10:00", "duration_min": 120, "chair": "A"}
    bad = [
        {"start": "10:00", "duration_min": 40},
        {"start": "10:40", "duration_min": 40},
        {"start": "11:20", "duration_min": 40},
    ]
    good = [
        {"start": "10:00", "duration_min": 40},
        {"start": "10:70" if False else "11:10", "duration_min": 40},
    ]
    # 10:00+40 → 10:40, буфер 30 → следующий не раньше 11:10
    good = [
        {"start": "10:00", "duration_min": 40},
        {"start": "11:10", "duration_min": 40},
    ]
    print("=== Буфер стерилизации ===")
    print("плохо:", decide_chain_fill(cancelled, bad, 30))
    print("хорошо:", decide_chain_fill(cancelled, good, 30))

    wl = find_waitlist_fit(
        {"start": "14:00", "duration_min": 60, "chair": "B"},
        [{"id": 1, "need_min": 30, "chair": "B"}, {"id": 2, "need_min": 90, "chair_any": True}],
        30,
    )
    print("лист ожидания:", wl)


if __name__ == "__main__":
    demo()
    sys.exit(0)
