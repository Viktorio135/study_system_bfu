from __future__ import annotations

import re
from dataclasses import dataclass

from rapidfuzz import fuzz
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Lab, Student
from app.services.readiness import lab_material_issues

NAME_THRESHOLD = 82.0
GROUP_THRESHOLD = 82.0
GROUP_THRESHOLD_NO_KEYWORD = 88.0

NUMBER_WORDS: dict[str, int] = {
    "один": 1,
    "одна": 1,
    "первый": 1,
    "первая": 1,
    "первое": 1,
    "раз": 1,
    "два": 2,
    "две": 2,
    "второй": 2,
    "вторая": 2,
    "второе": 2,
    "три": 3,
    "третий": 3,
    "третья": 3,
    "третье": 3,
    "четыре": 4,
    "четвертый": 4,
    "четвертая": 4,
    "пять": 5,
    "пятый": 5,
    "пятая": 5,
    "шесть": 6,
    "шестой": 6,
    "шестая": 6,
    "семь": 7,
    "седьмой": 7,
    "седьмая": 7,
    "восемь": 8,
    "восьмой": 8,
    "восьмая": 8,
    "девять": 9,
    "девятый": 9,
    "девятая": 9,
    "десять": 10,
    "десятый": 10,
    "десятая": 10,
    "одиннадцать": 11,
    "одиннадцатый": 11,
    "одиннадцатая": 11,
    "двенадцать": 12,
    "двенадцатый": 12,
    "двенадцатая": 12,
    "тринадцать": 13,
    "четырнадцать": 14,
    "пятнадцать": 15,
    "шестнадцать": 16,
    "семнадцать": 17,
    "восемнадцать": 18,
    "девятнадцать": 19,
    "двадцать": 20,
}

_NUMBER_WORD_PATTERN = re.compile(
    r"\b("
    + "|".join(
        re.escape(word)
        for word in sorted(NUMBER_WORDS, key=len, reverse=True)
    )
    + r")\b"
)

_LETTER_NAMES = {
    "бэ": "б",
    "вэ": "в",
    "гэ": "г",
    "дэ": "д",
    "жэ": "ж",
    "зэ": "з",
    "ка": "к",
    "эл": "л",
    "эм": "м",
    "эн": "н",
    "пэ": "п",
    "эр": "р",
    "эс": "с",
    "тэ": "т",
    "эф": "ф",
    "ха": "х",
    "цэ": "ц",
    "че": "ч",
    "ша": "ш",
    "ща": "щ",
}
_LETTER_NAME_PATTERN = re.compile(
    r"\b(" + "|".join(_LETTER_NAMES) + r")\b"
)

_LAB_PATTERNS = [
    re.compile(r"лабораторн\w*\s+(?:работ\w*\s+)?(?:номер\s+)?(?:№\s*)?(\d{1,3})\b"),
    re.compile(r"лаб[аыуе]\w*\s*(?:номер\s*)?(?:№\s*)?(\d{1,3})\b"),
    re.compile(r"работ[аыуе]\w*\s*(?:номер\s*)?(\d{1,3})\b"),
    re.compile(r"номер\s*(\d{1,3})\b"),
    re.compile(r"(\d{1,3})\s+(?:лабораторн\w*|лаб[аыуе]\w*|работ[аыуе]\w*)"),
]


@dataclass
class IdentityOutcome:
    text: str
    student: Student | None
    confidence: float
    group: str | None
    lab: Lab | None
    lab_number: int | None
    ready: bool
    issues: list[str]


def normalize_text(text: str) -> str:
    text = (text or "").lower().replace("ё", "е")
    text = re.sub(r"[^0-9a-zа-я]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _with_numbers(text: str) -> str:
    return _NUMBER_WORD_PATTERN.sub(
        lambda match: str(NUMBER_WORDS[match.group(1)]),
        text,
    )


def _apply_letter_names(text: str) -> str:
    return _LETTER_NAME_PATTERN.sub(
        lambda match: _LETTER_NAMES[match.group(1)],
        text,
    )


def _compact(text: str) -> str:
    return re.sub(r"[^0-9a-zа-я]+", "", text)


def _group_match_score(compact_group: str, compact_window: str) -> float:
    if not compact_group or not compact_window:
        return 0.0

    blocked = False
    index = compact_window.find(compact_group)
    while index >= 0:
        before = compact_window[index - 1] if index > 0 else ""
        after_index = index + len(compact_group)
        after = compact_window[after_index] if after_index < len(compact_window) else ""
        if not (before.isdigit() or after.isdigit()):
            return 100.0
        blocked = True
        index = compact_window.find(compact_group, index + 1)

    if blocked:
        return 0.0
    return float(fuzz.ratio(compact_group, compact_window))


def _valid_number(value: str | int) -> int | None:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if 1 <= number <= 999 else None


def extract_lab_number(text: str) -> int | None:
    normalized = _with_numbers(normalize_text(text))
    for pattern in _LAB_PATTERNS:
        match = pattern.search(normalized)
        if match:
            number = _valid_number(match.group(1))
            if number is not None:
                return number
    return None


def extract_group(text: str, groups: list[str]) -> str | None:
    if not groups:
        return None

    normalized = _with_numbers(normalize_text(text))
    keyword_index = normalized.find("груп")
    if keyword_index >= 0:
        window = normalized[keyword_index : keyword_index + 60]
        window = re.sub(r"^груп\w*\s*", "", window)
    else:
        window = normalized

    window = re.split(
        r"\b(?:лабораторн\w*|лаб[аыуе]\w*|работ[аыуе]\w*|номер)\b",
        window,
        maxsplit=1,
    )[0]
    window = _apply_letter_names(window)
    compact_window = _compact(window)
    compact_full = _compact(normalized)

    best_group: str | None = None
    best_score = 0.0
    second_score = 0.0

    for group in groups:
        compact_group = _compact(group.lower().replace("ё", "е"))
        if not compact_group:
            continue

        score = _group_match_score(compact_group, compact_window)
        if keyword_index < 0 and score < 95:
            score = max(
                score,
                _group_match_score(compact_group, compact_full),
            )

        if score > best_score:
            second_score = best_score
            best_score = score
            best_group = group
        elif score > second_score:
            second_score = score

    threshold = GROUP_THRESHOLD if keyword_index >= 0 else GROUP_THRESHOLD_NO_KEYWORD
    if best_score < threshold:
        return None
    if best_score - second_score < 3 and best_score < 98:
        return None
    return best_group


_NAME_TOKEN_PATTERN = re.compile(r"[a-zа-я]+(?:-[a-zа-я]+)?")
_NAME_STOPWORDS = {
    "студент",
    "студента",
    "группа",
    "группы",
    "группу",
    "учебная",
    "учебной",
    "лабораторная",
    "лабораторной",
    "лаба",
    "работу",
    "работы",
    "работа",
    "номер",
    "подтверждаю",
    "защиту",
    "защиты",
    "моя",
    "мою",
    "меня",
    "зовут",
    "группе",
    "выполняю",
    "сдаю",
}


def _name_tokens(text: str) -> list[str]:
    normalized = _with_numbers(normalize_text(text))
    return [
        token
        for token in _NAME_TOKEN_PATTERN.findall(normalized)
        if token not in _NAME_STOPWORDS
    ]


def _fuzzy_token_present(token: str, candidate: str) -> bool:
    if token == candidate:
        return True
    if len(token) < 3 or len(candidate) < 3:
        return False
    if abs(len(token) - len(candidate)) > max(2, len(token) // 4):
        return False
    return float(fuzz.ratio(token, candidate)) >= 65.0


def _fuzzy_tokens_present(
    part_tokens: list[str],
    text_tokens: list[str],
    used: set[int],
) -> bool:
    for part in part_tokens:
        for index, token in enumerate(text_tokens):
            if index in used:
                continue
            if _fuzzy_token_present(part, token):
                used.add(index)
                break
        else:
            return False
    return True


def _student_score(text_compact: str, student: Student, text: str = "") -> float:
    parts = [
        part.strip()
        for part in (student.last_name, student.first_name, student.middle_name)
        if part and part.strip()
    ]
    if len(parts) < 2:
        return 0.0

    if text:
        text_tokens = _name_tokens(text)
        required = [_name_tokens(part) for part in parts]
        used: set[int] = set()
        if all(
            _fuzzy_tokens_present(part_tokens, text_tokens, used)
            for part_tokens in required
        ):
            return 100.0
        return 0.0

    score = 0.0
    for variant in (
        " ".join(parts),
        f"{student.first_name} {student.middle_name} {student.last_name}",
        f"{student.last_name} {student.first_name}",
        f"{student.first_name} {student.last_name}",
    ):
        compact_variant = _compact(variant)
        if not compact_variant:
            continue
        score = max(
            score,
            float(fuzz.partial_ratio(compact_variant, text_compact)),
        )
    return score


def match_student(
    text: str,
    students: list[Student],
    group: str | None = None,
) -> tuple[Student | None, float]:
    if not students:
        return None, 0.0

    text_compact = _compact(_with_numbers(normalize_text(text)))
    if not text_compact:
        return None, 0.0

    best: Student | None = None
    best_score = 0.0

    for student in students:
        score = _student_score(text_compact, student, text)
        if group and student.group_name.casefold() == group.casefold():
            score = score + 4.0
        if score > best_score:
            best_score = score
            best = student

    if best is None or best_score < NAME_THRESHOLD:
        return None, round(best_score / 100.0, 3)
    return best, min(1.0, round(best_score / 100.0, 3))


def _validated_student(
    text: str,
    students: list[Student],
    group: str | None,
) -> tuple[Student | None, float]:
    student, confidence = match_student(text, students, group)
    if student is None:
        return None, confidence

    if group is None:
        return student, min(confidence, 0.49)

    if student.group_name.casefold() != group.casefold():
        return student, min(confidence, 0.49)

    return student, confidence


def _name_issues(student: Student, group: str | None) -> list[str]:
    issues: list[str] = []
    if group is None:
        issues.append("Не удалось распознать учебную группу.")
    elif student.group_name.casefold() != group.casefold():
        issues.append(
            "Указанная учебная группа не совпадает с группой студента "
            f"({student.group_name})."
        )
    return issues


def identify(session: Session, text: str) -> IdentityOutcome:
    text = (text or "").strip()
    if not text:
        return IdentityOutcome(
            text="",
            student=None,
            confidence=0.0,
            group=None,
            lab=None,
            lab_number=None,
            ready=False,
            issues=["Текст не распознан. Попробуйте сказать ещё раз."],
        )

    groups = list(session.scalars(select(Student.group_name).distinct()))
    group = extract_group(text, groups)

    students = list(session.scalars(select(Student)))
    student, confidence = _validated_student(text, students, group)

    lab_number = extract_lab_number(text)
    lab = None
    if lab_number is not None:
        lab = session.scalar(select(Lab).where(Lab.number == lab_number))

    issues: list[str] = []
    if student is None:
        if group is None:
            issues.append(
                "Студент не найден в списке по ФИО: назовите полностью фамилию, "
                "имя, отчество и учебную группу."
            )
            issues.append("Не удалось распознать учебную группу.")
        else:
            issues.append(
                "Студент не найден в списке по ФИО и группе. "
                "Назовите полностью фамилию, имя, отчество и учебную группу."
            )
    else:
        issues.extend(_name_issues(student, group))

    if lab_number is None:
        issues.append("Не удалось распознать номер лабораторной работы.")
    elif lab is None:
        issues.append(f"Лабораторная работа №{lab_number} не найдена.")

    if lab is not None:
        issues.extend(lab_material_issues(session, lab))

    ready = (
        student is not None
        and group is not None
        and student.group_name.casefold() == group.casefold()
        and lab is not None
        and not issues
    )

    return IdentityOutcome(
        text=text,
        student=student,
        confidence=confidence,
        group=group,
        lab=lab,
        lab_number=lab_number,
        ready=ready,
        issues=issues,
    )
