
import re

import pytesseract

from PIL import Image


MIN_ORIENTATION_CONFIDENCE = 15.0

MIN_FALLBACK_CONFIDENCE = 55.0

MIN_FALLBACK_MARGIN = 8.0

ORIENTATION_TIMEOUT = 10

FALLBACK_TIMEOUT = 10

VALID_ROTATIONS = (0, 90, 180, 270)


def prepare_preview(image, max_dimension=1500):
    """
    Create a smaller image for orientation testing
    without modifying the original image.
    """

    preview = image.copy()

    preview.thumbnail(
        (max_dimension, max_dimension),
        Image.Resampling.LANCZOS
    )

    return preview


def rotate_image(image, clockwise_angle):
    """
    Tesseract reports clockwise correction.
    Pillow uses counterclockwise rotation.
    """

    angle = int(clockwise_angle) % 360

    if angle == 0:
        return image.copy()

    return image.rotate(
        -angle,
        expand=True,
        fillcolor="white"
    )


def detect_orientation(image):
    """
    Detect orientation using Tesseract OSD.
    """

    try:

        result = pytesseract.image_to_osd(
            image,
            output_type=pytesseract.Output.DICT,
            timeout=ORIENTATION_TIMEOUT
        )

        rotation = int(
            result.get("rotate", 0)
        )

        confidence = float(
            result.get(
                "orientation_conf", 0
            )
        )

        return {
            "success": True,
            "rotation": rotation,
            "confidence": confidence,
            "script": result.get("script"),
            "script_confidence": float(
                result.get("script_conf", 0)
            ),
            "reliable": (
                rotation in VALID_ROTATIONS
                and confidence
                >= MIN_ORIENTATION_CONFIDENCE
            ),
            "error": None
        }

    except Exception as error:

        return {
            "success": False,
            "rotation": 0,
            "confidence": 0.0,
            "script": None,
            "script_confidence": 0.0,
            "reliable": False,
            "error": str(error)
        }


def evaluate_orientation(image):
    """
    Estimate OCR readability using word
    confidence and recognizable text.
    """

    try:

        data = pytesseract.image_to_data(
            image,
            lang="eng",
            config="--psm 11",
            output_type=pytesseract.Output.DICT,
            timeout=FALLBACK_TIMEOUT
        )

        confidence_values = []

        readable_words = []

        total_words = 0

        for text, confidence in zip(
            data.get("text", []),
            data.get("conf", [])
        ):

            text = str(text).strip()

            if not text:
                continue

            try:
                confidence = float(confidence)

            except (ValueError, TypeError):
                continue

            if confidence < 0:
                continue

            total_words += 1

            confidence_values.append(
                confidence
            )

            if (
                confidence >= 50
                and re.search(
                    r"[A-Za-z]{3,}",
                    text
                )
            ):

                readable_words.append(text)

        if not confidence_values:

            return {
                "score": 0.0,
                "average_confidence": 0.0,
                "word_count": 0,
                "readable_words": 0
            }

        average_confidence = (
            sum(confidence_values)
            / len(confidence_values)
        )

        readable_ratio = (
            len(readable_words)
            / max(total_words, 1)
        )

        word_count_factor = min(
            len(readable_words) / 15,
            1.0
        )

        score = (
            average_confidence * 0.65
            + readable_ratio * 25
            + word_count_factor * 10
        )

        return {
            "score": round(score, 2),
            "average_confidence": round(
                average_confidence, 2
            ),
            "word_count": total_words,
            "readable_words": len(
                readable_words
            )
        }

    except Exception as error:

        return {
            "score": 0.0,
            "average_confidence": 0.0,
            "word_count": 0,
            "readable_words": 0,
            "error": str(error)
        }


def test_fallback_orientations(image):
    """
    Compare possible rotations when OSD
    cannot confidently identify orientation.
    """

    preview = prepare_preview(image)

    candidates = []

    try:

        # Test the original orientation first.

        baseline = evaluate_orientation(
            preview
        )

        baseline["rotation"] = 0

        candidates.append(baseline)

        # Avoid unnecessary rotation tests
        # when the original image is readable.

        if (
            baseline["average_confidence"] >= 85
            and baseline["readable_words"] >= 15
            and baseline["score"] >= 80
        ):

            return {
                "rotation": 0,
                "reliable": True,
                "score": baseline["score"],
                "margin": None,
                "candidates": candidates
            }

        for angle in (90, 180, 270):

            rotated = rotate_image(
                preview,
                angle
            )

            try:

                result = evaluate_orientation(
                    rotated
                )

                result["rotation"] = angle

                candidates.append(result)

            finally:

                rotated.close()

        ranked = sorted(
            candidates,
            key=lambda item: item["score"],
            reverse=True
        )

        best = ranked[0]

        second = ranked[1]

        margin = (
            best["score"]
            - second["score"]
        )

        reliable = (
            best["score"]
            >= MIN_FALLBACK_CONFIDENCE

            and margin
            >= MIN_FALLBACK_MARGIN

            and best["readable_words"] >= 5
        )

        return {
            "rotation": (
                best["rotation"]
                if reliable else 0
            ),
            "reliable": reliable,
            "score": best["score"],
            "margin": round(margin, 2),
            "candidates": ranked
        }

    finally:

        preview.close()


def correct_image_orientation(
    image,
    allow_fallback=True
):
    """
    Automatically correct image orientation.

    Returns a new image and orientation
    metadata. The original image is preserved.
    """

    from modules.pdf_extractor import (
        configure_tesseract
    )

    configure_tesseract()

    osd_result = detect_orientation(
        image
    )

    rotation = 0

    method = "unchanged"

    needs_review = False

    fallback_result = None

    if osd_result["reliable"]:

        rotation = osd_result["rotation"]

        method = "osd"

    elif allow_fallback:

        fallback_result = (
            test_fallback_orientations(image)
        )

        if fallback_result["reliable"]:

            rotation = (
                fallback_result["rotation"]
            )

            method = "fallback"

        else:

            needs_review = True

            method = "uncertain"

    else:

        needs_review = True

        method = "uncertain"

    corrected_image = rotate_image(
        image,
        rotation
    )

    return {
        "image": corrected_image,
        "rotation": rotation,
        "orientation_corrected": rotation != 0,
        "method": method,
        "orientation_confidence": (
            osd_result["confidence"]
        ),
        "orientation_needs_review": needs_review,
        "original_size": list(image.size),
        "corrected_size": list(
            corrected_image.size
        ),
        "osd_result": osd_result,
        "fallback_result": fallback_result
    }
