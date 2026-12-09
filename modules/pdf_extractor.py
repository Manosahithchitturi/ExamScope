
import os
import re
import time
import shutil
import hashlib
import threading
import unicodedata

from io import BytesIO
from copy import deepcopy
from pathlib import Path
from collections import OrderedDict

import pymupdf
import pytesseract

from PIL import Image, ImageOps


# ==================================================
# CONFIGURATION
# ==================================================

MIN_TEXT_CHARACTERS = 60

MIN_TEXT_QUALITY = 0.65

LARGE_IMAGE_RATIO = 0.45

FULL_OCR_DPI = 250

HEADER_OCR_DPI = 250

HEADER_REGION_RATIO = 0.15

OCR_LANGUAGE = "eng"

OCR_TIMEOUT = 90

CACHE_MAX_DOCUMENTS = 8

EXTRACTOR_VERSION = "3.0"

_cache = OrderedDict()

_cache_lock = threading.RLock()


# ==================================================
# TESSERACT CONFIGURATION
# ==================================================

def configure_tesseract():

    environment_path = os.environ.get(
        "TESSERACT_CMD"
    )

    candidates = [

        environment_path,

        shutil.which("tesseract"),

        r"C:\Program Files\Tesseract-OCR\tesseract.exe",

        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"

    ]

    for candidate in candidates:

        if candidate and os.path.isfile(candidate):

            pytesseract.pytesseract.tesseract_cmd = (
                candidate
            )

            return True

    return False


# ==================================================
# PDF INPUT HANDLING
# ==================================================

def read_pdf_bytes(pdf_source):

    if isinstance(
        pdf_source,
        (str, Path, os.PathLike)
    ):

        with open(
            pdf_source,
            "rb"
        ) as file:

            return file.read()

    if isinstance(
        pdf_source,
        (bytes, bytearray, memoryview)
    ):

        return bytes(pdf_source)

    if hasattr(pdf_source, "read"):

        original_position = None

        try:

            original_position = pdf_source.tell()

            pdf_source.seek(0)

        except Exception:

            pass

        data = pdf_source.read()

        if original_position is not None:

            try:

                pdf_source.seek(
                    original_position
                )

            except Exception:

                pass

        return data

    raise TypeError(
        "Unsupported PDF input type."
    )


# ==================================================
# DOCUMENT FINGERPRINT
# ==================================================

def generate_document_hash(pdf_bytes):

    return hashlib.sha256(
        pdf_bytes
    ).hexdigest()


# ==================================================
# IN-MEMORY PDF CACHE
# ==================================================

def get_cached_result(cache_key):

    with _cache_lock:

        if cache_key not in _cache:

            return None

        _cache.move_to_end(
            cache_key
        )

        return deepcopy(
            _cache[cache_key]
        )


def save_cached_result(
    cache_key,
    result
):

    with _cache_lock:

        _cache[cache_key] = deepcopy(
            result
        )

        _cache.move_to_end(
            cache_key
        )

        while len(_cache) > CACHE_MAX_DOCUMENTS:

            _cache.popitem(
                last=False
            )


def clear_pdf_cache():

    with _cache_lock:

        _cache.clear()


def get_pdf_cache_status():

    with _cache_lock:

        return {

            "cached_documents":
                len(_cache),

            "maximum_documents":
                CACHE_MAX_DOCUMENTS

        }


# ==================================================
# TEXT CLEANING
# ==================================================

def clean_text(text):

    text = unicodedata.normalize(
        "NFKC",
        str(text or "")
    )

    text = text.replace(
        "\x00",
        ""
    )

    text = text.replace(
        "\u200b",
        ""
    )

    text = text.replace(
        "\u00a0",
        " "
    )

    lines = []

    for line in text.splitlines():

        line = re.sub(

            r"[ \t]+",

            " ",

            line

        ).strip()

        if line:

            lines.append(line)

    return "\n".join(lines)


# ==================================================
# TEXT QUALITY ANALYSIS
# ==================================================

def calculate_text_quality(text):

    text = str(text or "")

    characters = [

        character

        for character in text

        if not character.isspace()

    ]

    if not characters:

        return 0.0

    total = len(characters)

    readable = sum(

        character.isprintable()

        and character != "\ufffd"

        and unicodedata.category(
            character
        ) != "Co"

        for character in characters

    )

    alphanumeric = sum(

        character.isalnum()

        for character in characters

    )

    readable_ratio = (
        readable / total
    )

    alphanumeric_ratio = (
        alphanumeric / total
    )

    quality = (

        0.75 * readable_ratio

        + 0.25 * min(
            alphanumeric_ratio / 0.50,
            1.0
        )

    )

    return round(

        min(
            quality,
            1.0
        ),

        4

    )


# ==================================================
# PAGE IMAGE COVERAGE DETECTION
# ==================================================

def calculate_image_coverage(page):

    page_area = (
        page.rect.width
        * page.rect.height
    )

    if page_area <= 0:

        return 0.0

    image_area = 0.0

    try:

        images = page.get_image_info()

        for image in images:

            bbox = image.get(
                "bbox"
            )

            if not bbox:

                continue

            rectangle = pymupdf.Rect(
                bbox
            )

            rectangle = (
                rectangle & page.rect
            )

            if rectangle.is_empty:

                continue

            image_area += (

                rectangle.width

                * rectangle.height

            )

    except Exception:

        return 0.0

    return min(

        image_area / page_area,

        1.0

    )


# ==================================================
# ADAPTIVE OCR DECISION
# ==================================================

def should_use_ocr(
    text,
    quality,
    image_coverage
):

    character_count = len(

        re.sub(
            r"\s+",
            "",
            text
        )

    )

    # A page containing an image but little
    # readable text may be a scanned document.

    if character_count == 0:

        if image_coverage > 0:

            return True, "Image-only page"

        return True, "No extractable text"

    # Detect damaged or unreadable text layers.

    if quality < MIN_TEXT_QUALITY:

        return True, "Poor text quality"

    # Detect scanned pages containing only
    # small selectable headers or page numbers.

    if (

        character_count < MIN_TEXT_CHARACTERS

        and image_coverage > 0.10

    ):

        return True, "Insufficient text with images"

    if (

        image_coverage >= LARGE_IMAGE_RATIO

        and character_count < 300

    ):

        return True, "Large scanned image"

    # Readable text pages do not need full OCR.

    return False, "Readable text available"


# ==================================================
# PDF PAGE TO IMAGE
# ==================================================

def render_page_image(
    page,
    dpi=FULL_OCR_DPI,
    clip=None
):

    scale = dpi / 72.0

    matrix = pymupdf.Matrix(
        scale,
        scale
    )

    pixmap = page.get_pixmap(

        matrix=matrix,

        clip=clip,

        colorspace=pymupdf.csRGB,

        alpha=False

    )

    image = Image.open(

        BytesIO(
            pixmap.tobytes("png")
        )

    )

    return image.copy()


# ==================================================
# OCR IMAGE PREPROCESSING
# ==================================================

def preprocess_image(image):

    image = ImageOps.grayscale(
        image
    )

    image = ImageOps.autocontrast(
        image
    )

    return image


# ==================================================
# OCR EXECUTION
# ==================================================

def perform_ocr(
    image,
    page_segmentation=3
):

    if not configure_tesseract():

        raise RuntimeError(

            "Tesseract OCR is not installed "
            "or could not be located."

        )

    processed = preprocess_image(
        image
    )

    configuration = (

        f"--oem 3 "
        f"--psm {page_segmentation}"

    )

    text = pytesseract.image_to_string(

        processed,

        lang=OCR_LANGUAGE,

        config=configuration,

        timeout=OCR_TIMEOUT

    )

    return clean_text(text)


# ==================================================
# FULL PAGE OCR
# ==================================================

def extract_page_with_ocr(
    page,
    document_type="question_paper",
    return_report=False
):
    from modules.ocr_verification_engine import verify_ocr_page

    image = render_page_image(
        page,
        dpi=FULL_OCR_DPI
    )

    try:
        ocr_type = (
            "syllabus"
            if document_type == "syllabus"
            else "question_paper"
        )

        report = verify_ocr_page(
            image,
            document_type=ocr_type
        )

        report.pop("ocr_words", None)

        if return_report:
            return report

        return report["text"]

    finally:
        image.close()


SET_PATTERN = re.compile(
    r"\bSET\s*[-??:]?\s*([1-9]\d?|[A-D])\b",
    re.IGNORECASE
)


def detect_set_number(text):

    match = SET_PATTERN.search(

        str(text or "")[:1500]

    )

    if match:

        return match.group(1).upper()

    return None


def has_exam_header(text):

    header = str(text or "")[:2000]

    patterns = [

        r"\bexaminations?\b",

        r"\bmax(?:imum)?\s*marks\b",

        r"\btime\s*:",

        r"\bcode\s*no\b",

        r"\banswer\s+any\b",

        r"\banswer\s+all\b"

    ]

    matches = sum(

        bool(

            re.search(

                pattern,

                header,

                re.IGNORECASE

            )

        )

        for pattern in patterns

    )

    return matches >= 2


# ==================================================
# HEADER IMAGE DETECTION
# ==================================================

def has_header_image(page):

    header_bottom = (

        page.rect.y0

        + page.rect.height
        * HEADER_REGION_RATIO

    )

    header_rect = pymupdf.Rect(

        page.rect.x0,

        page.rect.y0,

        page.rect.x1,

        header_bottom

    )

    try:

        for image in page.get_image_info():

            bbox = image.get("bbox")

            if not bbox:

                continue

            image_rect = pymupdf.Rect(
                bbox
            )

            intersection = (
                image_rect & header_rect
            )

            if (

                not intersection.is_empty

                and intersection.width >= 15

                and intersection.height >= 8

            ):

                return True

    except Exception:

        pass

    return False


# ==================================================
# SELECTIVE HEADER OCR
# ==================================================

def should_use_header_ocr(
    page,
    text,
    document_type,
    full_ocr_used
):

    # Never search for exam SET numbers
    # inside syllabus documents.

    if document_type == "syllabus":

        return False

    # Full-page OCR already includes the header.

    if full_ocr_used:

        return False

    set_number = detect_set_number(
        text
    )

    suspicious_set = (

        set_number is not None

        and set_number.isdigit()

        and len(set_number) > 1

    )

    if set_number and not suspicious_set:

        return False

    # OCR the header only when examination
    # metadata is likely to be present.

    exam_header = has_exam_header(
        text
    )

    if suspicious_set:

        return True

    if not exam_header:

        return False

    # Missing SET numbers may be embedded
    # as images or vector graphics.

    return True


def extract_header_with_ocr(page):

    header_rect = pymupdf.Rect(

        page.rect.x0,

        page.rect.y0,

        page.rect.x1,

        page.rect.y0
        + page.rect.height
        * HEADER_REGION_RATIO

    )

    image = render_page_image(

        page,

        dpi=HEADER_OCR_DPI,

        clip=header_rect

    )

    try:

        return perform_ocr(

            image,

            page_segmentation=3

        )

    finally:

        image.close()


# ==================================================
# DOCUMENT TYPE DETECTION
# ==================================================

def detect_document_type(document):

    samples = []

    sample_count = min(

        len(document),

        3

    )

    for index in range(sample_count):

        try:

            samples.append(

                document[index].get_text("text")

            )

        except Exception:

            continue

    sample = "\n".join(samples)

    syllabus_patterns = [

        r"\bsyllabus\b",

        r"\bcourse\s+objectives?\b",

        r"\bcourse\s+outcomes?\b",

        r"\bcourse\s+structure\b",

        r"\breference\s+books?\b"

    ]

    syllabus_score = sum(

        bool(

            re.search(

                pattern,

                sample,

                re.IGNORECASE

            )

        )

        for pattern in syllabus_patterns

    )

    if syllabus_score >= 2:

        return "syllabus"

    if has_exam_header(sample):

        return "question_paper"

    return "unknown"


# ==================================================
# MAIN PDF EXTRACTION ENGINE
# ==================================================

def extract_pdf_pages(

    pdf_source,

    document_type="auto",

    use_cache=True

):

    start_time = time.perf_counter()

    if document_type not in (

        "auto",

        "syllabus",

        "question_paper"

    ):

        raise ValueError(

            "document_type must be auto, "
            "syllabus or question_paper."

        )

    pdf_bytes = read_pdf_bytes(
        pdf_source
    )

    fingerprint = generate_document_hash(
        pdf_bytes
    )

    cache_key = (

        EXTRACTOR_VERSION,

        fingerprint,

        document_type

    )

    # ----------------------------------------------
    # CACHE LOOKUP
    # ----------------------------------------------

    if use_cache:

        cached = get_cached_result(
            cache_key
        )

        if cached is not None:

            cached["cache_hit"] = True

            cached["processing_time"] = round(

                time.perf_counter()
                - start_time,

                3

            )

            print(

                "[ExamScope PDF] "

                "Using cached extraction."

            )

            return cached

    # ----------------------------------------------
    # DOCUMENT INITIALIZATION
    # ----------------------------------------------

    pages = []

    page_details = []

    warnings = []

    normal_pages = 0

    ocr_pages = 0

    header_ocr_pages = 0

    failed_pages = 0

    blank_pages = 0

    resolved_type = document_type

    document = pymupdf.open(

        stream=pdf_bytes,

        filetype="pdf"

    )

    try:

        if document.needs_pass:

            raise ValueError(

                "Password-protected PDF "
                "cannot be processed."

            )

        total_pages = len(document)

        if document_type == "auto":

            resolved_type = detect_document_type(
                document
            )

        print(

            "[ExamScope PDF] Document type:",

            resolved_type

        )

        print(

            "[ExamScope PDF] Total pages:",

            total_pages

        )

        # ------------------------------------------
        # PAGE-BY-PAGE PROCESSING
        # ------------------------------------------

        for page_index in range(total_pages):

            page = document[page_index]

            page_number = page_index + 1

            detail = {

                "page": page_number,

                "method": "text",

                "full_ocr_used": False,

                "header_ocr_used": False,

                "image_coverage": 0.0,

                "text_quality": 0.0,

                "characters": 0,

                "status": "success",

                "warnings": []

            }

            text = ""

            try:

                # STEP 1:
                # Always extract selectable text first.

                text = clean_text(

                    page.get_text(
                        "text"
                    )

                )

                quality = calculate_text_quality(
                    text
                )

                image_coverage = (
                    calculate_image_coverage(
                        page
                    )
                )

                detail["image_coverage"] = round(

                    image_coverage,

                    4

                )

                # Detect genuinely empty pages.

                if (

                    not text

                    and image_coverage == 0

                ):

                    drawings = page.get_drawings()

                    if not drawings:

                        blank_pages += 1

                        detail["method"] = "blank"

                        detail["status"] = "blank"

                        pages.append("")

                        page_details.append(
                            detail
                        )

                        continue

                # STEP 2:
                # Decide if full OCR is necessary.

                needs_ocr, reason = should_use_ocr(

                    text,

                    quality,

                    image_coverage

                )

                detail["processing_reason"] = (
                    reason
                )

                # Selective region OCR for mixed-content pages.

                region_processed = False

                if (
                    text
                    and quality >= MIN_TEXT_QUALITY
                    and image_coverage > 0
                    and len(re.sub(r"\s+", "", text))
                    >= MIN_TEXT_CHARACTERS
                ):

                    from modules.ocr_region_engine import (
                        extract_mixed_page
                    )

                    region_report = extract_mixed_page(
                        page,
                        document_type=(
                            "syllabus"
                            if resolved_type == "syllabus"
                            else "question_paper"
                            if resolved_type == "question_paper"
                            else "auto"
                        )
                    )

                    detail["region_ocr_report"] = region_report

                    detail["region_ocr_used"] = (
                        region_report["region_ocr_used"]
                    )

                    if region_report["recovered_regions"] > 0:

                        text = region_report["text"]

                        needs_ocr = False

                        region_processed = True

                        detail["processing_reason"] = (
                            "Native text preserved with region OCR"
                        )

                    if not needs_ocr:

                        detail["ocr_needs_review"] = (
                            region_report["needs_review"]
                        )

                        detail["ocr_correction_count"] = (
                            region_report["total_correction_count"]
                        )

                        detail["ocr_unresolved_count"] = (
                            region_report["unresolved_count"]
                        )

                        for warning in region_report["warnings"]:

                            message = (
                                f"Page {page_number}: {warning}"
                            )

                            detail["warnings"].append(message)

                            warnings.append(message)

                if needs_ocr:

                    print(

                        "[ExamScope PDF] Page",

                        page_number,

                        "- Full OCR:",

                        reason

                    )

                    try:

                        ocr_report = extract_page_with_ocr(
                            page,
                            document_type=resolved_type,
                            return_report=True
                        )

                        ocr_text = ocr_report["text"]

                        detail["ocr_report"] = ocr_report

                        detail["ocr_needs_review"] = (
                            ocr_report["needs_review"]
                        )

                        detail["ocr_correction_count"] = (
                            ocr_report["total_correction_count"]
                        )

                        detail["ocr_unresolved_count"] = (
                            ocr_report["unresolved_count"]
                            + ocr_report["unverified_count"]
                        )

                        detail["full_ocr_used"] = True

                        detail["method"] = "ocr"

                        ocr_pages += 1

                        ocr_quality = (
                            calculate_text_quality(
                                ocr_text
                            )
                        )

                        original_count = len(

                            re.sub(
                                r"\s+",
                                "",
                                text
                            )

                        )

                        ocr_count = len(

                            re.sub(
                                r"\s+",
                                "",
                                ocr_text
                            )

                        )

                        # Choose OCR output only when
                        # it improves available text.

                        if ocr_text and (

                            not text

                            or quality
                            < MIN_TEXT_QUALITY

                            or (

                                ocr_count > original_count

                                and ocr_quality >= 0.55

                            )

                        ):

                            text = ocr_text

                        if (

                            not text

                            or calculate_text_quality(
                                text
                            ) < MIN_TEXT_QUALITY

                        ):

                            raise ValueError(

                                "OCR could not recover "
                                "sufficient readable text."

                            )

                        if (

                            original_count
                            < MIN_TEXT_CHARACTERS

                            and image_coverage
                            >= LARGE_IMAGE_RATIO

                            and ocr_count
                            < MIN_TEXT_CHARACTERS

                        ):

                            raise ValueError(

                                "Scanned page has "
                                "insufficient OCR text."

                            )

                    except Exception as error:

                        failed_pages += 1

                        detail["status"] = "failed"

                        message = (

                            f"Page {page_number}: "
                            f"OCR failed: {error}"

                        )

                        detail["warnings"].append(
                            message
                        )

                        warnings.append(
                            message
                        )

                else:

                    normal_pages += 1

                    detail["method"] = (
                        "mixed"
                        if region_processed
                        else "text"
                    )

                # STEP 3:
                # Auto-detect scanned paper metadata.

                if (

                    resolved_type == "unknown"

                    and has_exam_header(text)

                ):

                    resolved_type = (
                        "question_paper"
                    )

                # STEP 4:
                # Optional question-paper header OCR.

                if (

                    resolved_type == "question_paper"

                    and detail["status"] != "failed"

                    and should_use_header_ocr(

                        page,

                        text,

                        resolved_type,

                        detail["full_ocr_used"]

                    )

                ):

                    try:

                        header = (
                            extract_header_with_ocr(
                                page
                            )
                        )

                        detail[
                            "header_ocr_used"
                        ] = True

                        header_ocr_pages += 1

                        original_set = (
                            detect_set_number(
                                text
                            )
                        )

                        detected_set = (
                            detect_set_number(
                                header
                            )
                        )

                        if detected_set:

                            if (

                                not original_set

                                or (

                                    original_set.isdigit()

                                    and len(
                                        original_set
                                    ) > 1

                                    and len(
                                        detected_set
                                    ) == 1

                                )

                            ):

                                text = (

                                    f"SET - {detected_set}\n"

                                    + text

                                )

                        detail["detected_set"] = (
                            detected_set
                            or original_set
                        )

                    except Exception as error:

                        message = (

                            f"Page {page_number}: "
                            f"Header OCR unavailable: "
                            f"{error}"

                        )

                        warnings.append(
                            message
                        )

                        detail["warnings"].append(
                            message
                        )

                # STEP 5:
                # Preserve page structure and quality.

                # Assess final OCR extraction reliability.

                quality_reports = []

                full_report = detail.get(
                    "ocr_report", {}
                )

                if full_report.get(
                    "quality_assessment"
                ):

                    quality_reports.append(
                        full_report["quality_assessment"]
                    )

                region_report = detail.get(
                    "region_ocr_report", {}
                )

                for region in region_report.get(
                    "region_reports", []
                ):

                    assessment = region.get(
                        "ocr_report", {}
                    ).get(
                        "quality_assessment"
                    )

                    if assessment:

                        quality_reports.append(
                            assessment
                        )

                if quality_reports:

                    detail["ocr_quality_score"] = round(
                        min(
                            item["quality_score"]
                            for item in quality_reports
                        ),
                        2
                    )

                    unreliable = any(
                        item["quality_status"] == "unreliable"
                        for item in quality_reports
                    )

                    needs_quality_review = any(
                        item["needs_review"]
                        for item in quality_reports
                    )

                    detail["ocr_quality_status"] = (
                        "unreliable"
                        if unreliable
                        else "needs_review"
                        if needs_quality_review
                        else "reliable"
                    )

                    detail["ocr_quality_reasons"] = list(
                        dict.fromkeys(
                            reason
                            for item in quality_reports
                            for reason in item["reasons"]
                        )
                    )

                    detail["ocr_needs_review"] = bool(
                        detail.get("ocr_needs_review", False)
                        or needs_quality_review
                    )

                    if unreliable:

                        message = (
                            f"Page {page_number}: "
                            "Unreliable OCR content. "
                            "Manual verification required."
                        )

                        detail["warnings"].append(message)

                        warnings.append(message)

                        if detail["status"] != "failed":

                            detail["status"] = "partial"

                text = clean_text(text)

                detail["text_quality"] = (
                    calculate_text_quality(
                        text
                    )
                )

                detail["characters"] = len(
                    text
                )

            except Exception as error:

                if detail["status"] != "failed":

                    failed_pages += 1

                detail["status"] = "failed"

                message = (

                    f"Page {page_number}: "
                    f"Extraction failed: {error}"

                )

                warnings.append(message)

                detail["warnings"].append(
                    message
                )

            pages.append(text)

            page_details.append(
                detail
            )

    finally:

        document.close()

    # ----------------------------------------------
    # FINAL EXTRACTION REPORT
    # ----------------------------------------------

    full_text = "\n\n".join(
        pages
    )

    processing_time = round(

        time.perf_counter()
        - start_time,

        3

    )

    result = {

        "text": full_text,

        "pages": pages,

        "total_pages": total_pages,

        "normal_pages": normal_pages,

        "ocr_pages": ocr_pages,

        "unreliable_ocr_pages": sum(
            detail.get("ocr_quality_status") == "unreliable"
            for detail in page_details
        ),

        "partial_pages": sum(
            detail.get("status") == "partial"
            for detail in page_details
        ),

        "ocr_quality_review_pages": sum(
            detail.get("ocr_quality_status") == "needs_review"
            for detail in page_details
        ),

        "region_ocr_pages": sum(
            bool(detail.get("region_ocr_used", False))
            for detail in page_details
        ),

        "mixed_pages": sum(
            detail.get("method") == "mixed"
            for detail in page_details
        ),

        "image_regions_recovered": sum(
            detail.get(
                "region_ocr_report", {}
            ).get("recovered_regions", 0)
            for detail in page_details
        ),

        "header_ocr_pages": header_ocr_pages,

        "blank_pages": blank_pages,

        "failed_pages": failed_pages,

        "characters": len(full_text),

        "page_details": page_details,

        "ocr_review_pages": sum(
            bool(detail.get("ocr_needs_review"))
            for detail in page_details
        ),

        "ocr_total_corrections": sum(
            detail.get("ocr_correction_count", 0)
            for detail in page_details
        ),

        "ocr_unresolved_regions": sum(
            detail.get("ocr_unresolved_count", 0)
            for detail in page_details
        ),

        "ocr_needs_review": any(
            detail.get("ocr_needs_review", False)
            for detail in page_details
        ),

        "warnings": warnings,

        "document_type": resolved_type,

        "document_hash": fingerprint,

        "cache_hit": False,

        "processing_time": processing_time,

        "extraction_complete": (

            failed_pages == 0

            and not any(
                detail.get("status") == "partial"
                for detail in page_details
            )

            and len(pages) == total_pages

        )

    }

    # Cache successful extractions only.

    if (

        use_cache

        and result["extraction_complete"]

        and not warnings

    ):

        save_cached_result(

            cache_key,

            result

        )

    print(
        "\n[ExamScope PDF] Extraction Complete"
    )

    print(
        "Document type:",
        resolved_type
    )

    print(
        "Total pages:",
        total_pages
    )

    print(
        "Direct text pages:",
        normal_pages
    )

    print(
        "Full OCR pages:",
        ocr_pages
    )

    print(
        "Header OCR pages:",
        header_ocr_pages
    )

    print(
        "Blank pages:",
        blank_pages
    )

    print(
        "Failed pages:",
        failed_pages
    )

    print(
        "Processing time:",
        processing_time,
        "seconds"
    )

    return result


# ==================================================
# BACKWARD COMPATIBLE TEXT EXTRACTION
# ==================================================

def extract_pdf_text(

    pdf_source,

    document_type="auto",

    use_cache=True

):

    result = extract_pdf_pages(

        pdf_source,

        document_type=document_type,

        use_cache=use_cache

    )

    return (

        result["text"],

        result["total_pages"]

    )
