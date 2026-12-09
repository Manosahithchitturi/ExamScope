
import re
from difflib import SequenceMatcher

import pymupdf

from modules.ocr_verification_engine import (
    verify_ocr_page
)


REGION_OCR_DPI = 350

MIN_IMAGE_AREA_RATIO = 0.005

MIN_IMAGE_WIDTH = 40

MIN_IMAGE_HEIGHT = 25

MAX_IMAGE_REGIONS = 12

DUPLICATE_SIMILARITY = 0.92


def normalize_text(text):

    return re.sub(
        r"\W+",
        " ",
        str(text).casefold()
    ).strip()


def rectangle_area(rectangle):

    if rectangle.is_empty:
        return 0.0

    return (
        rectangle.width
        * rectangle.height
    )


def get_native_text_blocks(page):
    """
    Extract original selectable text with
    positional information.
    """

    blocks = []

    for block in page.get_text("blocks"):

        if len(block) < 7:
            continue

        if block[6] != 0:
            continue

        text = str(block[4]).strip()

        if not text:
            continue

        blocks.append({
            "bbox": pymupdf.Rect(
                block[:4]
            ),
            "text": text,
            "source": "native"
        })

    return blocks


def get_image_regions(page):
    """
    Identify embedded image locations.
    """

    regions = []

    page_area = rectangle_area(
        page.rect
    )

    if page_area <= 0:
        return regions

    for image in page.get_image_info():

        bbox = image.get("bbox")

        if not bbox:
            continue

        rectangle = (
            pymupdf.Rect(bbox)
            & page.rect
        )

        area = rectangle_area(
            rectangle
        )

        if area <= 0:
            continue

        ratio = area / page_area

        regions.append({
            "bbox": rectangle,
            "area_ratio": ratio,
            "pixel_width": image.get(
                "width", 0
            ),
            "pixel_height": image.get(
                "height", 0
            )
        })

    return regions


def get_text_inside_region(
    native_blocks,
    rectangle
):
    """
    Identify native text overlapping
    an embedded image.
    """

    matching_text = []

    for block in native_blocks:

        intersection = (
            block["bbox"]
            & rectangle
        )

        block_area = rectangle_area(
            block["bbox"]
        )

        if block_area <= 0:
            continue

        overlap_ratio = (
            rectangle_area(intersection)
            / block_area
        )

        if overlap_ratio >= 0.70:

            matching_text.append(
                block["text"]
            )

    return "\n".join(
        matching_text
    )


def is_duplicate_region(
    rectangle,
    processed_regions
):

    area = rectangle_area(
        rectangle
    )

    if area <= 0:
        return False

    for previous in processed_regions:

        previous_area = rectangle_area(
            previous
        )

        intersection = (
            rectangle & previous
        )

        overlap = rectangle_area(
            intersection
        )

        if (
            overlap / area >= 0.95
            and previous_area > 0
            and overlap / previous_area >= 0.95
        ):

            return True

    return False


def should_process_image(region):
    """
    Filter very small images such as
    decorative icons and small logos.

    This is a heuristic, not proof that
    an image contains no readable text.
    """

    rectangle = region["bbox"]

    if (
        region["area_ratio"]
        < MIN_IMAGE_AREA_RATIO
    ):

        return False, "Very small image"

    if (
        rectangle.width < MIN_IMAGE_WIDTH
        or rectangle.height < MIN_IMAGE_HEIGHT
    ):

        return False, "Small image dimensions"

    return True, "Potential image-based text"


def is_duplicate_line(
    line,
    native_lines
):
    """
    Check whether OCR text is already
    present in the overlapping native text.
    """

    normalized = normalize_text(line)

    if not normalized:
        return False

    for native_line in native_lines:

        original = normalize_text(
            native_line
        )

        if not original:
            continue

        if normalized == original:
            return True

        if (
            len(normalized) < 15
            or len(original) < 15
        ):

            continue

        similarity = SequenceMatcher(
            None,
            normalized,
            original
        ).ratio()

        if similarity >= DUPLICATE_SIMILARITY:
            return True

    return False


def remove_duplicate_text(
    ocr_text,
    overlapping_native_text
):
    """
    Remove duplicate OCR lines only when
    matching native text occupies the
    same image region.
    """

    native_lines = (
        overlapping_native_text.splitlines()
    )

    unique_lines = []

    duplicate_count = 0

    for line in ocr_text.splitlines():

        line = line.strip()

        if not line:
            continue

        if is_duplicate_line(
            line,
            native_lines
        ):

            duplicate_count += 1
            continue

        unique_lines.append(line)

    return (
        "\n".join(unique_lines),
        duplicate_count
    )


def contains_meaningful_text(text):
    """
    Check whether a region contains
    potentially useful OCR text.
    """

    if not text:
        return False

    words = re.findall(
        r"[A-Za-z]{2,}",
        text
    )

    numbered_content = bool(
        re.search(
            r"(?m)^\s*\d+[.)]\s*\S",
            text
        )
    )

    return (
        len(words) >= 3
        or numbered_content
    )


def serialize_rectangle(rectangle):

    return [
        round(rectangle.x0, 2),
        round(rectangle.y0, 2),
        round(rectangle.x1, 2),
        round(rectangle.y1, 2)
    ]


def merge_text_blocks(blocks):
    """
    Combine native and OCR text using
    their positions on the page.
    """

    ordered = sorted(
        blocks,
        key=lambda block: (
            block["bbox"].y0,
            block["bbox"].x0
        )
    )

    return "\n\n".join(
        block["text"].strip()
        for block in ordered
        if block["text"].strip()
    )


def extract_mixed_page(
    page,
    document_type="question_paper",
    max_regions=MAX_IMAGE_REGIONS
):
    """
    Preserve native text and recover
    additional text from embedded images.
    """

    # Local import prevents circular imports.

    from modules.pdf_extractor import (
        render_page_image
    )

    native_blocks = get_native_text_blocks(
        page
    )

    native_text = page.get_text(
        "text"
    ).strip()

    image_regions = get_image_regions(
        page
    )

    combined_blocks = list(
        native_blocks
    )

    processed_regions = []

    region_reports = []

    skipped_regions = []

    warnings = []

    total_corrections = 0

    unresolved_count = 0

    duplicate_lines = 0

    processed_count = 0

    recovered_regions = 0

    needs_review = False

    image_regions.sort(
        key=lambda region: (
            region["bbox"].y0,
            region["bbox"].x0
        )
    )

    for region in image_regions:

        rectangle = region["bbox"]

        bbox = serialize_rectangle(
            rectangle
        )

        should_process, reason = (
            should_process_image(region)
        )

        if not should_process:

            skipped_regions.append({
                "bbox": bbox,
                "reason": reason
            })

            needs_review = True

            continue

        if is_duplicate_region(
            rectangle,
            processed_regions
        ):

            skipped_regions.append({
                "bbox": bbox,
                "reason": "Duplicate image region"
            })

            continue

        if processed_count >= max_regions:

            skipped_regions.append({
                "bbox": bbox,
                "reason": "Region OCR budget reached"
            })

            needs_review = True

            continue

        overlapping_text = (
            get_text_inside_region(
                native_blocks,
                rectangle
            )
        )

        processed_regions.append(
            rectangle
        )

        processed_count += 1

        image = None

        try:

            image = render_page_image(
                page,
                dpi=REGION_OCR_DPI,
                clip=rectangle
            )

            report = verify_ocr_page(
                image,
                document_type=document_type,
                max_regions=8
            )

            report.pop(
                "ocr_words",
                None
            )

            raw_ocr_text = report.get(
                "text", ""
            )

            region_set = None

            if document_type == "question_paper":

                from modules.pdf_extractor import (
                    detect_set_number,
                    perform_ocr
                )

                region_set = detect_set_number(
                    raw_ocr_text
                )

                if not region_set:

                    header_clip = pymupdf.Rect(
                        rectangle.x0,
                        rectangle.y0,
                        rectangle.x1,
                        rectangle.y0
                        + rectangle.height * 0.15
                    )

                    header_image = render_page_image(
                        page,
                        dpi=350,
                        clip=header_clip
                    )

                    try:

                        header_text = perform_ocr(
                            header_image,
                            page_segmentation=3
                        )

                        region_set = detect_set_number(
                            header_text
                        )

                        if region_set:

                            raw_ocr_text = (
                                f"SET - {region_set}\n"
                                + raw_ocr_text
                            )

                    finally:

                        header_image.close()

            unique_text, duplicates = (
                remove_duplicate_text(
                    raw_ocr_text,
                    overlapping_text
                )
            )

            duplicate_lines += duplicates

            correction_count = report.get(
                "total_correction_count",
                0
            )

            total_corrections += (
                correction_count
            )

            unresolved = (
                report.get(
                    "unresolved_count", 0
                )
                + report.get(
                    "unverified_count", 0
                )
            )

            unresolved_count += unresolved

            meaningful = (
                contains_meaningful_text(
                    unique_text
                )
            )

            if meaningful:

                combined_blocks.append({
                    "bbox": rectangle,
                    "text": unique_text,
                    "source": "region_ocr"
                })

                recovered_regions += 1

                status = "text_recovered"

            elif (
                raw_ocr_text.strip()
                and not unique_text.strip()
                and duplicates > 0
            ):

                status = "duplicate_text"

            else:

                status = "no_reliable_text"

                needs_review = True

            if report.get(
                "needs_review", False
            ):

                needs_review = True

            region_reports.append({
                "bbox": bbox,
                "area_ratio": round(
                    region["area_ratio"],
                    4
                ),
                "status": status,
                "text": unique_text,
                "original_ocr_text": (
                    raw_ocr_text
                ),
                "duplicate_lines": duplicates,
                "correction_count": (
                    correction_count
                ),
                "unresolved_count": unresolved,
                "ocr_report": report
            })

        except Exception as error:

            needs_review = True

            message = (
                f"Image region OCR failed: "
                f"{error}"
            )

            warnings.append(message)

            region_reports.append({
                "bbox": bbox,
                "status": "failed",
                "error": str(error)
            })

        finally:

            if image is not None:

                image.close()

    if recovered_regions:

        final_text = merge_text_blocks(
            combined_blocks
        )

    else:

        final_text = native_text

    return {
        "text": final_text,
        "native_text": native_text,
        "native_block_count": len(
            native_blocks
        ),
        "image_regions_detected": len(
            image_regions
        ),
        "processed_regions": processed_count,
        "recovered_regions": recovered_regions,
        "skipped_regions": skipped_regions,
        "duplicate_lines_removed": duplicate_lines,
        "region_reports": region_reports,
        "total_correction_count": (
            total_corrections
        ),
        "unresolved_count": unresolved_count,
        "needs_review": needs_review,
        "region_ocr_used": processed_count > 0,
        "warnings": warnings
    }
