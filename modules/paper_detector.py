
import re
import unicodedata


# --------------------------------------------------
# DETECTION PATTERNS
# --------------------------------------------------

SET_PATTERN = re.compile(
    r"\bSET\s*[-–—:]?\s*([0-9]{1,2}|[A-D])\b",
    re.IGNORECASE
)

DATE_PATTERN = re.compile(
    r"\b\d{1,2}[-/.]\d{1,2}[-/.](?:\d{4}|\d{2})\b"
)

MONTH_PATTERN = re.compile(
    r"\b(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|"
    r"Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
    r"Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|"
    r"Nov(?:ember)?|Dec(?:ember)?)"
    r"(?:\s*/\s*[A-Za-z]+)?"
    r"\s*[-–—,]?\s*(20\d{2}|19\d{2})\b",
    re.IGNORECASE
)

PAGE_PATTERN = re.compile(
    r"\b(\d+)\s*(?:of|/)\s*(\d+)\b",
    re.IGNORECASE
)

REGULATION_PATTERN = re.compile(
    r"\bR\d{2}\b",
    re.IGNORECASE
)

EXAM_PATTERN = re.compile(
    r"\b(?:examination|examinations|exam)\b",
    re.IGNORECASE
)

TIME_PATTERN = re.compile(
    r"\btime\s*:",
    re.IGNORECASE
)

MARKS_PATTERN = re.compile(
    r"\b(?:max\.?\s*marks|maximum\s*marks|"
    r"total\s*marks)\b",
    re.IGNORECASE
)

UNIT_ONE_PATTERN = re.compile(
    r"\b(?:UNIT|MODULE)\s*[-–—:]?\s*(?:I|1)\b",
    re.IGNORECASE
)

QUESTION_ONE_PATTERN = re.compile(
    r"(?m)^\s*(?:Q(?:UESTION)?\s*)?1\s*[.)]",
    re.IGNORECASE
)


# --------------------------------------------------
# TEXT NORMALIZATION
# --------------------------------------------------

def normalize_text(text):

    text = unicodedata.normalize("NFKC", text)

    text = text.replace("\u00a0", " ")
    text = text.replace("\u200b", "")

    text = re.sub(r"[ \t]+", " ", text)

    return text.strip()


# --------------------------------------------------
# EXAM METADATA EXTRACTION
# --------------------------------------------------

def extract_metadata(text):

    text = normalize_text(text)

    lines = text.splitlines()

    header = "\n".join(lines[:35])

    footer = "\n".join(lines[-15:])

    set_match = SET_PATTERN.search(header)
    date_match = DATE_PATTERN.search(header)
    month_match = MONTH_PATTERN.search(header)
    regulation_match = REGULATION_PATTERN.search(header)

    page_matches = list(
        PAGE_PATTERN.finditer(footer)
    )

    page_number = None
    total_pages = None

    for match in reversed(page_matches):

        number = int(match.group(1))
        total = int(match.group(2))

        if 1 <= number <= total <= 100:

            page_number = number
            total_pages = total

            break

    exam_types = []

    if re.search(r"\bregular\b", header, re.I):
        exam_types.append("Regular")

    if re.search(
        r"\bsupplementary\b",
        header,
        re.I
    ):
        exam_types.append("Supplementary")

    exam_session = (
        month_match.group(0)
        if month_match else None
    )

    exam_date = (
        date_match.group(0)
        if date_match else None
    )

    return {
        "set_number": (
            set_match.group(1).upper()
            if set_match else None
        ),
        "exam_date": exam_date,
        "exam_session": exam_session,
        "exam_type": (
            " / ".join(exam_types)
            if exam_types else None
        ),
        "regulation": (
            regulation_match.group(0).upper()
            if regulation_match else None
        ),
        "page_number": page_number,
        "total_pages": total_pages,
        "has_exam_header": bool(
            EXAM_PATTERN.search(header)
        ),
        "has_time": bool(
            TIME_PATTERN.search(header)
        ),
        "has_marks": bool(
            MARKS_PATTERN.search(header)
        ),
        "has_unit_one": bool(
            UNIT_ONE_PATTERN.search(text)
        ),
        "has_question_one": bool(
            QUESTION_ONE_PATTERN.search(text)
        )
    }


# --------------------------------------------------
# QUESTION PAPER BOUNDARY DETECTION
# --------------------------------------------------

def detect_new_paper(metadata, previous_metadata):

    # Explicit first-page numbering.
    if metadata["page_number"] == 1:
        return True

    # Continuation page.
    if (
        metadata["page_number"] is not None
        and metadata["page_number"] > 1
    ):
        return False

    # Complete examination heading with time and marks.
    if (
        metadata["has_exam_header"]
        and metadata["has_time"]
        and metadata["has_marks"]
    ):
        return True

    # Beginning of a new question paper.
    if (
        metadata["has_unit_one"]
        and metadata["has_question_one"]
        and (
            metadata["has_exam_header"]
            or metadata["has_time"]
            or metadata["has_marks"]
        )
    ):
        return True

    if previous_metadata:

        # Changed set number with evidence of a new header.
        current_set = metadata["set_number"]
        previous_set = previous_metadata["set_number"]

        if (
            current_set
            and previous_set
            and current_set != previous_set
            and metadata["has_exam_header"]
        ):
            return True

        # Different examination date.
        current_date = metadata["exam_date"]
        previous_date = previous_metadata["exam_date"]

        if (
            current_date
            and previous_date
            and current_date != previous_date
            and metadata["has_exam_header"]
        ):
            return True

        # Different examination session.
        current_session = metadata["exam_session"]
        previous_session = previous_metadata["exam_session"]

        if (
            current_session
            and previous_session
            and current_session.casefold()
            != previous_session.casefold()
            and metadata["has_exam_header"]
        ):
            return True

    return False


# --------------------------------------------------
# DETECTION CONFIDENCE
# --------------------------------------------------

def get_detection_confidence(metadata):

    if metadata["page_number"] == 1:
        return "High"

    if (
        metadata["has_exam_header"]
        and metadata["has_time"]
        and metadata["has_marks"]
    ):
        return "High"

    if (
        metadata["set_number"]
        or metadata["exam_date"]
        or metadata["exam_session"]
    ):
        return "Medium"

    return "Needs Review"


# --------------------------------------------------
# MAIN PAPER DETECTION ENGINE
# --------------------------------------------------

def detect_question_papers(pages, filename="Document.pdf"):

    papers = []

    current_paper = None
    previous_metadata = None

    for page_index, page_text in enumerate(
        pages,
        start=1
    ):

        page_text = normalize_text(page_text or "")

        if not page_text:
            continue

        metadata = extract_metadata(page_text)

        new_paper = (
            current_paper is None
            or detect_new_paper(
                metadata,
                previous_metadata
            )
        )

        if new_paper:

            if current_paper is not None:

                papers.append(current_paper)

            current_paper = {
                "filename": filename,
                "paper_number": len(papers) + 1,
                "set_number": metadata["set_number"],
                "exam_date": metadata["exam_date"],
                "exam_session": metadata["exam_session"],
                "exam_type": metadata["exam_type"],
                "regulation": metadata["regulation"],
                "start_page": page_index,
                "end_page": page_index,
                "page_count": 1,
                "confidence": get_detection_confidence(
                    metadata
                ),
                "text": page_text
            }

        else:

            current_paper["text"] += "\n\n" + page_text

            current_paper["end_page"] = page_index

            current_paper["page_count"] += 1

            for key in (
                "set_number",
                "exam_date",
                "exam_session",
                "exam_type",
                "regulation"
            ):

                if not current_paper[key]:

                    current_paper[key] = metadata[key]

        previous_metadata = metadata

    if current_paper is not None:

        papers.append(current_paper)

    return papers
