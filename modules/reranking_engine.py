
import re
import time
import threading

import numpy as np

from sentence_transformers import CrossEncoder


# ==================================================
# CONFIGURATION
# ==================================================

MODEL_NAME = "cross-encoder/ms-marco-MiniLM-L6-v2"

DEVICE = "cpu"
BATCH_SIZE = 32

MIN_CANDIDATES = 5
MEDIUM_CANDIDATES = 10
MAX_CANDIDATES = 15

TOP_K = MAX_CANDIDATES

MIN_MATCH_SCORE = 0.43
MIN_RERANK_SCORE = MIN_MATCH_SCORE

STRONG_MATCH_SCORE = 0.90
STRONG_MATCH_MARGIN = 0.15

MIN_FINAL_MARGIN = 0.04

MAX_EVIDENCE_BOOST = 0.20

MIN_CROSS_RELEVANCE = 0.65
MIN_CROSS_ADVANTAGE = 0.25

_model = None
_model_lock = threading.RLock()


# ==================================================
# MODEL LOADING
# ==================================================

def get_reranker():

    global _model

    with _model_lock:

        if _model is None:

            print(
                "[ExamScope AI] Loading adaptive reranker..."
            )

            _model = CrossEncoder(
                MODEL_NAME,
                device=DEVICE,
                local_files_only=True
            )

            print(
                "[ExamScope AI] Adaptive reranker ready."
            )

    return _model


# ==================================================
# TEXT CLEANING
# ==================================================

def clean_text(text):

    text = str(text or "")

    text = re.sub(
        r"\[PAPER_UNIT:\d+\]",
        " ",
        text,
        flags=re.IGNORECASE
    )

    text = re.sub(
        r"\[\s*\d+\s*M\s*\]",
        " ",
        text,
        flags=re.IGNORECASE
    )

    text = re.sub(
        r"\s+",
        " ",
        text
    )

    return text.strip()


# ==================================================
# CANDIDATE HELPERS
# ==================================================

def get_record(candidate):

    return candidate.get(
        "record",
        candidate
    )


def get_unit(candidate):

    record = get_record(candidate)

    return record.get(
        "unit_number",
        record.get("unit")
    )


def get_topic(candidate):

    record = get_record(candidate)

    return record.get(
        "topic",
        ""
    )


def candidate_key(candidate):

    return (
        str(get_unit(candidate)),
        get_topic(candidate).casefold()
    )


def sort_candidates(candidates):

    return sorted(
        candidates,
        key=lambda item: float(
            item.get("score", 0.0)
        ),
        reverse=True
    )


# ==================================================
# DYNAMIC CANDIDATE SELECTION
# ==================================================

def select_candidates(candidates):

    if not candidates:
        return []

    ranked = sort_candidates(candidates)

    best_score = float(
        ranked[0]["score"]
    )

    second_score = (
        float(ranked[1]["score"])
        if len(ranked) > 1
        else 0.0
    )

    margin = best_score - second_score

    if (
        best_score >= 0.85
        and margin >= 0.12
    ):

        limit = MIN_CANDIDATES

    elif (
        best_score >= 0.60
        and margin >= 0.06
    ):

        limit = MEDIUM_CANDIDATES

    else:

        limit = MAX_CANDIDATES

    selected = []
    seen = set()

    def add_candidate(candidate):

        key = candidate_key(candidate)

        if key not in seen:

            selected.append(candidate)
            seen.add(key)

    # Preserve the strongest primary candidates.

    for candidate in ranked[:3]:

        add_candidate(candidate)

    # Include relevant alternatives from other units.

    represented_units = {
        str(get_unit(item))
        for item in selected
    }

    for candidate in ranked:

        if len(selected) >= limit:
            break

        unit = str(
            get_unit(candidate)
        )

        score = float(
            candidate["score"]
        )

        if (
            unit not in represented_units
            and score >= max(
                0.20,
                best_score - 0.25
            )
        ):

            add_candidate(candidate)

            represented_units.add(unit)

    # Fill remaining positions by primary ranking.

    for candidate in ranked:

        if len(selected) >= limit:
            break

        add_candidate(candidate)

    return sort_candidates(selected)


# ==================================================
# RERANKING REQUIREMENT
# ==================================================

def needs_reranking(candidates):

    if len(candidates) < 2:
        return False

    ranked = sort_candidates(
        candidates
    )

    best = ranked[0]

    best_score = float(
        best["score"]
    )

    phrase_score = float(
        best.get("phrase_score", 0.0)
    )

    competitor = max(
        [
            float(item["score"])
            for item in ranked[1:]
            if get_unit(item) != get_unit(best)
        ],
        default=float(ranked[1]["score"])
    )

    margin = best_score - competitor

    # Skip only when multiple forms of
    # strong primary evidence are available.

    if (
        best_score >= STRONG_MATCH_SCORE
        and phrase_score >= 0.85
        and margin >= STRONG_MATCH_MARGIN
    ):

        return False

    return True


# ==================================================
# TOPIC CONTEXT
# ==================================================

def build_topic_context(candidate):

    record = get_record(candidate)

    topic = clean_text(
        record.get("topic", "")
    )

    section = clean_text(
        record.get("section", "")
    )

    context = clean_text(
        record.get("context", "")
    )

    if context:
        return context

    if section:

        return (
            topic
            + ". Section: "
            + section
        )

    return topic


# ==================================================
# CROSS-ENCODER INFERENCE
# ==================================================

def predict_relevance(pairs):

    if not pairs:

        return np.array(
            [],
            dtype=np.float32
        )

    model = get_reranker()

    with _model_lock:

        scores = model.predict(
            pairs,
            batch_size=BATCH_SIZE,
            show_progress_bar=False,
            convert_to_numpy=True
        )

    return np.asarray(
        scores,
        dtype=np.float32
    ).reshape(-1)


def normalize_scores(scores):

    scores = np.asarray(
        scores,
        dtype=np.float32
    )

    scores = np.clip(
        scores,
        -30,
        30
    )

    return 1.0 / (
        1.0 + np.exp(-scores)
    )


# ==================================================
# PRIMARY RESULT PRESERVATION
# ==================================================

def preserve_candidates(
    candidates,
    reason="Primary evidence preserved"
):

    return [
        {
            **candidate,

            "primary_score": float(
                candidate["score"]
            ),

            "final_score": float(
                candidate["score"]
            ),

            "reranked": False,

            "evidence_boost": 0.0,

            "reranking_decision": reason
        }

        for candidate in sort_candidates(
            candidates
        )
    ]


# ==================================================
# ADAPTIVE EVIDENCE SCORING
# ==================================================

def apply_evidence(
    candidates,
    raw_scores
):

    candidates = sort_candidates(
        candidates
    )

    if not candidates:
        return []

    relevance_scores = normalize_scores(
        raw_scores
    )

    if len(relevance_scores) != len(candidates):

        return preserve_candidates(
            candidates,
            "Invalid reranking response"
        )

    primary_best = candidates[0]

    primary_best_score = float(
        primary_best["score"]
    )

    primary_best_relevance = float(
        relevance_scores[0]
    )

    results = []

    for index, candidate in enumerate(
        candidates
    ):

        primary_score = float(
            candidate["score"]
        )

        relevance = float(
            relevance_scores[index]
        )

        advantage = (
            relevance
            - primary_best_relevance
        )

        phrase_score = float(
            candidate.get(
                "phrase_score",
                0.0
            )
        )

        evidence_boost = 0.0

        decision = (
            "Primary evidence preserved"
        )

        # Cross-Encoder evidence can support
        # a candidate but cannot lower its score.

        if (
            relevance >= MIN_CROSS_RELEVANCE
            and primary_score >= 0.25
        ):

            if index == 0:

                evidence_boost = (
                    0.04 * relevance
                )

                decision = (
                    "Primary match supported"
                )

            elif (
                advantage >= MIN_CROSS_ADVANTAGE
                and primary_score
                >= primary_best_score - 0.20
            ):

                evidence_boost = min(
                    MAX_EVIDENCE_BOOST,
                    advantage * MAX_EVIDENCE_BOOST
                )

                decision = (
                    "Strong alternative evidence"
                )

        # Preserve strong explicit phrase evidence
        # when an alternative is weakly supported.

        if (
            index != 0
            and primary_best.get(
                "phrase_score", 0.0
            ) >= 0.85
            and primary_best_score >= 0.80
            and phrase_score < 0.50
        ):

            evidence_boost *= 0.50

        final_score = min(
            1.0,
            primary_score + evidence_boost
        )

        results.append({
            **candidate,

            "primary_score": primary_score,

            "cross_encoder_raw": float(
                raw_scores[index]
            ),

            "cross_encoder_score": relevance,

            "evidence_boost": round(
                evidence_boost,
                4
            ),

            "final_score": round(
                final_score,
                4
            ),

            "reranked": True,

            "reranking_decision": decision
        })

    results.sort(
        key=lambda item: item["final_score"],
        reverse=True
    )

    return results


# ==================================================
# SINGLE QUESTION RERANKING
# ==================================================

def rerank_candidates(
    question,
    candidates,
    top_k=None
):

    question = clean_text(question)

    ranked = sort_candidates(
        candidates
    )

    if not ranked:
        return []

    selected = select_candidates(
        ranked
    )

    if top_k is not None:

        selected = selected[
            :max(1, int(top_k))
        ]

    if (
        not question
        or not needs_reranking(ranked)
    ):

        return preserve_candidates(
            ranked
        )

    pairs = [
        (
            question,
            build_topic_context(candidate)
        )

        for candidate in selected
    ]

    try:

        raw_scores = predict_relevance(
            pairs
        )

        evaluated = apply_evidence(
            selected,
            raw_scores
        )

    except Exception as error:

        print(
            "[ExamScope AI] Reranking unavailable:",
            error
        )

        return preserve_candidates(
            ranked,
            "Model fallback"
        )

    selected_keys = {
        candidate_key(item)
        for item in selected
    }

    remaining = [
        item
        for item in ranked
        if candidate_key(item)
        not in selected_keys
    ]

    # Keep candidates outside the shortlist
    # available for final confidence comparisons.

    results = (
        evaluated
        + preserve_candidates(remaining)
    )

    return sorted(
        results,
        key=lambda item: item["final_score"],
        reverse=True
    )


# ==================================================
# BATCH RERANKING
# ==================================================

def rerank_batch(question_candidates):

    start_time = time.perf_counter()

    results = {}

    all_pairs = []
    pending = []

    for index, item in enumerate(
        question_candidates
    ):

        question = clean_text(
            item.get("question", "")
        )

        ranked = sort_candidates(
            item.get("candidates", [])
        )

        if not ranked:

            results[index] = []

            continue

        if (
            not question
            or not needs_reranking(ranked)
        ):

            results[index] = preserve_candidates(
                ranked
            )

            continue

        selected = select_candidates(
            ranked
        )

        start = len(all_pairs)

        for candidate in selected:

            all_pairs.append((
                question,
                build_topic_context(candidate)
            ))

        pending.append({
            "index": index,
            "start": start,
            "selected": selected,
            "ranked": ranked
        })

    if not all_pairs:

        return [
            results.get(index, [])

            for index in range(
                len(question_candidates)
            )
        ]

    print(
        "[ExamScope AI] Adaptive reranking:",
        len(pending),
        "questions,",
        len(all_pairs),
        "candidate pairs"
    )

    try:

        raw_scores = predict_relevance(
            all_pairs
        )

        if len(raw_scores) != len(all_pairs):

            raise ValueError(
                "Unexpected reranking output size"
            )

    except Exception as error:

        print(
            "[ExamScope AI] Batch reranking failed:",
            error
        )

        for item in pending:

            results[item["index"]] = (
                preserve_candidates(
                    item["ranked"],
                    "Model fallback"
                )
            )

        return [
            results.get(index, [])

            for index in range(
                len(question_candidates)
            )
        ]

    corrected_rankings = 0

    for item in pending:

        start = item["start"]

        selected = item["selected"]

        end = start + len(selected)

        evaluated = apply_evidence(
            selected,
            raw_scores[start:end]
        )

        selected_keys = {
            candidate_key(candidate)

            for candidate in selected
        }

        remaining = [
            candidate

            for candidate in item["ranked"]

            if candidate_key(candidate)
            not in selected_keys
        ]

        final_candidates = (
            evaluated
            + preserve_candidates(remaining)
        )

        final_candidates.sort(
            key=lambda candidate:
            candidate["final_score"],
            reverse=True
        )

        if (
            final_candidates
            and candidate_key(
                final_candidates[0]
            )
            != candidate_key(
                item["ranked"][0]
            )
        ):

            corrected_rankings += 1

        results[item["index"]] = (
            final_candidates
        )

    elapsed = round(
        time.perf_counter() - start_time,
        2
    )

    print(
        "[ExamScope AI] Changed rankings:",
        corrected_rankings
    )

    print(
        "[ExamScope AI] Reranking time:",
        elapsed,
        "seconds"
    )

    return [
        results.get(index, [])

        for index in range(
            len(question_candidates)
        )
    ]


# ==================================================
# FINAL VALIDATION
# ==================================================

def validate_match(candidates):

    if not candidates:

        return {
            "status": "Unmapped",
            "best_match": None,
            "margin": 0.0
        }

    ranked = sorted(
        candidates,

        key=lambda item: item.get(
            "final_score",
            item["score"]
        ),

        reverse=True
    )

    best = ranked[0]

    best_score = float(
        best.get(
            "final_score",
            best["score"]
        )
    )

    competitors = [
        float(
            candidate.get(
                "final_score",
                candidate["score"]
            )
        )

        for candidate in ranked[1:]

        if get_unit(candidate)
        != get_unit(best)
    ]

    if competitors:

        competitor = max(competitors)

    elif len(ranked) > 1:

        competitor = float(
            ranked[1].get(
                "final_score",
                ranked[1]["score"]
            )
        )

    else:

        competitor = 0.0

    margin = best_score - competitor

    if best_score < MIN_MATCH_SCORE:

        status = "Unmapped"

    elif margin < MIN_FINAL_MARGIN:

        status = "Needs Review"

    elif (
        best_score >= 0.75
        and margin >= 0.10
    ):

        status = "High"

    else:

        status = "Medium"

    return {
        "status": status,

        "best_match": best,

        "margin": round(
            margin,
            4
        )
    }


# ==================================================
# ENGINE STATUS
# ==================================================

def get_reranker_status():

    return {
        "model": MODEL_NAME,
        "device": DEVICE,
        "loaded": _model is not None,

        "mode": "Adaptive Evidence-Based Reranking",

        "min_candidates": MIN_CANDIDATES,
        "medium_candidates": MEDIUM_CANDIDATES,
        "max_candidates": MAX_CANDIDATES,

        "batch_size": BATCH_SIZE,

        "max_evidence_boost": MAX_EVIDENCE_BOOST,

        "primary_score_preservation": True,

        "unit_diversity": True,

        "offline_model": True
    }
