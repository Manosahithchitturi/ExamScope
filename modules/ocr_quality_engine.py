
import re
import unicodedata


RELIABLE_THRESHOLD = 80.0

REVIEW_THRESHOLD = 50.0

MIN_OCR_CONFIDENCE = 40.0


COMMON_ENGLISH_WORDS = {
    "the", "a", "an", "is", "are", "was",
    "were", "of", "to", "in", "for", "with",
    "and", "or", "as", "by", "from", "on",
    "at", "be", "this", "that", "these",
    "those", "it", "its", "which", "what",
    "how", "why", "when", "where", "can",
    "could", "should", "would", "will",
    "explain", "describe", "discuss",
    "define", "compare", "differentiate",
    "write", "list", "give", "construct",
    "calculate", "determine", "example",
    "examples", "following", "using",
    "used", "each", "all", "any", "show",
    "answer", "questions", "unit",
    "course", "objectives", "outcomes"
}


def clamp(value, minimum=0.0, maximum=1.0):

    return max(
        minimum,
        min(maximum, value)
    )


def calculate_character_integrity(text):
    """
    Measure valid character integrity.

    This is not a measure of readability.
    """

    characters = [
        char
        for char in str(text or "")
        if not char.isspace()
    ]

    if not characters:
        return 0.0

    valid_characters = sum(
        char.isprintable()
        and char != "\ufffd"
        and unicodedata.category(char)
        not in {"Co", "Cs", "Cn"}
        for char in characters
    )

    return round(
        valid_characters / len(characters),
        4
    )


def is_technical_line(line):
    """
    Recognize mathematical and programming
    expressions without modifying them.
    """

    line = line.strip()

    if not line:
        return False

    if re.search(
        r"[=<>+\-*/%{}\[\]^]",
        line
    ):

        operators = len(
            re.findall(
                r"[=<>+\-*/%{}\[\]^]",
                line
            )
        )

        if operators >= 2:
            return True

        if re.search(
            r"\b[A-Za-z]\w*\s*=",
            line
        ):
            return True

    if re.search(
        r"\b(?:for|while|if)\s*\(",
        line
    ):
        return True

    if re.search(
        r"->|→|⇒|∑|∫|√|∂|∇",
        line
    ):
        return True

    return False


def analyze_text_readability(text):
    """
    Analyze language structure and
    fragmented OCR tokens.

    English-oriented heuristic intended
    for academic documents.
    """

    text = str(text or "").strip()

    if not text:

        return {
            "score": 0.0,
            "word_count": 0,
            "common_word_ratio": 0.0,
            "fragmentation_ratio": 0.0,
            "technical_line_ratio": 0.0,
            "language_evidence_limited": True
        }

    lines = [
        line.strip()
        for line in text.splitlines()
        if line.strip()
    ]

    technical_lines = [
        line
        for line in lines
        if is_technical_line(line)
    ]

    prose_lines = [
        line
        for line in lines
        if not is_technical_line(line)
    ]

    technical_ratio = (
        len(technical_lines)
        / max(len(lines), 1)
    )

    prose_text = "\n".join(
        prose_lines
    )

    words = re.findall(
        r"[A-Za-z]+",
        prose_text
    )

    word_count = len(words)

    common_words = sum(
        word.casefold()
        in COMMON_ENGLISH_WORDS
        for word in words
    )

    meaningful_length_words = sum(
        len(word) >= 3
        for word in words
    )

    fragments = sum(
        len(word) == 1
        and word.casefold()
        not in {"a", "i"}
        for word in words
    )

    common_word_ratio = (
        common_words
        / max(word_count, 1)
    )

    meaningful_ratio = (
        meaningful_length_words
        / max(word_count, 1)
    )

    fragmentation_ratio = (
        fragments
        / max(word_count, 1)
    )

    limited_evidence = (
        word_count < 10
    )

    if limited_evidence:

        # Short headings, equations and
        # technical tables may contain
        # very little natural language.

        score = 0.65

    else:

        common_word_score = clamp(
            common_word_ratio / 0.20
        )

        length_score = clamp(
            meaningful_ratio / 0.60
        )

        fragmentation_score = clamp(
            1.0 - fragmentation_ratio / 0.40
        )

        score = (
            0.45 * common_word_score
            + 0.30 * length_score
            + 0.25 * fragmentation_score
        )

    return {
        "score": round(score, 4),
        "word_count": word_count,
        "common_word_ratio": round(
            common_word_ratio, 4
        ),
        "fragmentation_ratio": round(
            fragmentation_ratio, 4
        ),
        "technical_line_ratio": round(
            technical_ratio, 4
        ),
        "language_evidence_limited": (
            limited_evidence
        )
    }


def get_numeric_value(
    report,
    key,
    default=0.0
):

    try:

        return float(
            report.get(key, default)
        )

    except (ValueError, TypeError):

        return float(default)


def assess_ocr_quality(
    text,
    ocr_report=None,
    document_type="question_paper"
):
    """
    Combine existing OCR evidence into
    an interpretable quality assessment.

    No additional OCR calls are performed.
    """

    text = str(text or "")

    report = ocr_report or {}

    character_integrity = (
        calculate_character_integrity(
            text
        )
    )

    readability = (
        analyze_text_readability(text)
    )

    average_confidence = clamp(
        get_numeric_value(
            report,
            "average_confidence"
        ),
        0.0,
        100.0
    )

    word_count = max(
        0,
        int(
            get_numeric_value(
                report,
                "word_count"
            )
        )
    )

    low_confidence_count = report.get(
        "low_confidence_count"
    )

    if low_confidence_count is None:

        low_confidence_count = len(
            report.get(
                "low_confidence_words",
                []
            ) or []
        )

    try:

        low_confidence_count = max(
            0,
            int(low_confidence_count)
        )

    except (ValueError, TypeError):

        low_confidence_count = 0

    low_confidence_ratio = clamp(
        low_confidence_count
        / max(word_count, 1)
    )

    confidence_score = (
        average_confidence / 100.0
    )

    confidence_consistency = (
        1.0 - low_confidence_ratio
    )

    has_confidence_evidence = (
        "average_confidence" in report
        and word_count > 0
    )

    reasons = []

    if has_confidence_evidence:

        if readability[
            "language_evidence_limited"
        ]:

            # Avoid penalizing short technical
            # content solely for limited prose.

            score = (
                0.15 * character_integrity
                + 0.65 * confidence_score
                + 0.20 * confidence_consistency
            )

        else:

            score = (
                0.15 * character_integrity
                + 0.35 * readability["score"]
                + 0.40 * confidence_score
                + 0.10 * confidence_consistency
            )

    else:

        score = (
            0.30 * character_integrity
            + 0.70 * readability["score"]
        )

        reasons.append(
            "OCR confidence evidence unavailable"
        )

    score = round(
        clamp(score) * 100,
        2
    )

    severe_failure = False

    if not text.strip():

        severe_failure = True

        reasons.append(
            "No readable text extracted"
        )

    if character_integrity < 0.75:

        severe_failure = True

        reasons.append(
            "Excessive corrupted characters"
        )

    if (
        has_confidence_evidence
        and average_confidence
        < MIN_OCR_CONFIDENCE
    ):

        severe_failure = True

        reasons.append(
            "Very low OCR word confidence"
        )

    if (
        not readability[
            "language_evidence_limited"
        ]
        and readability["score"] < 0.30
        and has_confidence_evidence
        and average_confidence < 60
    ):

        severe_failure = True

        reasons.append(
            "Severe OCR text fragmentation"
        )

    if (
        has_confidence_evidence
        and average_confidence < 75
    ):

        reasons.append(
            "Low average OCR confidence"
        )

    if low_confidence_ratio > 0.10:

        reasons.append(
            "Multiple uncertain OCR words"
        )

    if (
        not readability[
            "language_evidence_limited"
        ]
        and readability["score"] < 0.65
    ):

        reasons.append(
            "Possible text readability issues"
        )

    if report.get(
        "orientation_needs_review",
        False
    ):

        reasons.append(
            "Image orientation uncertain"
        )

    if report.get("needs_review", False):

        reasons.append(
            "OCR verification identified uncertainty"
        )

    if (
        document_type == "question_paper"
        and word_count >= 30
        and "layout_score" in report
        and get_numeric_value(
            report,
            "layout_score"
        ) < 0.65
    ):

        reasons.append(
            "Question layout requires review"
        )

    if (
        severe_failure
        or score < REVIEW_THRESHOLD
    ):

        status = "unreliable"

    elif (
        score < RELIABLE_THRESHOLD
        or reasons
    ):

        status = "needs_review"

    else:

        status = "reliable"

    return {
        "quality_score": score,
        "quality_status": status,
        "character_integrity": (
            character_integrity
        ),
        "readability_score": (
            readability["score"]
        ),
        "average_ocr_confidence": (
            average_confidence
        ),
        "low_confidence_ratio": round(
            low_confidence_ratio,
            4
        ),
        "word_count": word_count,
        "has_confidence_evidence": (
            has_confidence_evidence
        ),
        "readability_details": readability,
        "severe_failure": severe_failure,
        "needs_review": (
            status != "reliable"
        ),
        "reliable": (
            status == "reliable"
        ),
        "reasons": reasons
    }
