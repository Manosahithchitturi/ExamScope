
import re
from collections import Counter

import pytesseract
from PIL import Image, ImageOps

from modules.pdf_extractor import configure_tesseract

from modules.ocr_layout_engine import (
    adaptive_layout_ocr,
    extract_ocr_words
)


LOW_CONFIDENCE_THRESHOLD = 65

MAX_VERIFICATION_REGIONS = 12

MAX_OCR_ATTEMPTS_PER_REGION = 3


VALID_MARKS_PATTERN = re.compile(
    r"^\[\d{1,3}\s*M\]$",
    re.IGNORECASE
)

POSSIBLE_MARKS_PATTERN = re.compile(
    r"^\[[A-Za-z0-9]{1,4}\s*M\]$",
    re.IGNORECASE
)


def initialize_ocr():
    """
    Configure Tesseract automatically on
    supported operating systems.
    """

    configure_tesseract()

    try:

        return str(
            pytesseract.get_tesseract_version()
        )

    except pytesseract.TesseractNotFoundError as error:

        raise RuntimeError(
            "Tesseract OCR executable was not found. "
            "Install Tesseract and configure its path."
        ) from error


def normalize_candidate(text):
    """
    Normalize spacing without changing
    mathematical or programming characters.
    """

    return re.sub(
        r"\s+",
        " ",
        str(text)
    ).strip()


def is_possible_marks(text):

    return bool(
        POSSIBLE_MARKS_PATTERN.fullmatch(
            text.strip()
        )
    )


def is_valid_marks(text):

    return bool(
        VALID_MARKS_PATTERN.fullmatch(
            text.strip()
        )
    )


def contains_technical_symbols(text):
    """
    Identify tokens that may contain formulas,
    code or mathematical expressions.
    """

    text = str(text).strip()

    if not text:
        return False

    if is_possible_marks(text):
        return False

    return bool(
        re.search(
            r"[=<>+*/\\^{}|]"
            r"|->"
            r"|\+\+"
            r"|--"
            r"|[A-Za-z]\d+"
            r"|\d+[A-Za-z]",
            text
        )
    )


def crop_word_region(
    image,
    word,
    padding=10,
    scale=2
):
    """
    Crop a small OCR region and upscale it.
    """

    left = max(
        0,
        word["x"] - padding
    )

    top = max(
        0,
        word["y"] - padding
    )

    right = min(
        image.width,
        word["x"] + word["width"] + padding
    )

    bottom = min(
        image.height,
        word["y"] + word["height"] + padding
    )

    if right <= left or bottom <= top:
        return None

    cropped = image.crop(
        (left, top, right, bottom)
    )

    cropped = ImageOps.grayscale(cropped)

    cropped = ImageOps.autocontrast(cropped)

    cropped = cropped.resize(
        (
            cropped.width * scale,
            cropped.height * scale
        ),
        Image.Resampling.LANCZOS
    )

    cropped = ImageOps.expand(
        cropped,
        border=10,
        fill=255
    )

    return cropped


def perform_targeted_ocr(
    image,
    psm=7,
    whitelist=None
):

    if image is None:
        return ""

    config = f"--psm {psm}"

    if whitelist:

        config += (
            " -c tessedit_char_whitelist="
            + whitelist
        )

    text = pytesseract.image_to_string(
        image,
        lang="eng",
        config=config,
        timeout=10
    )

    return normalize_candidate(text)


def verify_marks_region(image, word):
    """
    Re-recognize malformed marks tokens.

    Require agreement between unrestricted
    and restricted OCR before accepting
    an automatic correction.
    """

    original = word["text"]

    cropped = crop_word_region(
        image,
        word,
        padding=10,
        scale=3
    )

    candidates = []

    for mode in [7, 8]:

        candidate = perform_targeted_ocr(
            cropped,
            psm=mode,
            whitelist="0123456789[]M"
        )

        candidate = candidate.replace(" ", "")

        if candidate:

            candidates.append(candidate)

    unrestricted = perform_targeted_ocr(
        cropped,
        psm=7
    ).replace(" ", "")

    if unrestricted:

        candidates.append(unrestricted)

    valid_candidates = [
        candidate
        for candidate in candidates
        if is_valid_marks(candidate)
    ]

    counts = Counter(valid_candidates)

    best_candidate = None
    votes = 0

    if counts:

        best_candidate, votes = (
            counts.most_common(1)[0]
        )

    supported = (
        best_candidate is not None
        and votes >= 2
        and (unrestricted == best_candidate or (len(counts) == 1 and not is_valid_marks(unrestricted)))
    )

    if supported:

        return {
            "type": "marks_verification",
            "original": original,
            "corrected": best_candidate,
            "candidates": candidates,
            "status": "corrected",
            "needs_review": False,
            "reason": (
                "Multiple targeted "
                "OCR attempts support this correction."
            )
        }

    return {
        "type": "marks_verification",
        "original": original,
        "corrected": original,
        "candidates": candidates,
        "status": "needs_review",
        "needs_review": True,
        "reason": (
            "Marks value could not be "
            "verified conclusively."
        )
    }


def verify_uncertain_word(image, word):
    """
    Re-recognize a low-confidence word.

    Technical symbols and ordinary text are
    preserved unless independently reviewed.
    """

    original = word["text"]

    cropped = crop_word_region(
        image,
        word,
        padding=8,
        scale=2
    )

    candidates = []

    for mode in [7, 8, 13][
        :MAX_OCR_ATTEMPTS_PER_REGION
    ]:

        candidate = perform_targeted_ocr(
            cropped,
            psm=mode
        )

        if candidate:

            candidates.append(candidate)

    counts = Counter(candidates)

    best_candidate = None
    votes = 0

    if counts:

        best_candidate, votes = (
            counts.most_common(1)[0]
        )

    consistent = (
        best_candidate
        == normalize_candidate(original)
        and votes == len(candidates)
        and votes >= 2
    )

    technical = contains_technical_symbols(
        original
    )

    if consistent and not technical:

        return {
            "type": "word_verification",
            "original": original,
            "corrected": original,
            "candidates": candidates,
            "status": "consistent",
            "needs_review": True,
            "reason": (
                "OCR attempts agree, but the "
                "original confidence is low."
            )
        }

    return {
        "type": (
            "technical_expression"
            if technical
            else "word_verification"
        ),
        "original": original,
        "corrected": original,
        "suggested_text": best_candidate,
        "candidates": candidates,
        "status": "needs_review",
        "needs_review": True,
        "reason": (
            "Original text preserved to avoid "
            "changing the question meaning."
        )
    }


def select_verification_regions(words):
    """
    Prioritize malformed marks and uncertain
    technical expressions.

    Limit expensive OCR retries.
    """

    candidates = []

    for word in words:

        text = word["text"]

        confidence = word["confidence"]

        malformed_marks = (
            is_possible_marks(text)
            and not is_valid_marks(text)
        )

        low_confidence = (
            confidence
            < LOW_CONFIDENCE_THRESHOLD
        )

        technical = (
            contains_technical_symbols(text)
        )

        if malformed_marks:

            priority = 0

        elif low_confidence and technical:

            priority = 1

        elif low_confidence:

            priority = 2

        else:

            continue

        candidate = dict(word)

        candidate["priority"] = priority

        candidate["malformed_marks"] = (
            malformed_marks
        )

        candidate["technical"] = technical

        candidates.append(candidate)

    candidates.sort(
        key=lambda word: (
            word["priority"],
            word["confidence"]
        )
    )

    return candidates


def replace_verified_token(text, original, corrected):
    """
    Replace one unambiguous token occurrence.

    Do not perform global replacement when
    multiple identical tokens are present.
    """

    pattern = (
        r"(?<!\S)"
        + re.escape(original)
        + r"(?!\S)"
    )

    matches = list(
        re.finditer(pattern, text)
    )

    if len(matches) != 1:

        return text, False

    match = matches[0]

    updated = (
        text[:match.start()]
        + corrected
        + text[match.end():]
    )

    return updated, True


def apply_verified_corrections(
    text,
    verifications,
    all_words
):
    """
    Apply supported corrections conservatively.
    """

    updated = text

    applied = []

    grouped = {}

    for result in verifications:

        if result["status"] != "corrected":
            continue

        original = result["original"]

        grouped.setdefault(
            original,
            []
        ).append(result)

    for original, results in grouped.items():

        replacements = {
            result["corrected"]
            for result in results
        }

        source_count = sum(
            word["text"] == original
            for word in all_words
        )

        pattern = (
            r"(?<!\S)"
            + re.escape(original)
            + r"(?!\S)"
        )

        text_count = len(
            re.findall(pattern, updated)
        )

        safe_group_replacement = (
            len(replacements) == 1
            and len(results) == source_count
            and source_count == text_count
            and source_count > 0
        )

        if safe_group_replacement:

            replacement = next(
                iter(replacements)
            )

            updated = re.sub(
                pattern,
                lambda match: replacement,
                updated
            )

            for result in results:

                result["applied"] = True

                applied.append(result)

        else:

            for result in results:

                result["applied"] = False

                result["needs_review"] = True

                result["status"] = "needs_review"

                result["reason"] = (
                    "Correction could not be "
                    "associated safely with "
                    "the original text."
                )

    return updated, applied


def _verify_ocr_page_original(
    image,
    document_type="question_paper",
    max_regions=MAX_VERIFICATION_REGIONS
):
    """
    Complete OCR layout reconstruction
    and targeted verification pipeline.
    """

    tesseract_version = initialize_ocr()

    layout_result = adaptive_layout_ocr(
        image,
        document_type=document_type
    )

    words = layout_result.get("ocr_words", [])

    all_candidates = (
        select_verification_regions(words)
    )

    repaired_headings = {item.get("original") for item in layout_result.get("corrections", []) if item.get("type") == "unit_heading"}
    all_candidates = [word for word in all_candidates if word["text"] not in repaired_headings]

    region_limit = max(
        0,
        int(max_regions)
    )

    selected = all_candidates[:region_limit]

    remaining = all_candidates[region_limit:]

    verifications = []

    for word in selected:

        try:

            if word["malformed_marks"]:

                result = verify_marks_region(
                    image,
                    word
                )

            else:

                result = verify_uncertain_word(
                    image,
                    word
                )

        except Exception as error:

            result = {
                "type": "verification_error",
                "original": word["text"],
                "corrected": word["text"],
                "candidates": [],
                "status": "needs_review",
                "needs_review": True,
                "reason": str(error)
            }

        result["confidence"] = (
            word["confidence"]
        )

        result["position"] = {
            "x": word["x"],
            "y": word["y"],
            "width": word["width"],
            "height": word["height"]
        }

        verifications.append(result)

    updated_text, applied = (
        apply_verified_corrections(
            layout_result["text"],
            verifications,
            words
        )
    )

    unresolved = [
        result
        for result in verifications
        if result["needs_review"]
    ]

    unverified_regions = [
        {
            "text": word["text"],
            "confidence": word["confidence"],
            "x": word["x"],
            "y": word["y"],
            "reason": (
                "Targeted OCR processing "
                "budget reached."
            )
        }
        for word in remaining
    ]

    technical_regions = [
        {
            "text": word["text"],
            "confidence": word["confidence"],
            "x": word["x"],
            "y": word["y"]
        }
        for word in words
        if contains_technical_symbols(
            word["text"]
        )
    ]

    needs_review = (
        layout_result["needs_review"]
        or bool(unresolved)
        or bool(unverified_regions)
        or bool(technical_regions)
    )

    result = dict(layout_result)

    result["text"] = updated_text

    result["original_layout_text"] = (
        layout_result["text"]
    )

    result["tesseract_version"] = (
        tesseract_version
    )

    result["verification_results"] = (
        verifications
    )

    result["verified_regions"] = len(
        verifications
    )

    result["targeted_corrections"] = applied

    result["targeted_correction_count"] = (
        len(applied)
    )

    result["total_correction_count"] = (
        layout_result["correction_count"]
        + len(applied)
    )

    result["unresolved_regions"] = unresolved

    result["unresolved_count"] = len(
        unresolved
    )

    result["unverified_regions"] = (
        unverified_regions
    )

    result["unverified_count"] = len(
        unverified_regions
    )

    result["technical_regions"] = (
        technical_regions
    )

    result["technical_region_count"] = len(
        technical_regions
    )

    result["verification_budget_reached"] = (
        bool(remaining)
    )

    result["needs_review"] = needs_review

    result["verification_status"] = (
        "needs_review"
        if needs_review
        else "no_detected_issues"
    )

    return result


def verify_ocr_page(
    image,
    document_type="question_paper",
    max_regions=12
):
    """
    Correct image orientation before
    OCR extraction and verification.
    """

    from modules.ocr_orientation_engine import (
        correct_image_orientation
    )

    orientation = correct_image_orientation(
        image
    )

    corrected_image = orientation.pop(
        "image"
    )

    try:

        report = _verify_ocr_page_original(
            corrected_image,
            document_type=document_type,
            max_regions=max_regions
        )

        report["orientation_report"] = (
            orientation
        )

        report["orientation_corrected"] = (
            orientation["orientation_corrected"]
        )

        report["rotation_applied"] = (
            orientation["rotation"]
        )

        report["orientation_confidence"] = (
            orientation["orientation_confidence"]
        )

        report["orientation_needs_review"] = (
            orientation["orientation_needs_review"]
        )

        report["needs_review"] = bool(
            report.get("needs_review", False)
            or orientation["orientation_needs_review"]
        )

        from modules.ocr_quality_engine import (
            assess_ocr_quality
        )

        quality_assessment = assess_ocr_quality(
            report.get("text", ""),
            ocr_report=report,
            document_type=document_type
        )

        report["quality_assessment"] = (
            quality_assessment
        )

        report["quality_score"] = (
            quality_assessment["quality_score"]
        )

        report["quality_status"] = (
            quality_assessment["quality_status"]
        )

        report["severe_quality_failure"] = (
            quality_assessment["severe_failure"]
        )

        report["needs_review"] = bool(
            report.get("needs_review", False)
            or quality_assessment["needs_review"]
        )

        return report

    finally:

        corrected_image.close()
