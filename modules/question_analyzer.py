
import re
import unicodedata
from difflib import SequenceMatcher


# --------------------------------------------------
# DETECTION PATTERNS
# --------------------------------------------------

UNIT_PATTERN = re.compile(
    r"^\s*(?:UNIT|MODULE|CHAPTER)\s*[-–—:]?\s*"
    r"(VIII|VII|III|VI|IV|IX|II|V|X|I|\d{1,2})"
    r"\s*[:.\-–—]?\s*$",
    re.IGNORECASE
)

QUESTION_PATTERN = re.compile(
    r"^\s*(?:(?:QUESTION|QUES|Q)\.?\s*)?"
    r"(\d{1,3})\s*[.)]\s*(.*)$",
    re.IGNORECASE
)

PAGE_PATTERN = re.compile(
    r"^\s*(?:PAGE\s*)?\d+\s*(?:of|/)\s*\d+\s*$",
    re.IGNORECASE
)

SUBQUESTION_PATTERN = re.compile(
    r"^\s*(?:\(([a-h])\)|([a-h])[.)])\s*(.*)$",
    re.IGNORECASE
)

PAPER_UNIT_PATTERN = re.compile(
    r"\[PAPER_UNIT:\d+\]",
    re.IGNORECASE
)

NOISE_PATTERNS = [
    r"^time\s*:",
    r"^(?:max\.?|maximum|total)\s*marks",
    r"^answer\s+(?:any|all)",
    r"^all\s+questions",
    r"^each\s+question\s+carries",
    r"^one\s+question\s+from\s+each\s+unit",
    r"^set\s*[-–—:]?\s*[0-9a-z]+\s*$",
    r"^code\s*no\b",
    r"^r\d{2}$",
    r"^ra$",
    r"^\d+\s*set$",
    r"^\*+$",
    r"^\(?\s*or\s*\)?$",
    r"^[-_|'\"*]+$",
    r"^jawaharlal nehru technological university",
    r"^(?:i|ii|iii|iv|v|\d+)\s+b\.?\s*tech",
    r"^regular/supplementary examinations"
]


# --------------------------------------------------
# BASIC HELPERS
# --------------------------------------------------

def roman_to_number(value):

    value = value.upper()

    if value.isdigit():
        return int(value)

    roman_values = {
        "I": 1,
        "II": 2,
        "III": 3,
        "IV": 4,
        "V": 5,
        "VI": 6,
        "VII": 7,
        "VIII": 8,
        "IX": 9,
        "X": 10
    }

    return roman_values.get(value)


def normalize_text(text):

    text = unicodedata.normalize("NFKC", text)

    text = text.replace("\r\n", "\n")
    text = text.replace("\r", "\n")
    text = text.replace("\u00a0", " ")
    text = text.replace("\u200b", "")

    text = re.sub(r"[ \t]+", " ", text)

    return text.strip()


def is_noise_line(line):

    line = line.strip()

    if not line:
        return True

    if PAGE_PATTERN.fullmatch(line):
        return True

    return any(
        re.search(pattern, line, re.IGNORECASE)
        for pattern in NOISE_PATTERNS
    )


def clean_question(text):

    text = normalize_text(text)

    return re.sub(r"\s+", " ", text).strip()


def remove_unit_marker(question):

    return PAPER_UNIT_PATTERN.sub(
        "",
        question
    ).strip()


# --------------------------------------------------
# QUESTION EXTRACTION ENGINE
# --------------------------------------------------

def extract_questions(text):

    if not text:
        return []

    text = normalize_text(text)

    lines = [
        line.strip()
        for line in text.splitlines()
        if line.strip()
    ]

    questions = []

    current_unit = None
    question_unit = None

    current_question_number = None
    current_buffer = []

    def save_question():

        nonlocal current_buffer
        nonlocal current_question_number
        nonlocal question_unit

        if not current_buffer:
            return

        question = clean_question(
            " ".join(current_buffer)
        )

        if len(question) >= 5:

            if question_unit is not None:

                question = (
                    f"[PAPER_UNIT:{question_unit}] "
                    + question
                )

            questions.append(question)

        current_buffer = []
        current_question_number = None
        question_unit = None

    for line in lines:

        if is_noise_line(line):
            continue

        # ------------------------------------------
        # DETECT UNIT HEADINGS
        # ------------------------------------------

        unit_match = UNIT_PATTERN.fullmatch(line)

        if unit_match:

            detected_unit = roman_to_number(
                unit_match.group(1)
            )

            if detected_unit != current_unit:

                save_question()

                current_unit = detected_unit

            continue

        # ------------------------------------------
        # DETECT MAIN QUESTIONS
        # ------------------------------------------

        question_match = QUESTION_PATTERN.match(
            line
        )

        if question_match:

            number = int(
                question_match.group(1)
            )

            remaining_text = (
                question_match.group(2).strip()
            )

            save_question()

            current_question_number = number

            question_unit = current_unit

            # Supports both:
            # 1. Explain the concept
            # 1.
            # Explain the concept

            if remaining_text:

                current_buffer.append(
                    remaining_text
                )

            continue

        # ------------------------------------------
        # CONTINUATION AND SUB-QUESTIONS
        # ------------------------------------------

        if current_question_number is not None:

            current_buffer.append(line)

    save_question()

    return questions


# --------------------------------------------------
# SUB-QUESTION EXTRACTION
# --------------------------------------------------

def extract_subquestions(question):

    unit_match = PAPER_UNIT_PATTERN.search(
        question
    )

    unit_marker = (
        unit_match.group(0) + " "
        if unit_match else ""
    )

    question = remove_unit_marker(question)

    pattern = re.compile(
        r"(?:^|\s)"
        r"(?:\(([a-h])\)|([a-h])\))"
        r"\s+",
        re.IGNORECASE
    )

    matches = list(
        pattern.finditer(question)
    )

    if not matches:
        return [unit_marker + question]

    # Avoid splitting isolated alphabetical
    # references unless numbering begins with a.

    first_letter = (
        matches[0].group(1)
        or matches[0].group(2)
    ).lower()

    if first_letter != "a":
        return [unit_marker + question]

    subquestions = []

    prefix = question[:matches[0].start()].strip()

    for index, match in enumerate(matches):

        start = match.end()

        end = (
            matches[index + 1].start()
            if index + 1 < len(matches)
            else len(question)
        )

        content = question[start:end].strip()

        if content:

            if prefix:
                content = prefix + " " + content

            subquestions.append(
                unit_marker + content
            )

    return subquestions or [
        unit_marker + question
    ]


# --------------------------------------------------
# QUESTION SIMILARITY
# --------------------------------------------------

def normalize_for_similarity(text):

    text = remove_unit_marker(text).casefold()

    text = re.sub(
        r"\[\s*\d+\s*m\s*\]",
        " ",
        text
    )

    text = re.sub(
        r"[^a-z0-9\s]",
        " ",
        text
    )

    return re.sub(r"\s+", " ", text).strip()


def token_set(text):

    stop_words = {
        "what", "which", "when", "where",
        "why", "how", "explain", "describe",
        "discuss", "write", "define", "give",
        "state", "brief", "briefly", "with",
        "example", "examples", "following",
        "consider", "show", "prove", "using",
        "the", "and", "for", "are", "from"
    }

    words = re.findall(
        r"[a-z0-9]{2,}",
        normalize_for_similarity(text)
    )

    return {
        word for word in words
        if word not in stop_words
    }


def similarity_score(question1, question2):

    q1 = normalize_for_similarity(question1)
    q2 = normalize_for_similarity(question2)

    if not q1 or not q2:
        return 0.0

    sequence_score = SequenceMatcher(
        None,
        q1,
        q2
    ).ratio()

    tokens1 = token_set(question1)
    tokens2 = token_set(question2)

    union = tokens1.union(tokens2)

    keyword_score = (
        len(tokens1.intersection(tokens2))
        / len(union)
        if union else 0.0
    )

    return (
        sequence_score * 0.65
        + keyword_score * 0.35
    )


# --------------------------------------------------
# PAPER LABELS
# --------------------------------------------------

def get_paper_label(paper, index):

    parts = [
        paper.get("filename", "Document.pdf"),
        f"Paper {paper.get('paper_number', index + 1)}"
    ]

    if paper.get("set_number"):

        parts.append(
            f"Set {paper['set_number']}"
        )

    if paper.get("exam_date"):

        parts.append(paper["exam_date"])

    elif paper.get("exam_session"):

        parts.append(paper["exam_session"])

    return " | ".join(parts)


# --------------------------------------------------
# REPEATED QUESTION DETECTION
# --------------------------------------------------

def find_repeated_questions(papers, threshold=0.78):

    repeated = []
    seen_pairs = set()

    prepared_papers = []

    for index, paper in enumerate(papers):

        questions = paper.get("questions")

        if questions is None:

            questions = extract_questions(
                paper.get("text", "")
            )

        subquestions = []

        for question in questions:

            subquestions.extend(
                extract_subquestions(question)
            )

        prepared_papers.append({
            "label": get_paper_label(paper, index),
            "questions": subquestions
        })

    for i in range(len(prepared_papers)):

        for j in range(
            i + 1,
            len(prepared_papers)
        ):

            paper1 = prepared_papers[i]
            paper2 = prepared_papers[j]

            for question1 in paper1["questions"]:

                for question2 in paper2["questions"]:

                    score = similarity_score(
                        question1,
                        question2
                    )

                    if score < threshold:
                        continue

                    clean1 = remove_unit_marker(
                        question1
                    )

                    clean2 = remove_unit_marker(
                        question2
                    )

                    pair = (
                        i,
                        j,
                        tuple(sorted([
                            clean1,
                            clean2
                        ]))
                    )

                    if pair in seen_pairs:
                        continue

                    seen_pairs.add(pair)

                    repeated.append({
                        "question": clean1,
                        "similar_question": clean2,
                        "similarity": round(
                            score * 100,
                            2
                        ),
                        "papers": [
                            paper1["label"],
                            paper2["label"]
                        ]
                    })

    repeated.sort(
        key=lambda item: item["similarity"],
        reverse=True
    )

    return repeated
