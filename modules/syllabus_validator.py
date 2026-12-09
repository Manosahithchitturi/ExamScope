
import re
import time
import unicodedata

from difflib import SequenceMatcher
from functools import lru_cache

import numpy as np

from modules.semantic_engine import (
    encode_batch,
    tokenize
)

from modules.reranking_engine import (
    predict_relevance
)


# ==================================================
# CONFIGURATION
# ==================================================

DIRECT_MATCH_THRESHOLD = 0.85

POSSIBLE_SEMANTIC_MATCH = 0.35

POSSIBLE_KEYWORD_MATCH = 0.40

POSSIBLE_FUZZY_MATCH = 0.75

UNIT_AMBIGUITY_MARGIN = 0.05

MIN_SYLLABUS_CHARACTERS = 100

MIN_SYLLABUS_TOPICS = 3

CROSS_POSSIBLE_RAW = -4.0

CROSS_STRONG_RAW = 2.0

CROSS_STRONG_MARGIN = 2.0

BATCH_PAIR_LIMIT = 256

# Topic absence cannot be proved using
# similarity scores alone.
# Keep uncertain rejection results conservative.

CONSERVATIVE_REJECTION = True


# ==================================================
# STATUS MESSAGES
# ==================================================

STATUS_MESSAGES = {

    "matched":
        "Topic successfully matched in the given syllabus.",

    "needs_review":
        "Possible syllabus match. Verification required.",

    "not_found":
        "Topic not found in the given syllabus.",

    "verification_failed":
        "Unable to verify the complete syllabus content.",

    "subject_not_found":
        "The requested subject was not found in the given syllabus."

}


# ==================================================
# TEXT NORMALIZATION
# ==================================================

def normalize_text(text):

    text = unicodedata.normalize(
        "NFKC",
        str(text or "")
    )

    text = text.casefold()

    text = re.sub(
        r"\[paper_unit:\d+\]",
        " ",
        text
    )

    text = re.sub(
        r"\[\s*\d+\s*m\s*\]",
        " ",
        text
    )

    text = re.sub(
        r"[-–—]",
        " ",
        text
    )

    text = re.sub(
        r"[^\w\s]",
        " ",
        text
    )

    text = re.sub(
        r"\s+",
        " ",
        text
    )

    return text.strip()


def compact_text(text):

    return re.sub(
        r"\s+",
        "",
        normalize_text(text)
    )


@lru_cache(maxsize=10000)
def get_tokens(text):

    return frozenset(
        tokenize(text)
    )


# ==================================================
# SYLLABUS QUALITY VALIDATION
# ==================================================

def validate_syllabus_quality(
    syllabus_text,
    units,
    extraction_report=None
):

    issues = []

    text = str(
        syllabus_text or ""
    )

    if len(text.strip()) < MIN_SYLLABUS_CHARACTERS:

        issues.append(
            "Insufficient syllabus text."
        )

    if not units:

        issues.append(
            "No syllabus units detected."
        )

    total_topics = sum(

        len(
            unit.get("topics", [])
        )

        for unit in units

    )

    if total_topics < MIN_SYLLABUS_TOPICS:

        issues.append(
            "Insufficient syllabus topics."
        )

    replacement_count = text.count(
        "\ufffd"
    )

    if replacement_count > max(
        3,
        len(text) * 0.01
    ):

        issues.append(
            "Possible corrupted PDF text."
        )

    extraction_verified = False

    if extraction_report is not None:

        failed_pages = extraction_report.get(
            "failed_pages",
            None
        )

        if isinstance(
            failed_pages,
            (list, tuple, set)
        ):

            failed_pages = len(
                failed_pages
            )

        total_pages = extraction_report.get(
            "total_pages",
            0
        )

        extracted_pages = extraction_report.get(
            "pages",
            []
        )

        if failed_pages is None:

            issues.append(
                "PDF extraction status is unavailable."
            )

        elif failed_pages:

            issues.append(
                "One or more PDF pages could not be processed."
            )

        if total_pages <= 0:

            issues.append(
                "PDF page count could not be verified."
            )

        if (
            total_pages > 0
            and len(extracted_pages) != total_pages
        ):

            issues.append(
                "Extracted page count does not match PDF page count."
            )

        if (
            total_pages > 0
            and failed_pages == 0
            and len(extracted_pages) == total_pages
        ):

            extraction_verified = True

    return {

        "valid": not issues,

        "extraction_verified":
            extraction_verified,

        "total_units": len(units),

        "total_topics": total_topics,

        "issues": issues

    }


# ==================================================
# COMPLETE SYLLABUS INDEX
# ==================================================

def prepare_topic_index(units):

    records = []

    for unit in units:

        details = {

            item.get(
                "topic", ""
            ).casefold(): item

            for item in unit.get(
                "topic_details",
                []
            )

        }

        for topic in unit.get(
            "topics",
            []
        ):

            topic = str(topic).strip()

            if not topic:

                continue

            detail = details.get(
                topic.casefold(),
                {}
            )

            section = detail.get(
                "section",
                ""
            )

            context = topic

            if section:

                context += (
                    ". Section: "
                    + section
                )

            related = [

                item.get("topic", "")

                for item in unit.get(
                    "topic_details",
                    []
                )

                if section

                and item.get(
                    "section", ""
                ) == section

                and item.get(
                    "topic", ""
                ) != topic

            ][:4]

            if related:

                context += (
                    ". Related topics: "
                    + ", ".join(related)
                )

            records.append({

                "unit":
                    unit.get("number"),

                "unit_name":
                    unit.get("name", ""),

                "topic": topic,

                "section": section,

                "context": context,

                "normalized":
                    normalize_text(topic),

                "compact":
                    compact_text(topic),

                "tokens":
                    get_tokens(topic)

            })

    return records


# ==================================================
# EXACT PHRASE VERIFICATION
# ==================================================

def exact_phrase_match(
    question,
    topic
):

    question = normalize_text(
        question
    )

    topic = normalize_text(
        topic
    )

    if not question or not topic:

        return 0.0

    pattern = (

        r"(?<!\w)"

        + re.escape(topic)

        + r"(?!\w)"

    )

    if re.search(
        pattern,
        question
    ):

        return 1.0

    topic_compact = compact_text(
        topic
    )

    if len(topic_compact) < 7:

        return 0.0

    words = question.split()

    for start in range(len(words)):

        combined = ""

        for end in range(

            start,

            min(
                start + 8,
                len(words)
            )

        ):

            combined += words[end]

            if combined == topic_compact:

                return 0.90

            if len(combined) >= len(
                topic_compact
            ):

                break

    return 0.0


# ==================================================
# KEYWORD VERIFICATION
# ==================================================

def keyword_coverage(
    question_tokens,
    topic_tokens
):

    if not topic_tokens:

        return 0.0

    matched = (
        question_tokens
        & topic_tokens
    )

    return (

        len(matched)

        / len(topic_tokens)

    )


# ==================================================
# FUZZY PHRASE VERIFICATION
# ==================================================

def fuzzy_phrase_match(
    question,
    topic
):

    question = normalize_text(
        question
    )

    topic = normalize_text(
        topic
    )

    if not question or not topic:

        return 0.0

    if len(topic) < 5:

        return 0.0

    question_words = question.split()

    topic_words = topic.split()

    topic_length = len(
        topic_words
    )

    best_score = 0.0

    sizes = {

        max(
            1,
            topic_length - 1
        ),

        topic_length,

        topic_length + 1

    }

    for size in sizes:

        if size > len(question_words):

            continue

        for start in range(

            len(question_words)
            - size
            + 1

        ):

            fragment = " ".join(

                question_words[
                    start:start + size
                ]

            )

            matcher = SequenceMatcher(

                None,

                fragment,

                topic

            )

            if matcher.quick_ratio() <= best_score:

                continue

            score = matcher.ratio()

            best_score = max(

                best_score,

                score

            )

            if best_score >= 0.98:

                return best_score

    return best_score


# ==================================================
# SEMANTIC VERIFICATION
# ==================================================

def semantic_similarity(
    questions,
    records
):

    if not questions or not records:

        return np.zeros((

            len(questions),

            len(records)

        ), dtype=np.float32)

    topics = [

        record["topic"]

        for record in records

    ]

    contexts = [

        record["context"]

        for record in records

    ]

    texts = list(

        dict.fromkeys(

            questions
            + topics
            + contexts

        )

    )

    embeddings = encode_batch(
        texts
    )

    vectors = dict(

        zip(
            texts,
            embeddings
        )

    )

    def matrix(items):

        result = np.asarray([

            vectors[item]

            for item in items

        ], dtype=np.float32)

        norms = np.linalg.norm(

            result,

            axis=1,

            keepdims=True

        )

        return result / np.maximum(

            norms,

            1e-9

        )

    question_vectors = matrix(
        questions
    )

    topic_vectors = matrix(
        topics
    )

    context_vectors = matrix(
        contexts
    )

    direct_scores = np.clip(

        question_vectors
        @ topic_vectors.T,

        0.0,

        1.0

    )

    context_scores = np.clip(

        question_vectors
        @ context_vectors.T,

        0.0,

        1.0

    )

    return np.maximum(

        direct_scores,

        context_scores

    )


# ==================================================
# PRIMARY EVIDENCE CALCULATION
# ==================================================

def calculate_evidence(
    question,
    record,
    semantic_score
):

    exact = exact_phrase_match(

        question,

        record["topic"]

    )

    keyword = keyword_coverage(

        get_tokens(question),

        record["tokens"]

    )

    fuzzy = fuzzy_phrase_match(

        question,

        record["topic"]

    )

    semantic = float(
        semantic_score
    )

    evidence_score = max(

        exact,

        0.65 * semantic
        + 0.25 * keyword
        + 0.10 * fuzzy

    )

    possible_match = (

        exact > 0

        or keyword >=
        POSSIBLE_KEYWORD_MATCH

        or fuzzy >=
        POSSIBLE_FUZZY_MATCH

        or semantic >=
        POSSIBLE_SEMANTIC_MATCH

    )

    return {

        "topic":
            record["topic"],

        "unit":
            record["unit"],

        "unit_name":
            record["unit_name"],

        "section":
            record["section"],

        "context":
            record["context"],

        "exact_score":
            round(exact, 4),

        "keyword_score":
            round(keyword, 4),

        "fuzzy_score":
            round(fuzzy, 4),

        "semantic_score":
            round(semantic, 4),

        "evidence_score":
            round(evidence_score, 4),

        "possible_match":
            bool(possible_match),

        "cross_encoder_checked":
            False,

        "cross_encoder_raw":
            None

    }


# ==================================================
# CROSS-ENCODER FULL SYLLABUS VERIFICATION
# ==================================================

def verify_rejections_with_cross_encoder(
    question_evidence
):

    if not question_evidence:

        return {}

    all_pairs = []

    positions = []

    for index, item in enumerate(
        question_evidence
    ):

        question = item[
            "question"
        ]

        evidence = item[
            "evidence"
        ]

        start = len(all_pairs)

        # Search every extracted syllabus topic.

        for candidate in evidence:

            all_pairs.append((

                question,

                candidate["context"]

            ))

        positions.append({

            "index": index,

            "start": start,

            "end": len(all_pairs),

            "evidence": evidence

        })

    print(

        "[ExamScope Validator] "

        "Final Cross-Encoder verification:",

        len(question_evidence),

        "questions,",

        len(all_pairs),

        "topic comparisons"

    )

    all_scores = []

    try:

        for start in range(

            0,

            len(all_pairs),

            BATCH_PAIR_LIMIT

        ):

            batch = all_pairs[

                start:

                start + BATCH_PAIR_LIMIT

            ]

            scores = predict_relevance(
                batch
            )

            if len(scores) != len(batch):

                raise ValueError(
                    "Incomplete Cross-Encoder output."
                )

            if not np.isfinite(scores).all():

                raise ValueError(
                    "Invalid Cross-Encoder scores."
                )

            all_scores.extend(

                float(score)

                for score in scores

            )

    except Exception as error:

        print(

            "[ExamScope Validator] "

            "Cross-Encoder verification failed:",

            error

        )

        return {

            index: {

                "completed": False,

                "error": str(error)

            }

            for index in range(
                len(question_evidence)
            )

        }

    results = {}

    for item in positions:

        evidence = item[
            "evidence"
        ]

        scores = all_scores[

            item["start"]:

            item["end"]

        ]

        for candidate, score in zip(
            evidence,
            scores
        ):

            candidate[
                "cross_encoder_checked"
            ] = True

            candidate[
                "cross_encoder_raw"
            ] = round(score, 4)

            if score >= CROSS_POSSIBLE_RAW:

                candidate[
                    "possible_match"
                ] = True

        cross_ranked = sorted(

            evidence,

            key=lambda candidate:
                candidate["cross_encoder_raw"],

            reverse=True

        )

        best = (
            cross_ranked[0]
            if cross_ranked
            else None
        )

        results[item["index"]] = {

            "completed": True,

            "checked_topics":
                len(evidence),

            "best_match": best,

            "best_raw_score": (

                best["cross_encoder_raw"]

                if best

                else None

            )

        }

    return results


# ==================================================
# DIRECT MATCH VALIDATION
# ==================================================

def has_strong_direct_match(evidence):

    ranked = sorted(

        evidence,

        key=lambda candidate:
            candidate["evidence_score"],

        reverse=True

    )

    if not ranked:

        return False

    best = ranked[0]

    competitors = [

        candidate["evidence_score"]

        for candidate in ranked[1:]

        if candidate["unit"] != best["unit"]

    ]

    margin = (

        best["evidence_score"]

        - max(
            competitors,
            default=0.0
        )

    )

    return (

        best["exact_score"]
        >= DIRECT_MATCH_THRESHOLD

        and best["semantic_score"]
        >= POSSIBLE_SEMANTIC_MATCH

        and margin
        >= UNIT_AMBIGUITY_MARGIN

    )


# ==================================================
# FINAL CLASSIFICATION
# ==================================================

def classify_evidence(

    question,

    evidence,

    quality,

    full_search_completed=True,

    subject_verified=False,

    cross_result=None

):

    ranked = sorted(

        evidence,

        key=lambda candidate:
            candidate["evidence_score"],

        reverse=True

    )

    best = (
        ranked[0]
        if ranked
        else None
    )

    candidates = [

        candidate

        for candidate in ranked

        if candidate["possible_match"]

    ]

    cross_completed = bool(

        cross_result

        and cross_result.get(
            "completed",
            False
        )

    )

    status = "needs_review"

    reason = ""

    if (

        not quality["valid"]

        or not full_search_completed

    ):

        status = "verification_failed"

        reason = (
            "Complete syllabus verification "
            "could not be performed."
        )

    elif not subject_verified:

        status = "needs_review"

        reason = (
            "The selected subject section "
            "has not been verified."
        )

    elif has_strong_direct_match(
        evidence
    ):

        status = "matched"

        reason = (
            "Direct syllabus phrase and "
            "semantic evidence agree."
        )

    elif candidates:

        status = "needs_review"

        reason = (
            "Relevant syllabus evidence exists, "
            "but the exact match is uncertain."
        )

        if cross_completed:

            cross_best = cross_result.get(
                "best_match"
            )

            if cross_best:

                reason = (
                    "Additional Cross-Encoder "
                    "evidence was evaluated. "
                    "The candidate requires verification."
                )

                if cross_best[
                    "cross_encoder_raw"
                ] >= CROSS_STRONG_RAW:

                    best = cross_best

    elif not quality[
        "extraction_verified"
    ]:

        status = "needs_review"

        reason = (
            "PDF extraction completeness "
            "has not been verified."
        )

    elif not cross_completed:

        status = "needs_review"

        reason = (
            "Final Cross-Encoder verification "
            "was not completed."
        )

    elif CONSERVATIVE_REJECTION:

        status = "needs_review"

        reason = (
            "All extracted syllabus topics were "
            "checked, but the available evidence "
            "cannot establish topic absence conclusively."
        )

    else:

        status = "not_found"

        best = None

        reason = (
            "No sufficient matching evidence "
            "was detected after all configured "
            "syllabus verification methods."
        )

    methods = [

        "Exact phrase matching",

        "Normalized compound matching",

        "Keyword matching",

        "Fuzzy matching",

        "Semantic similarity",

        "Complete topic index search"

    ]

    if cross_completed:

        methods.append(
            "Full syllabus Cross-Encoder verification"
        )

    return {

        "question": question,

        "status": status,

        "message":
            STATUS_MESSAGES[status],

        "reason": reason,

        "best_match": best,

        "possible_matches":
            candidates[:5],

        "checked_topics":
            len(evidence),

        "checked_units":
            quality["total_units"],

        "full_search_completed":
            full_search_completed,

        "extraction_verified":
            quality["extraction_verified"],

        "subject_verified":
            subject_verified,

        "cross_encoder_verified":
            cross_completed,

        "cross_encoder_result":
            cross_result,

        "verification_methods":
            methods

    }


# ==================================================
# MAIN BATCH VERIFICATION ENGINE
# ==================================================

def validate_questions(

    questions,

    syllabus_text,

    units,

    extraction_report=None,

    subject_verified=False

):

    start_time = time.perf_counter()

    quality = validate_syllabus_quality(

        syllabus_text,

        units,

        extraction_report

    )

    records = prepare_topic_index(
        units
    )

    questions = [

        str(question or "").strip()

        for question in questions

    ]

    results = {}

    all_evidence = {}

    pending_cross = []

    pending_indexes = []

    if questions and quality["valid"] and records:

        print(

            "[ExamScope Validator] Checking",

            len(questions),

            "questions against all",

            len(records),

            "syllabus topics..."

        )

        try:

            semantic_scores = semantic_similarity(

                questions,

                records

            )

            if not np.isfinite(
                semantic_scores
            ).all():

                raise ValueError(
                    "Invalid semantic scores."
                )

        except Exception as error:

            print(

                "[ExamScope Validator] "

                "Semantic verification failed:",

                error

            )

            semantic_scores = None

    else:

        semantic_scores = None

    for qi, question in enumerate(
        questions
    ):

        if (

            semantic_scores is None

            or not normalize_text(question)

        ):

            results[qi] = classify_evidence(

                question,

                [],

                quality,

                full_search_completed=False,

                subject_verified=subject_verified

            )

            continue

        evidence = [

            calculate_evidence(

                question,

                record,

                semantic_scores[qi, ti]

            )

            for ti, record in enumerate(
                records
            )

        ]

        all_evidence[qi] = evidence

        # Strong direct matches do not require
        # unnecessary Cross-Encoder comparisons.

        if has_strong_direct_match(
            evidence
        ):

            results[qi] = classify_evidence(

                question,

                evidence,

                quality,

                subject_verified=subject_verified

            )

            continue

        possible_matches = any(

            candidate["possible_match"]

            for candidate in evidence

        )

        # Run complete Cross-Encoder verification
        # only before potential rejection.

        if (

            not possible_matches

            and quality["extraction_verified"]

            and subject_verified

        ):

            pending_cross.append({

                "question": question,

                "evidence": evidence

            })

            pending_indexes.append(qi)

        else:

            results[qi] = classify_evidence(

                question,

                evidence,

                quality,

                subject_verified=subject_verified

            )

    cross_results = {}

    if pending_cross:

        cross_results = (
            verify_rejections_with_cross_encoder(
                pending_cross
            )
        )

    for index, qi in enumerate(
        pending_indexes
    ):

        results[qi] = classify_evidence(

            questions[qi],

            all_evidence[qi],

            quality,

            subject_verified=subject_verified,

            cross_result=cross_results.get(
                index
            )

        )

    ordered_results = [

        results[index]

        for index in range(
            len(questions)
        )

    ]

    summary = {

        "quality": quality,

        "results": ordered_results,

        "total_questions":
            len(questions),

        "matched": 0,

        "needs_review": 0,

        "not_found": 0,

        "verification_failed": 0,

        "cross_verified_questions": 0,

        "cross_topic_comparisons": 0,

        "processing_time": 0.0

    }

    for result in ordered_results:

        status = result[
            "status"
        ]

        if status in summary:

            summary[status] += 1

        if result[
            "cross_encoder_verified"
        ]:

            summary[
                "cross_verified_questions"
            ] += 1

            summary[
                "cross_topic_comparisons"
            ] += result[
                "checked_topics"
            ]

    summary["processing_time"] = round(

        time.perf_counter()
        - start_time,

        2

    )

    print(
        "\n[ExamScope Validator] Verification Complete"
    )

    print(
        "Matched:",
        summary["matched"]
    )

    print(
        "Needs Review:",
        summary["needs_review"]
    )

    print(
        "Not Found:",
        summary["not_found"]
    )

    print(
        "Verification Failed:",
        summary["verification_failed"]
    )

    print(
        "Cross-Verified Questions:",
        summary["cross_verified_questions"]
    )

    print(
        "Cross-Encoder Comparisons:",
        summary["cross_topic_comparisons"]
    )

    print(
        "Verification Time:",
        summary["processing_time"],
        "seconds"
    )

    return summary


# ==================================================
# SINGLE QUESTION VERIFICATION
# ==================================================

def validate_question(

    question,

    syllabus_text,

    units,

    extraction_report=None,

    subject_verified=False

):

    summary = validate_questions(

        [question],

        syllabus_text,

        units,

        extraction_report,

        subject_verified

    )

    return summary["results"][0]
