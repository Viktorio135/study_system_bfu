from __future__ import annotations

import re
from collections import Counter

from rapidfuzz import fuzz

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")
_WORD_RE = re.compile(r"[0-9a-zа-яё]{4,}", re.IGNORECASE)
_META_PREFIX = re.compile(r"^\s*\[[^\]]{0,200}\]\s*")
_TERM_TOKENS = re.compile(r"[0-9a-zа-яё]{3,}", re.IGNORECASE)

_STOPWORDS = {
    "а",
    "без",
    "более",
    "был",
    "была",
    "были",
    "быть",
    "будет",
    "будут",
    "бы",
    "в",
    "вам",
    "вас",
    "весь",
    "все",
    "всех",
    "вы",
    "где",
    "да",
    "для",
    "до",
    "его",
    "ее",
    "если",
    "есть",
    "еще",
    "же",
    "за",
    "здесь",
    "и",
    "из",
    "или",
    "им",
    "их",
    "к",
    "как",
    "какая",
    "какие",
    "каких",
    "какой",
    "когда",
    "которые",
    "который",
    "которая",
    "которое",
    "которых",
    "кроме",
    "ли",
    "между",
    "менее",
    "мне",
    "много",
    "может",
    "можно",
    "мой",
    "моя",
    "мои",
    "на",
    "над",
    "надо",
    "наиболее",
    "например",
    "не",
    "него",
    "нее",
    "нет",
    "необходимо",
    "ни",
    "них",
    "но",
    "нужно",
    "о",
    "об",
    "однако",
    "он",
    "она",
    "они",
    "оно",
    "от",
    "очень",
    "по",
    "под",
    "после",
    "потом",
    "потому",
    "почти",
    "при",
    "про",
    "перед",
    "с",
    "сам",
    "сама",
    "свои",
    "свой",
    "себя",
    "сейчас",
    "так",
    "также",
    "такие",
    "такой",
    "там",
    "те",
    "тем",
    "то",
    "того",
    "тоже",
    "только",
    "том",
    "тот",
    "тут",
    "у",
    "уже",
    "хотя",
    "чего",
    "чей",
    "чем",
    "через",
    "что",
    "чтобы",
    "эта",
    "эти",
    "это",
    "этого",
    "этой",
    "этом",
    "этот",
    "является",
    "являются",
}

_DEFINITION_RE = re.compile(
    r"^(?P<term>[А-ЯЁA-Z][^.!?]{1,80}?)\s*(?:—|–|-|:)?\s*"
    r"(?:это|означает|определяется\s+как|называется|"
    r"понимается\s+как|представляет\s+собой)\b\s*(?P<body>.+)$",
    re.IGNORECASE,
)

_QUESTION_VARIANTS = (
    "Что такое «{term}»?",
    "Дайте определение понятию «{term}».",
    "Как в материале раскрывается понятие «{term}»?",
)


def _clean_term(value: str) -> str:
    term = value.strip(" .,:;—–-«»\"'()[]").strip()
    term = re.sub(r"^(под|термин|понятие)\s+", "", term, flags=re.IGNORECASE)
    term = re.sub(r"\s+", " ", term).strip()
    if len(term) < 3 or len(term) > 80:
        return ""
    return term


def _definition_terms(sentences: list[str]) -> list[tuple[str, str]]:
    results: list[tuple[str, str]] = []
    seen: set[str] = set()

    for sentence in sentences:
        match = _DEFINITION_RE.match(sentence)
        if not match:
            continue
        if len(match.group("body").strip()) < 10:
            continue
        term = _clean_term(match.group("term"))
        key = term.casefold()
        if not term or key in seen:
            continue
        seen.add(key)
        results.append((term, sentence))

    return results


def _phrase_terms(sentences: list[str], limit: int = 12) -> list[tuple[str, str]]:
    counter: Counter[str] = Counter()
    sources: dict[str, str] = {}

    for sentence in sentences:
        words = [
            word.casefold()
            for word in _WORD_RE.findall(sentence)
            if word.casefold() not in _STOPWORDS
        ]
        for first, second in zip(words, words[1:], strict=False):
            phrase = f"{first} {second}"
            counter[phrase] += 1
            sources.setdefault(phrase, sentence)

    return [
        (phrase, sources[phrase])
        for phrase, count in counter.most_common(limit)
        if count >= 1
    ]


def _keyword_terms(sentences: list[str], limit: int = 12) -> list[tuple[str, str]]:
    counter: Counter[str] = Counter()
    sources: dict[str, str] = {}

    for sentence in sentences:
        for word in _WORD_RE.findall(sentence):
            lowered = word.casefold()
            if lowered in _STOPWORDS:
                continue
            counter[lowered] += 1
            sources.setdefault(lowered, sentence)

    return [
        (word, sources[word])
        for word, _count in counter.most_common(limit)
    ]


def _collect_terms(
    sentences: list[str],
    limit: int,
) -> list[tuple[str, str]]:
    terms: list[tuple[str, str]] = []
    seen: set[str] = set()

    def add(term: str, source: str) -> None:
        key = term.casefold()
        if not term or key in seen:
            return
        seen.add(key)
        terms.append((term, source))

    for term, source in _definition_terms(sentences):
        add(term, source)
    for term, source in _phrase_terms(sentences):
        add(term, source)
    for term, source in _keyword_terms(sentences):
        add(term, source)

    return terms[:limit]


def _criteria(source: str, term: str) -> dict:
    keywords = list(dict.fromkeys(extract_keywords(f"{term} {source}")))
    return {
        "keywords": keywords,
        "required_points": [source],
        "weight": 1.0,
    }


def extract_sentences(context: str) -> list[str]:
    seen: set[str] = set()
    sentences: list[str] = []

    for part in _SENTENCE_SPLIT.split(context):
        text = " ".join(part.split()).strip()
        text = _META_PREFIX.sub("", text).strip()
        if len(text) < 40:
            continue
        key = text.casefold()
        if key in seen:
            continue
        seen.add(key)
        sentences.append(text)

    return sentences


def extract_keywords(text: str, limit: int = 8) -> list[str]:
    words: list[str] = []
    seen: set[str] = set()

    for word in _TERM_TOKENS.findall(text.casefold()):
        if word in _STOPWORDS or word in seen:
            continue
        seen.add(word)
        words.append(word)
        if len(words) >= limit:
            break

    return words


def synthesize_questions(context: str, count: int) -> dict:
    sentences = extract_sentences(context)
    if not sentences:
        fallback = " ".join(context.split())[:400].strip()
        sentences = [fallback or "Материал методического пособия."]

    terms = _collect_terms(sentences, max(count * 2, 12))
    questions: list[dict] = []
    used_sources: set[str] = set()

    for term, source in terms:
        if len(questions) >= count:
            break
        text = _QUESTION_VARIANTS[len(questions) % len(_QUESTION_VARIANTS)].format(
            term=term
        )
        questions.append(
            {
                "text": text,
                "reference_answer": source,
                "criteria": _criteria(source, term),
            }
        )
        used_sources.add(source)

    for sentence in sentences:
        if len(questions) >= count:
            break
        if sentence in used_sources:
            continue
        excerpt = (
            sentence if len(sentence) <= 160 else sentence[:157].rstrip() + "…"
        )
        questions.append(
            {
                "text": (
                    "Что в материалах говорится по следующему положению: "
                    f"«{excerpt}»?"
                ),
                "reference_answer": sentence,
                "criteria": _criteria(sentence, ""),
            }
        )
        used_sources.add(sentence)

    while len(questions) < count:
        index = len(questions) + 1
        source = sentences[index % len(sentences)]
        questions.append(
            {
                "text": (
                    "Какие ключевые понятия и положения темы "
                    f"раскрываются в материале ({index})?"
                ),
                "reference_answer": source,
                "criteria": _criteria(source, ""),
            }
        )

    return {"questions": questions[:count]}


def synthesize_analysis(
    answer: str,
    reference: str,
    is_followup: bool = False,
) -> dict:
    answer = (answer or "").strip()
    reference = (reference or "").strip()

    if not answer:
        score = 0
    elif not reference:
        score = 50
    else:
        score = int(round(fuzz.token_set_ratio(answer, reference)))

    if score >= 70:
        grade = 5
    elif score >= 50:
        grade = 4
    elif score >= 30:
        grade = 3
    else:
        grade = 2

    reference_lower = reference.casefold()
    facts = [
        word
        for word in extract_keywords(answer, 12)
        if word in reference_lower
    ][:4]

    followup_question = None
    if not is_followup and grade <= 3:
        snippet = reference[:120].strip()
        followup_question = (
            f"Уточните, пожалуйста: «{snippet}»"
            if snippet
            else "Приведите пример из материалов методички."
        )

    if grade >= 4:
        justification = "Ответ достаточно полный и соответствует эталону."
    elif grade == 3:
        justification = "Ответ частично верный, но раскрыт не полностью."
    else:
        justification = "Ответ не раскрывает проверяемое положение."

    return {
        "correctness": grade,
        "completeness": grade,
        "grade": grade,
        "needs_followup": followup_question is not None,
        "followup_question": followup_question,
        "facts": facts,
        "justification": justification,
        "needs_review": False,
    }


def synthesize_answer_analysis(
    question: str,
    answer: str,
    reference_answer: str | None,
    criteria: dict,
    context: str = "",
) -> dict:
    reference = reference_answer or ""
    normalized_answer = " ".join((answer or "").lower().split())

    keywords: list[str] = []
    if isinstance(criteria, dict):
        raw_keywords = criteria.get("keywords")
        if isinstance(raw_keywords, list):
            keywords = [
                str(item).strip().lower()
                for item in raw_keywords
                if str(item).strip()
            ]
    if not keywords and reference:
        keywords = extract_keywords(reference)
    if not keywords and context:
        keywords = extract_keywords(context)[:8]

    matched = [keyword for keyword in keywords if keyword in normalized_answer]
    coverage = len(matched) / len(keywords) if keywords else 0.0

    similarity = 0.0
    if reference and normalized_answer:
        similarity = float(fuzz.token_set_ratio(answer, reference)) / 100.0

    if keywords and reference:
        score = 0.75 * coverage + 0.25 * similarity
    elif keywords:
        score = coverage
    else:
        score = similarity

    score = max(0.0, min(1.0, round(score, 2)))
    missing = [keyword for keyword in keywords if keyword not in matched]

    if score >= 0.8:
        verdict = "correct"
        feedback = "Ответ верный и достаточно полный."
    elif score >= 0.45:
        verdict = "partial"
        feedback = "Ответ частично раскрывает вопрос."
    else:
        verdict = "incorrect"
        feedback = "Ответ не раскрывает вопрос."

    needs_followup = score < 0.7 and bool(missing)
    followup_question = None
    if needs_followup:
        followup_question = (
            f"Уточните, пожалуйста, что означает «{missing[0]}» "
            "и как это связано с вопросом?"
        )

    return {
        "verdict": verdict,
        "score": score,
        "completeness": round(coverage, 2),
        "confidence": 0.9 if score >= 0.75 or score <= 0.25 else 0.7,
        "demonstrated": matched[:5],
        "missing_points": missing,
        "contradictions": [],
        "feedback": feedback,
        "needs_followup": needs_followup,
        "followup_question": followup_question,
        "followup_reason": "не раскрыты ключевые понятия" if needs_followup else None,
        "needs_review": False,
    }
