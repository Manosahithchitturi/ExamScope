
import re
from statistics import median
from collections import defaultdict

import pytesseract
from pytesseract import Output


LOW_CONFIDENCE_THRESHOLD = 65

QUESTION_PATTERN = re.compile(
    r"^\s*(\d{1,3})[.)]\s*(.*)$"
)

SUBQUESTION_PATTERN = re.compile(
    r"^\s*\(?([a-hA-H])[.)]\s*(.*)$"
)

ROMAN_NUMERALS = {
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

NUMBER_TO_ROMAN = {
    number: roman
    for roman, number in ROMAN_NUMERALS.items()
}


def extract_ocr_words(image, psm=4):
    """
    Extract words with bounding boxes and confidence scores.
    """

    data = pytesseract.image_to_data(
        image,
        lang="eng",
        config=f"--psm {psm}",
        output_type=Output.DICT
    )

    words = []

    for i, value in enumerate(data["text"]):

        text = str(value).strip()

        if not text:
            continue

        try:
            confidence = float(data["conf"][i])
        except (ValueError, TypeError):
            confidence = -1

        if confidence < 0:
            continue

        x = int(data["left"][i])
        y = int(data["top"][i])
        width = int(data["width"][i])
        height = int(data["height"][i])

        if width <= 0 or height <= 0:
            continue

        words.append({
            "text": text,
            "x": x,
            "y": y,
            "width": width,
            "height": height,
            "right": x + width,
            "bottom": y + height,
            "center_y": y + height / 2,
            "confidence": confidence,
            "block": int(data["block_num"][i]),
            "paragraph": int(data["par_num"][i]),
            "line": int(data["line_num"][i])
        })

    return words


def calculate_reference_height(words):
    """
    Estimate normal text height dynamically.
    """

    heights = [
        word["height"]
        for word in words
        if len(word["text"]) >= 2
        and word["confidence"] >= 50
    ]

    if not heights:
        heights = [
            word["height"]
            for word in words
        ]

    return median(heights) if heights else 20


def reconstruct_lines(words):
    """
    Group words by vertical alignment and
    reconstruct lines from left to right.
    """

    if not words:
        return []

    reference_height = calculate_reference_height(words)

    tolerance = max(3, reference_height * 0.42)

    sorted_words = sorted(
        words,
        key=lambda word: (
            word["center_y"],
            word["x"]
        )
    )

    rows = []

    for word in sorted_words:

        best_row = None
        best_distance = float("inf")

        for row in reversed(rows[-5:]):

            distance = abs(
                word["center_y"] - row["center_y"]
            )

            if distance <= tolerance:

                if distance < best_distance:
                    best_row = row
                    best_distance = distance

        if best_row is None:

            rows.append({
                "center_y": word["center_y"],
                "words": [word]
            })

        else:

            best_row["words"].append(word)

            best_row["center_y"] = median([
                item["center_y"]
                for item in best_row["words"]
            ])

    lines = []

    for row in sorted(
        rows,
        key=lambda item: item["center_y"]
    ):

        line_words = sorted(
            row["words"],
            key=lambda word: word["x"]
        )

        text = " ".join(
            word["text"]
            for word in line_words
        ).strip()

        if not text:
            continue

        confidence = sum(
            word["confidence"]
            for word in line_words
        ) / len(line_words)

        lines.append({
            "text": text,
            "words": line_words,
            "x": min(w["x"] for w in line_words),
            "y": min(w["y"] for w in line_words),
            "bottom": max(
                w["bottom"] for w in line_words
            ),
            "confidence": round(confidence, 2)
        })

    return lines


def is_unit_heading(text):
    """
    Recognize unit headings, including possible
    Roman numeral OCR errors.
    """

    return bool(
        re.fullmatch(
            r"\s*UNIT\s*[-:.\s]*[A-Z0-9]{1,6}\s*",
            text,
            flags=re.IGNORECASE
        )
    )


def repair_displaced_question_numbers(lines):
    """
    Repair a question number printed alongside
    the continuation line of its first subquestion.

    Example:

        a) Explain the following
        5. concept in detail

    Becomes:

        5. a) Explain the following
        concept in detail

    Only repair when structural and positional
    evidence supports the correction.
    """

    corrected = [dict(line) for line in lines]

    repairs = []

    last_question = None
    last_question_x = None

    for i in range(len(corrected)):

        current = corrected[i]
        text = current["text"].strip()

        match = QUESTION_PATTERN.match(text)

        if not match:
            continue

        number = int(match.group(1))
        remaining = match.group(2).strip()

        if i == 0:
            last_question = number
            last_question_x = current["x"]
            continue

        previous = corrected[i - 1]
        previous_text = previous["text"].strip()

        subquestion_match = re.match(
            r"^\s*\(?a[.)]\s+\S",
            previous_text,
            flags=re.IGNORECASE
        )

        current_has_subquestion = bool(
            SUBQUESTION_PATTERN.match(remaining)
        )

        follows_sequence = (
            last_question is not None
            and number == last_question + 1
        )

        number_is_left_aligned = (
            last_question_x is not None
            and abs(
                current["x"] - last_question_x
            ) <= max(
                8,
                calculate_reference_height(
                    current["words"]
                ) * 0.8
            )
        )

        previous_is_indented = (
            previous["x"] > current["x"]
        )

        reference_height = calculate_reference_height(
            current["words"] + previous["words"]
        )

        vertical_distance = (
            current["y"] - previous["y"]
        )

        nearby = (
            0 < vertical_distance
            <= reference_height * 2.5
        )

        if (
            subquestion_match
            and follows_sequence
            and number_is_left_aligned
            and previous_is_indented
            and nearby
            and remaining
            and not current_has_subquestion
        ):

            previous["text"] = (
                f"{number}. {previous_text}"
            )

            current["text"] = remaining

            repairs.append({
                "type": "displaced_question_number",
                "question_number": number,
                "original": (
                    previous_text + "\n" + text
                ),
                "corrected": (
                    previous["text"]
                    + "\n"
                    + current["text"]
                )
            })

        last_question = number
        last_question_x = current["x"]

    return corrected, repairs


def repair_unit_headings(lines):
    """
    Repair likely Roman numeral OCR errors only
    when neighboring valid headings support
    a sequential interpretation.
    """

    corrected = [dict(line) for line in lines]

    repairs = []

    headings = []

    for i, line in enumerate(corrected):

        text = line["text"].strip()

        match = re.fullmatch(
            r"UNIT\s*[-:.\s]*([A-Z0-9]{1,6})",
            text,
            flags=re.IGNORECASE
        )

        if not match:
            continue

        value = match.group(1).upper()

        number = ROMAN_NUMERALS.get(value)

        if value.isdigit():
            number = int(value)

        headings.append({
            "index": i,
            "value": value,
            "number": number
        })

    known_ocr_variants = {
        "IT": "II",
        "IL": "II",
        "H": "II",
        "HI": "III",
        "IH": "III",
        "IIT": "III",
        "II1": "III",
        "1V": "IV",
        "Vl": "VI"
    }

    for position, heading in enumerate(headings):

        if heading["number"] is not None:
            continue

        candidate = known_ocr_variants.get(
            heading["value"]
        )

        if candidate is None:
            continue

        candidate_number = ROMAN_NUMERALS.get(
            candidate
        )

        if candidate_number is None:
            continue

        supporting_numbers = []

        conflicting = False

        for other_position, other in enumerate(headings):

            if other["number"] is None:
                continue

            distance = other_position - position

            if abs(distance) > 3:
                continue

            expected = other["number"] - distance

            if expected == candidate_number:
                supporting_numbers.append(expected)
            else:
                conflicting = True

        if not supporting_numbers or conflicting:
            continue

        index = heading["index"]

        original = corrected[index]["text"]

        corrected[index]["text"] = (
            f"UNIT-{candidate}"
        )

        heading["number"] = candidate_number

        repairs.append({
            "type": "unit_heading",
            "original": original,
            "corrected": corrected[index]["text"]
        })

    return corrected, repairs


def collect_low_confidence_words(
    words,
    threshold=LOW_CONFIDENCE_THRESHOLD
):
    """
    Preserve questionable OCR text and flag it
    instead of silently guessing corrections.
    """

    uncertain_words = []

    for word in words:

        if word["confidence"] >= threshold:
            continue

        uncertain_words.append({
            "text": word["text"],
            "confidence": word["confidence"],
            "x": word["x"],
            "y": word["y"],
            "width": word["width"],
            "height": word["height"]
        })

    return uncertain_words


def calculate_layout_score(lines, words):
    """
    Calculate a heuristic OCR layout quality score.

    This is not a calibrated accuracy percentage.
    """

    if not lines or not words:
        return 0.0

    confidence = sum(
        word["confidence"]
        for word in words
    ) / len(words) / 100

    question_numbers = []

    orphan_subquestions = 0

    question_started = False

    for line in lines:

        text = line["text"].strip()

        question = QUESTION_PATTERN.match(text)

        if question:

            number = int(question.group(1))

            question_numbers.append(number)
            question_started = True

        elif SUBQUESTION_PATTERN.match(text):

            if not question_started:
                orphan_subquestions += 1

    sequential_pairs = 0

    for previous, current in zip(
        question_numbers,
        question_numbers[1:]
    ):

        if current == previous + 1:
            sequential_pairs += 1

    if len(question_numbers) > 1:

        sequence_score = (
            sequential_pairs
            / (len(question_numbers) - 1)
        )

    else:
        sequence_score = 0.5

    structure_score = min(
        1.0,
        len(question_numbers) / 5
    )

    penalty = min(
        0.25,
        orphan_subquestions * 0.05
    )

    score = (
        confidence * 0.55
        + sequence_score * 0.30
        + structure_score * 0.15
        - penalty
    )

    return round(
        max(0.0, min(1.0, score)),
        4
    )


def reconstruct_ocr_page(
    image,
    psm=4,
    document_type="question_paper"
):
    """
    Complete coordinate-based OCR reconstruction.
    """

    words = extract_ocr_words(
        image,
        psm=psm
    )

    if not words:

        return {
            "text": "",
            "raw_text": "",
            "word_count": 0,
            "line_count": 0,
            "average_confidence": 0.0,
            "layout_score": 0.0,
            "corrections": [],
            "correction_count": 0,
            "low_confidence_words": [],
            "low_confidence_count": 0,
            "needs_review": True,
            "psm": psm
        }

    lines = reconstruct_lines(words)

    raw_text = "\n".join(
        line["text"] for line in lines
    )

    corrections = []

    if document_type == "question_paper":

        lines, number_repairs = (
            repair_displaced_question_numbers(lines)
        )

        corrections.extend(number_repairs)

    if document_type in (
        "question_paper",
        "syllabus"
    ):

        lines, unit_repairs = (
            repair_unit_headings(lines)
        )

        corrections.extend(unit_repairs)

    text = "\n".join(
        line["text"]
        for line in lines
        if line["text"].strip()
    )

    low_confidence = collect_low_confidence_words(
        words
    )

    average_confidence = round(
        sum(
            word["confidence"]
            for word in words
        ) / len(words),
        2
    )

    layout_score = calculate_layout_score(
        lines,
        words
    )

    uncertain_ratio = (
        len(low_confidence) / len(words)
    )

    needs_review = (
        average_confidence < 80
        or uncertain_ratio > 0.10
        or layout_score < 0.65
    )

    return {
        "text": text,
        "raw_text": raw_text,
        "word_count": len(words),
        "ocr_words": words,
        "line_count": len(lines),
        "average_confidence": average_confidence,
        "layout_score": layout_score,
        "corrections": corrections,
        "correction_count": len(corrections),
        "low_confidence_words": low_confidence,
        "low_confidence_count": len(low_confidence),
        "needs_review": needs_review,
        "psm": psm
    }


def adaptive_layout_ocr(
    image,
    document_type="question_paper"
):
    """
    Use the most suitable initial OCR mode.

    Run alternative modes only when the initial
    result indicates potentially poor quality.
    """

    primary_mode = (
        4 if document_type == "question_paper"
        else 3
    )

    primary = reconstruct_ocr_page(
        image,
        psm=primary_mode,
        document_type=document_type
    )

    attempts = [primary]

    fallback_required = (
        not primary["text"]
        or primary["average_confidence"] < 75
        or primary["word_count"] < 15
        or (
            document_type == "question_paper"
            and primary["layout_score"] < 0.70
        )
    )

    if fallback_required:

        fallback_modes = (
            [6, 3]
            if primary_mode == 4
            else [4, 6]
        )

        for mode in fallback_modes:

            result = reconstruct_ocr_page(
                image,
                psm=mode,
                document_type=document_type
            )

            attempts.append(result)

    if document_type == "question_paper":

        best = max(
            attempts,
            key=lambda result: (
                result["layout_score"],
                result["average_confidence"],
                result["word_count"]
            )
        )

    else:

        best = max(
            attempts,
            key=lambda result: (
                result["average_confidence"]
                * min(
                    1.0,
                    result["word_count"] / 15
                ),
                result["word_count"]
            )
        )

    best = dict(best)

    best["ocr_attempts"] = len(attempts)

    best["attempted_modes"] = [
        result["psm"]
        for result in attempts
    ]

    best["fallback_used"] = (
        len(attempts) > 1
    )

    return best
