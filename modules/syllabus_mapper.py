
import re
import math
import time
import unicodedata

from collections import Counter

import numpy as np

from modules.semantic_engine import (
    encode_batch,
    tokenize,
    topic_keyword_coverage
)

from modules.reranking_engine import rerank_batch


# ==================================================
# CONFIGURATION
# ==================================================

ENABLE_RERANKING = True

MIN_MATCH_SCORE = 0.43
MIN_SEMANTIC_SCORE = 0.30

HIGH_CONFIDENCE_SCORE = 0.78
AMBIGUITY_MARGIN = 0.045

UNIT_PATTERN = re.compile(
    r"\b(?:UNIT|MODULE|CHAPTER)\s*[-–—:]?\s*"
    r"(VIII|VII|III|VI|IV|IX|II|V|X|I|\d{1,2})\b"
    r"\s*[:.\-–—]?\s*",
    re.IGNORECASE
)

REFERENCE_PATTERN = re.compile(
    r"^\s*(?:TEXT\s*BOOKS?|REFERENCE\s*BOOKS?|"
    r"REFERENCES?|SUGGESTED\s+READINGS?|"
    r"WEB\s+REFERENCES?|ONLINE\s+RESOURCES?|"
    r"ONLINE\s+LEARNING\s+RESOURCES?)\s*:?",
    re.IGNORECASE | re.MULTILINE
)

PAPER_UNIT_PATTERN = re.compile(
    r"\[PAPER_UNIT:(\d+)\]",
    re.IGNORECASE
)

INSTRUCTION_PATTERN = re.compile(
    r"\b(?:explain|describe|define|discuss|compare|"
    r"construct|calculate|derive|prove|design|"
    r"generate|identify|illustrate|evaluate|"
    r"analyze|analyse|justify|write|draw|perform|"
    r"demonstrate|differentiate|determine|show|"
    r"what|why|how|compute|find|solve|state|list|"
    r"develop|implement|elaborate|contrast|give)\b",
    re.IGNORECASE
)

EXAMPLE_BOUNDARY_PATTERN = re.compile(
    r"\b(?:for the following|"
    r"given below|"
    r"given as follows|"
    r"where the following|"
    r"assume that|"
    r"numbered from|"
    r"consider the following|"
    r"with the following input|"
    r"for the given input)\b",
    re.IGNORECASE
)


# ==================================================
# TEXT CLEANING
# ==================================================

def clean_text(text):

    text = unicodedata.normalize(
        "NFKC",
        str(text or "")
    )

    text = text.replace("\u200b", "")
    text = text.replace("\u00a0", " ")

    text = re.sub(r"\s+", " ", text)

    return text.strip(" ,;:-")


def roman_to_number(value):

    if value.isdigit():
        return int(value)

    return {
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
    }.get(value.upper())


def get_paper_unit(question):

    match = PAPER_UNIT_PATTERN.search(
        question
    )

    return int(match.group(1)) if match else None


def remove_paper_marker(question):

    return PAPER_UNIT_PATTERN.sub(
        "",
        question
    ).strip()


def clean_question(question):

    question = remove_paper_marker(
        question
    )

    question = re.sub(
        r"\b\d*\s*SET\s*[-–—:]"
        r"\s*[A-Z0-9]*\s*$",
        "",
        question,
        flags=re.IGNORECASE
    )

    question = re.sub(
        r"\bCODE\s*NO\s*:?\s*[A-Z0-9]+",
        "",
        question,
        flags=re.IGNORECASE
    )

    return clean_text(question)


def remove_marks(text):

    return re.sub(
        r"\[\s*\d+\s*M\s*\]",
        " ",
        text,
        flags=re.IGNORECASE
    )


def normalize_phrase(text):

    text = clean_text(text).casefold()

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

    return clean_text(text)


def compact_text(text):

    return re.sub(
        r"[^a-z0-9]",
        "",
        normalize_phrase(text)
    )


# ==================================================
# SYLLABUS CLEANING
# ==================================================

def clean_syllabus_text(text):

    text = unicodedata.normalize(
        "NFKC",
        str(text or "")
    )

    noise_patterns = [
        r"^JAWAHARLAL NEHRU TECHNOLOGICAL UNIVERSITY",
        r"^KAKINADA\s*[-–—]",
        r"^R\d{2}\s+B\.?\s*TECH.*SYLLABUS",
        r"^COURSE STRUCTURE\s*&?\s*SYLLABUS",
        r"^\d{1,3}$",
        r"^PAGE\s+\d+",
        r"^https?://",
        r"^www\.",
        r"^PO1\s+PO2",
        r"^CO\d+\s+[HML\s-]+$",
        r"^SET\s*[-–—:]?\s*\d+$"
    ]

    cleaned = []

    for line in text.splitlines():

        line = line.strip()

        if not line:
            continue

        if any(
            re.search(
                pattern,
                line,
                re.IGNORECASE
            )
            for pattern in noise_patterns
        ):

            continue

        cleaned.append(line)

    return "\n".join(cleaned)


def is_valid_topic(topic):

    if len(topic) < 3:
        return False

    if re.fullmatch(
        r"[\d\s.-]+",
        topic
    ):

        return False

    unwanted = [
        r"\btext\s*books?\b",
        r"\breference\s*books?\b",
        r"\bpublisher\b",
        r"\bisbn\b",
        r"\bpearson\b",
        r"\bcengage\b",
        r"\bcourse objectives?\b",
        r"\bcourse outcomes?\b",
        r"\btechnological university\b",
        r"\bcourse structure\b",
        r"^https?://",
        r"^www\."
    ]

    return not any(
        re.search(
            pattern,
            topic,
            re.IGNORECASE
        )
        for pattern in unwanted
    )


# ==================================================
# HIERARCHICAL TOPIC EXTRACTION
# ==================================================

def extract_topic_details(content):

    content = re.sub(
        r"\n(?=[A-Z][A-Za-z \-]{2,60}:)",
        "; ",
        content
    )

    content = clean_text(content)

    parts = re.split(
        r"[,;•▪◦]+|"
        r"(?<=[a-zA-Z])\.\s+(?=[A-Z])",
        content
    )

    topics = []

    seen = set()

    current_section = ""

    def add_topic(topic, section, is_heading=False):

        topic = clean_text(topic).strip(".")

        if not is_valid_topic(topic):
            return

        key = topic.casefold()

        if key in seen:
            return

        seen.add(key)

        topics.append({
            "topic": topic,
            "section": section,
            "is_heading": is_heading
        })

    for part in parts:

        part = clean_text(part)

        if not part:
            continue

        if ":" in part:

            section, remaining = part.split(
                ":",
                1
            )

            section = clean_text(section)

            if (
                is_valid_topic(section)
                and len(section.split()) <= 12
            ):

                current_section = section

                add_topic(
                    section,
                    "",
                    True
                )

                if remaining.strip():

                    add_topic(
                        remaining,
                        current_section
                    )

                continue

        add_topic(
            part,
            current_section
        )

    return topics


# ==================================================
# UNIT EXTRACTION
# ==================================================

def extract_units(syllabus_text):

    text = clean_syllabus_text(
        syllabus_text
    )

    headings = list(
        UNIT_PATTERN.finditer(text)
    )

    if not headings:
        return []

    text = text[headings[0].start():]

    reference = REFERENCE_PATTERN.search(
        text
    )

    if reference:

        text = text[:reference.start()]

    headings = list(
        UNIT_PATTERN.finditer(text)
    )

    units = []

    seen_units = set()

    for index, heading in enumerate(headings):

        number = roman_to_number(
            heading.group(1)
        )

        if number is None:
            continue

        if number in seen_units:

            if number == 1:
                break

            continue

        start = heading.end()

        end = (
            headings[index + 1].start()
            if index + 1 < len(headings)
            else len(text)
        )

        details = extract_topic_details(
            text[start:end]
        )

        if not details:
            continue

        topics = [
            item["topic"]
            for item in details
        ]

        sections = [
            item["topic"]
            for item in details
            if item["is_heading"]
        ]

        title = (
            " / ".join(sections)
            if sections
            else f"Unit {number}"
        )

        seen_units.add(number)

        units.append({
            "number": number,
            "name": f"Unit {number}",
            "title": title,
            "topics": topics,
            "topic_details": details,
            "questions": [],
            "question_count": 0,
            "covered_topics": [],
            "uncovered_topics": topics.copy(),
            "topic_coverage": 0.0
        })

    units.sort(
        key=lambda item: item["number"]
    )

    return units


# ==================================================
# SYLLABUS VOCABULARY
# ==================================================

def build_vocabulary(units):

    vocabulary = set()

    for unit in units:

        for topic in unit["topics"]:

            words = re.findall(
                r"[a-zA-Z]{5,}",
                topic.casefold()
            )

            vocabulary.update(words)

    return vocabulary


def repair_compound_words(text, vocabulary):

    words = text.split()

    repaired = []

    index = 0

    while index < len(words):

        if index + 1 < len(words):

            first = words[index]

            second = words[index + 1]

            if (
                first.isalpha()
                and second.isalpha()
            ):

                combined = (
                    first + second
                ).casefold()

                if (
                    combined in vocabulary
                    and len(combined) >= 7
                ):

                    repaired.append(combined)

                    index += 2

                    continue

        repaired.append(words[index])

        index += 1

    return " ".join(repaired)


# ==================================================
# TASK-FOCUSED QUESTION ANALYSIS
# ==================================================

def extract_task_segments(question):

    text = clean_text(
        remove_marks(
            clean_question(question)
        )
    )

    if not text:
        return []

    segments = []

    sentences = re.split(
        r"(?<=[.!?])\s+",
        text
    )

    for sentence in sentences:

        instructions = list(
            INSTRUCTION_PATTERN.finditer(
                sentence
            )
        )

        if not instructions:
            continue

        for index, match in enumerate(
            instructions
        ):

            start = match.start()

            end = (
                instructions[index + 1].start()
                if index + 1 < len(instructions)
                else len(sentence)
            )

            segment = sentence[start:end]

            boundary = (
                EXAMPLE_BOUNDARY_PATTERN.search(
                    segment
                )
            )

            if boundary:

                shortened = segment[
                    :boundary.start()
                ]

                if len(
                    shortened.split()
                ) >= 3:

                    segment = shortened

            segment = clean_text(
                segment
            )

            segment = " ".join(
                segment.split()[:30]
            )

            if len(segment.split()) >= 3:

                segments.append(segment)

    if not segments:

        segments.append(
            " ".join(
                text.split()[:45]
            )
        )

    return list(
        dict.fromkeys(segments)
    )


def extract_question_intent(question):

    segments = extract_task_segments(
        question
    )

    if not segments:

        return clean_question(
            question
        )

    if len(segments) <= 3:

        return ". ".join(segments)

    selected = [
        segments[0],
        segments[1],
        segments[-1]
    ]

    return ". ".join(
        dict.fromkeys(selected)
    )


# ==================================================
# TOPIC CONTEXT AND TOKEN WEIGHTING
# ==================================================

def prepare_topics(units):

    records = []

    for unit in units:

        details = unit["topic_details"]

        for item in details:

            topic = item["topic"]

            section = item["section"]

            if item["is_heading"]:

                related = [
                    other["topic"]
                    for other in details
                    if other["section"] == topic
                ][:6]

            else:

                related = [
                    other["topic"]
                    for other in details
                    if section
                    and other["section"] == section
                    and other["topic"] != topic
                ][:4]

            hierarchy = topic

            if section:

                hierarchy += (
                    ". Section: "
                    + section
                )

            context = hierarchy

            if related:

                context += (
                    ". Related topics: "
                    + ", ".join(related)
                )

            records.append({
                "unit": unit,

                "unit_number": unit["number"],

                "topic": topic,

                "section": section,

                "hierarchy": hierarchy,

                "context": context,

                "tokens": set(
                    tokenize(topic)
                ),

                "is_heading": item[
                    "is_heading"
                ]
            })

    return records


def build_token_weights(records):

    frequencies = Counter()

    for record in records:

        frequencies.update(
            record["tokens"]
        )

    total = len(records)

    return {
        token: (
            math.log(
                (total + 1)
                / (frequency + 1)
            ) + 1.0
        )

        for token, frequency
        in frequencies.items()
    }


def weighted_keyword_coverage(
    question_tokens,
    topic_tokens,
    token_weights
):

    if not topic_tokens:
        return 0.0

    total_weight = sum(
        token_weights.get(
            token,
            1.0
        )

        for token in topic_tokens
    )

    matched_weight = sum(
        token_weights.get(
            token,
            1.0
        )

        for token in (
            question_tokens
            & topic_tokens
        )
    )

    if total_weight == 0:
        return 0.0

    return matched_weight / total_weight


# ==================================================
# PHRASE AND PARTIAL CONCEPT MATCHING
# ==================================================

def phrase_match_score(question, topic):

    question = normalize_phrase(
        question
    )

    topic = normalize_phrase(
        topic
    )

    if not question or not topic:

        return 0.0

    if re.search(
        r"(?<!\w)"
        + re.escape(topic)
        + r"(?!\w)",
        question
    ):

        return 1.0

    q_compact = compact_text(
        question
    )

    t_compact = compact_text(
        topic
    )

    if (
        len(t_compact) >= 8
        and t_compact in q_compact
    ):

        return 0.85

    q_tokens = set(
        tokenize(question)
    )

    t_tokens = set(
        tokenize(topic)
    )

    if (
        len(t_tokens) >= 2
        and t_tokens.issubset(q_tokens)
    ):

        return 0.75

    return 0.0


def partial_phrase_score(question, topic):

    question = normalize_phrase(
        question
    )

    words = normalize_phrase(
        topic
    ).split()

    if len(words) < 2:

        return 0.0

    for size in range(
        len(words),
        1,
        -1
    ):

        for start in range(
            len(words) - size + 1
        ):

            fragment = " ".join(
                words[start:start + size]
            )

            if len(fragment) < 8:

                continue

            meaningful = set(
                tokenize(fragment)
            )

            if len(meaningful) < 2:

                continue

            if re.search(
                r"(?<!\w)"
                + re.escape(fragment)
                + r"(?!\w)",
                question
            ):

                return size / len(words)

    return 0.0


# ==================================================
# EMBEDDING OPTIMIZATION
# ==================================================

def generate_similarity_matrices(
    questions,
    intents,
    segments,
    records
):

    topics = [
        record["topic"]
        for record in records
    ]

    hierarchies = [
        record["hierarchy"]
        for record in records
    ]

    contexts = [
        record["context"]
        for record in records
    ]

    flat_segments = [
        segment
        for group in segments
        for segment in group
    ]

    all_texts = (
        questions
        + intents
        + flat_segments
        + topics
        + hierarchies
        + contexts
    )

    unique_texts = list(
        dict.fromkeys(all_texts)
    )

    embeddings = encode_batch(
        unique_texts
    )

    embedding_map = dict(
        zip(
            unique_texts,
            embeddings
        )
    )

    def get_embeddings(texts):

        vectors = np.asarray([
            embedding_map[text]
            for text in texts
        ], dtype=np.float32)

        norms = np.linalg.norm(
            vectors,
            axis=1,
            keepdims=True
        )

        return vectors / np.maximum(
            norms,
            1e-9
        )

    q_embeddings = get_embeddings(
        questions
    )

    i_embeddings = get_embeddings(
        intents
    )

    t_embeddings = get_embeddings(
        topics
    )

    h_embeddings = get_embeddings(
        hierarchies
    )

    c_embeddings = get_embeddings(
        contexts
    )

    full = np.clip(
        q_embeddings @ t_embeddings.T,
        0,
        1
    )

    intent = np.clip(
        i_embeddings @ t_embeddings.T,
        0,
        1
    )

    hierarchy = np.clip(
        i_embeddings @ h_embeddings.T,
        0,
        1
    )

    context = np.clip(
        i_embeddings @ c_embeddings.T,
        0,
        1
    )

    segment_scores = []

    for group in segments:

        if not group:

            segment_scores.append(
                np.zeros(
                    len(records),
                    dtype=np.float32
                )
            )

            continue

        vectors = get_embeddings(
            group
        )

        scores = np.clip(
            vectors @ t_embeddings.T,
            0,
            1
        )

        segment_scores.append(
            np.max(
                scores,
                axis=0
            )
        )

    return {
        "full": full,

        "intent": intent,

        "hierarchy": hierarchy,

        "context": context,

        "segments": np.asarray(
            segment_scores
        )
    }


# ==================================================
# ADVANCED HYBRID SCORING
# ==================================================

def calculate_match_score(
    question,
    intent,
    question_tokens,
    intent_tokens,
    record,
    matrices,
    qi,
    ti,
    token_weights
):

    topic = record["topic"]

    full_semantic = float(
        matrices["full"][qi, ti]
    )

    intent_semantic = float(
        matrices["intent"][qi, ti]
    )

    segment_semantic = float(
        matrices["segments"][qi, ti]
    )

    hierarchy_semantic = float(
        matrices["hierarchy"][qi, ti]
    )

    context_semantic = float(
        matrices["context"][qi, ti]
    )

    semantic_score = (
        0.20 * full_semantic
        + 0.30 * intent_semantic
        + 0.25 * segment_semantic
        + 0.15 * hierarchy_semantic
        + 0.10 * context_semantic
    )

    keyword_score = max(

        weighted_keyword_coverage(
            question_tokens,
            record["tokens"],
            token_weights
        ),

        weighted_keyword_coverage(
            intent_tokens,
            record["tokens"],
            token_weights
        )
    )

    phrase_score = max(

        phrase_match_score(
            question,
            topic
        ),

        phrase_match_score(
            intent,
            topic
        )
    )

    partial_score = max(

        partial_phrase_score(
            question,
            topic
        ),

        partial_phrase_score(
            intent,
            topic
        )
    )

    score = (
        0.72 * semantic_score
        + 0.28 * keyword_score
        + 0.12 * phrase_score
        + 0.06 * partial_score
    )

    # Support explicit technical term matches,
    # including repaired compound words.

    if (
        phrase_score >= 0.85
        and record["tokens"]
        and len(
            compact_text(topic)
        ) >= 7
        and semantic_score >= 0.25
    ):

        score = max(
            score,
            0.70 + 0.12 * semantic_score
        )

    return {
        "score": min(
            score,
            1.0
        ),

        "semantic_score": semantic_score,

        "keyword_score": keyword_score,

        "phrase_score": phrase_score,

        "partial_phrase_score": partial_score
    }


# ==================================================
# SELECTIVE RERANKING
# ==================================================

def should_rerank(candidates):

    if len(candidates) < 2:

        return False

    best = candidates[0]

    best_score = best["score"]

    if best_score < 0.20:

        return False

    competitors = [
        item["score"]
        for item in candidates[1:]
        if item["record"]["unit_number"]
        != best["record"]["unit_number"]
    ]

    margin = best_score - max(
        competitors,
        default=0.0
    )

    if (
        best_score >= 0.80
        and best["phrase_score"] >= 0.85
        and margin >= 0.12
    ):

        return False

    return True


# ==================================================
# CONFIDENCE VALIDATION
# ==================================================

def get_match_confidence(
    best,
    candidates
):

    score = float(
        best.get(
            "final_score",
            best["score"]
        )
    )

    record = best["record"]

    competitor_scores = [

        float(
            item.get(
                "final_score",
                item["score"]
            )
        )

        for item in candidates[1:]

        if item["record"]["unit_number"]
        != record["unit_number"]
    ]

    margin = score - max(
        competitor_scores,
        default=0.0
    )

    semantic_score = best[
        "semantic_score"
    ]

    phrase_score = best[
        "phrase_score"
    ]

    if score < MIN_MATCH_SCORE:

        return "Unmapped", margin

    if (
        semantic_score < MIN_SEMANTIC_SCORE
        and phrase_score < 0.75
        and best.get(
            "cross_encoder_score",
            0.0
        ) < 0.85
    ):

        return "Needs Review", margin

    if margin < AMBIGUITY_MARGIN:

        return "Needs Review", margin

    if (
        score >= HIGH_CONFIDENCE_SCORE
        and margin >= 0.08
        and (
            phrase_score >= 0.75
            or semantic_score >= 0.65
        )
    ):

        return "High", margin

    return "Medium", margin


# ==================================================
# EMPTY ANALYTICS
# ==================================================

def empty_result(questions, units):

    total_topics = sum(
        len(unit["topics"])
        for unit in units
    )

    unmapped = [
        clean_question(question)
        for question in questions
    ]

    return {
        "units": units,

        "total_questions": len(questions),

        "mapped_questions": 0,

        "unmapped_count": len(questions),

        "unmapped_questions": unmapped,

        "strictly_unmapped_count": len(questions),

        "strictly_unmapped_questions": unmapped,

        "coverage_percentage": 0.0,

        "question_mapping_coverage": 0.0,

        "syllabus_topic_coverage": 0.0,

        "total_topics": total_topics,

        "covered_topics_count": 0,

        "uncovered_topics_count": total_topics,

        "high_confidence_matches": 0,

        "medium_confidence_matches": 0,

        "review_count": 0,

        "review_questions": [],

        "reranked_questions": 0,

        "changed_rankings": 0,

        "processing_time": 0.0
    }


# ==================================================
# MAIN AI MAPPING ENGINE
# ==================================================



# ==================================================
# ADAPTIVE UNIT VERIFICATION V2
# ==================================================

def canonical_unit(value):

    if value is None:
        return None

    value = str(value).strip().upper()

    value = re.sub(r"^UNIT\s*[-:]?\s*", "", value)

    roman = {
        "I": 1, "II": 2, "III": 3,
        "IV": 4, "V": 5, "VI": 6,
        "VII": 7, "VIII": 8, "IX": 9,
        "X": 10
    }

    if value in roman:
        return roman[value]

    try:
        return int(value)
    except (ValueError, TypeError):
        return None


def candidate_unit(candidate):

    return canonical_unit(
        candidate["record"]["unit_number"]
    )


def candidate_score(candidate):

    return float(
        candidate.get(
            "final_score",
            candidate["score"]
        )
    )


def calibrate_unit_evidence(
    questions,
    processed_questions,
    all_candidates,
    reranking_results
):

    from collections import defaultdict

    evidence = defaultdict(
        lambda: {"total": 0, "agreed": 0}
    )

    seen = set()

    for qi, question in enumerate(questions):

        paper_unit = canonical_unit(
            get_paper_unit(question)
        )

        if paper_unit is None:
            continue

        candidates = all_candidates[qi]

        reranked = reranking_results.get(qi, [])

        if any(
            item.get("reranked", False)
            for item in reranked
        ):
            candidates = reranked

        if not candidates:
            continue

        best = candidates[0]

        confidence, margin = get_match_confidence(
            best,
            candidates
        )

        # Use high-confidence mappings as anchors.

        if confidence != "High":
            continue

        if max(
            best.get("phrase_score", 0),
            best.get("keyword_score", 0)
        ) < 0.55:
            continue

        key = (
            paper_unit,
            processed_questions[qi].casefold()
        )

        if key in seen:
            continue

        seen.add(key)

        evidence[paper_unit]["total"] += 1

        if candidate_unit(best) == paper_unit:

            evidence[paper_unit]["agreed"] += 1

    total = sum(
        item["total"]
        for item in evidence.values()
    )

    agreed = sum(
        item["agreed"]
        for item in evidence.values()
    )

    agreement = agreed / total if total else 0

    trusted = set()

    # Never trust paper numbering without
    # sufficient independent semantic evidence.

    if (
        total >= 8
        and len(evidence) >= 3
        and agreement >= 0.80
    ):

        for number, item in evidence.items():

            if (
                item["total"] >= 2
                and item["agreed"] / item["total"] >= 0.75
            ):

                trusted.add(number)

    print(
        "[ExamScope Verification] Independent anchors:",
        total
    )

    print(
        "[ExamScope Verification] Unit agreement:",
        round(agreement * 100, 2),
        "%"
    )

    print(
        "[ExamScope Verification] Trusted paper units:",
        sorted(trusted)
    )

    return trusted


def verify_candidate_unit(
    question,
    candidates,
    trusted_units
):

    paper_unit = canonical_unit(
        get_paper_unit(question)
    )

    if (
        paper_unit is None
        or paper_unit not in trusted_units
        or not candidates
    ):

        return candidates, None, "Semantic evidence only"

    best = candidates[0]

    confidence, margin = get_match_confidence(
        best,
        candidates
    )

    local = [
        item
        for item in candidates
        if candidate_unit(item) == paper_unit
    ]

    if not local:

        return candidates, None, "No matching syllabus unit"

    local.sort(
        key=candidate_score,
        reverse=True
    )

    local_best = local[0]

    local_confidence = "Needs Review"

    if len(local) >= 2:

        local_confidence, _ = get_match_confidence(
            local_best,
            local
        )

    phrase = float(
        local_best.get("phrase_score", 0)
    )

    keyword = float(
        local_best.get("keyword_score", 0)
    )

    semantic = float(
        local_best.get("semantic_score", 0)
    )

    # The suggested topic must have its own evidence.
    # Unit numbering alone is insufficient.

    independently_supported = (

        local_confidence in ("High", "Medium")

        and candidate_score(local_best) >= 0.43

        and semantic >= 0.35

        and (
            phrase >= 0.55
            or keyword >= 0.45
            or semantic >= 0.65
        )

    )

    # Agreement between both evidence sources.

    if candidate_unit(best) == paper_unit:

        if (
            confidence == "Needs Review"
            and independently_supported
            and phrase >= 0.65
            and keyword >= 0.45
        ):

            return (
                candidates,
                "Medium",
                "Agreement after unit verification"
            )

        return candidates, None, "Unit evidence agrees"

    # Preserve strong explicit topic evidence even
    # when paper numbering points to another unit.

    if (
        confidence == "High"
        and best.get("phrase_score", 0) >= 0.85
        and best.get("keyword_score", 0) >= 0.65
    ):

        return (
            candidates,
            None,
            "Strong independent topic evidence"
        )

    difference = (
        candidate_score(best)
        - candidate_score(local_best)
    )

    # Correct a conflicting mapping only when
    # the alternative has competitive evidence.

    if (

        confidence != "Unmapped"

        and independently_supported

        and difference <= 0.10

    ):

        corrected = [local_best] + [

            item
            for item in candidates
            if item is not local_best

        ]

        print(
            "[ExamScope Verification] Unit correction:",
            candidate_unit(best),
            "->",
            paper_unit
        )

        return (
            corrected,
            "Medium",
            "Corrected using corroborated unit evidence"
        )

    # Do not force a questionable assignment.

    if confidence in ("High", "Medium"):

        return (
            candidates,
            "Needs Review",
            "Conflict between topic and verified paper unit"
        )

    return (
        candidates,
        None,
        "Insufficient evidence for correction"
    )





# ==================================================
# TASK FOCUSED VERIFICATION V3
# ==================================================

_previous_verify_candidate_unit = verify_candidate_unit


TASK_CONTEXT_PATTERN = re.compile(

    r"\b(?:for|on|from|using|with|in|based\s+on)"
    r"\s+(?:the\s+)?"
    r"(?:following|given|above|below|provided|supplied)\b",

    re.IGNORECASE

)


def build_task_evidence(question):

    question = remove_paper_marker(question)

    intent = extract_question_intent(question)

    segments = extract_task_segments(question)

    task_parts = []

    context_detected = bool(
        TASK_CONTEXT_PATTERN.search(question)
    )

    for segment in segments or [intent]:

        match = TASK_CONTEXT_PATTERN.search(segment)

        if match:

            context_detected = True

            segment = segment[:match.start()]

        segment = segment.strip(" .,:;")

        if segment:

            task_parts.append(segment)

    task = " ".join(task_parts) or intent

    return {

        "task": task,

        "tokens": set(tokenize(task)),

        "has_context": context_detected

    }


def get_task_topic_evidence(candidate, task_tokens):

    topic = candidate["record"]["topic"]

    topic_tokens = set(tokenize(topic))

    common = topic_tokens & task_tokens

    coverage = (

        len(common) / len(topic_tokens)

        if topic_tokens else 0.0

    )

    return {

        "coverage": coverage,

        "topic_tokens": topic_tokens,

        "matched_tokens": common,

        "token_count": len(topic_tokens),

        "score": candidate_score(candidate),

        "cross_score": float(

            candidate.get("cross_encoder_score") or 0

        )

    }


def verify_candidate_unit(
    question,
    candidates,
    trusted_units
):

    candidates, decision, note = (
        _previous_verify_candidate_unit(
            question,
            candidates,
            trusted_units
        )
    )

    if not candidates:

        return candidates, decision, note

    best = candidates[0]

    confidence, margin = get_match_confidence(
        best,
        candidates
    )

    effective_confidence = decision or confidence

    # Do not force unmapped questions into a topic.

    if effective_confidence == "Unmapped":

        return candidates, decision, note

    task = build_task_evidence(question)

    task_tokens = task["tokens"]

    if not task_tokens:

        return candidates, decision, note

    best_evidence = get_task_topic_evidence(
        best,
        task_tokens
    )

    # ----------------------------------------------
    # STAGE 1: DIRECT TASK EVIDENCE
    # ----------------------------------------------

    if (

        task["has_context"]

        and effective_confidence in ("High", "Medium")

        and best_evidence["coverage"] < 0.80

        and best_evidence["cross_score"] < 0.65

    ):

        alternatives = []

        for candidate in candidates[1:]:

            evidence = get_task_topic_evidence(
                candidate,
                task_tokens
            )

            if (

                evidence["token_count"] >= 2

                and evidence["coverage"] == 1.0

                and evidence["score"] >= 0.55

                and best_evidence["score"]
                    - evidence["score"] <= 0.12

                and candidate.get(
                    "semantic_score", 0
                ) >= 0.35

            ):

                alternatives.append(
                    (candidate, evidence)
                )

        alternatives.sort(

            key=lambda item: (

                item[1]["score"],

                item[1]["token_count"]

            ),

            reverse=True

        )

        if alternatives:

            selected, evidence = alternatives[0]

            conflicting = any(

                candidate_unit(other)
                    != candidate_unit(selected)

                and evidence["score"]
                    - other_evidence["score"] < 0.04

                for other, other_evidence
                in alternatives[1:]

            )

            if not conflicting:

                corrected = [selected] + [

                    candidate

                    for candidate in candidates

                    if candidate is not selected

                ]

                print(

                    "[Task Verification] Corrected:",

                    best["record"]["topic"],

                    "->",

                    selected["record"]["topic"]

                )

                return (

                    corrected,

                    "Medium",

                    "Direct question-task evidence"

                )


    # ----------------------------------------------
    # STAGE 2: WEAK MATCH PROTECTION
    # ----------------------------------------------

    if effective_confidence in ("High", "Medium"):

        weak_match = (

            best_evidence["score"] < 0.55

            and best.get("phrase_score", 0) < 0.55

            and best_evidence["cross_score"] < 0.65

            and (

                best_evidence["coverage"] < 1.0

                or best_evidence["token_count"] < 2

            )

        )

        context_contamination = (

            task["has_context"]

            and best_evidence["coverage"] < 0.50

            and best_evidence["cross_score"] < 0.65

        )

        if weak_match or context_contamination:

            print(

                "[Task Verification] Review:",

                best["record"]["topic"]

            )

            return (

                candidates,

                "Needs Review",

                "Insufficient direct task-topic evidence"

            )


    # ----------------------------------------------
    # STAGE 3: CONFLICTING TECHNICAL TOPICS
    # ----------------------------------------------

    if (

        effective_confidence in ("High", "Medium")

        and best_evidence["token_count"] >= 2

        and best_evidence["coverage"] == 1.0

        and best_evidence["cross_score"] < 0.40

    ):

        for candidate in candidates[1:5]:

            if candidate_unit(candidate) == candidate_unit(best):

                continue

            evidence = get_task_topic_evidence(
                candidate,
                task_tokens
            )

            shared_terms = (

                best_evidence["topic_tokens"]

                & evidence["topic_tokens"]

            )

            if (

                evidence["coverage"] == 1.0

                and evidence["token_count"] >= 2

                and evidence["score"] >= 0.70

                and best_evidence["score"]
                    - evidence["score"] <= 0.10

                and evidence["cross_score"] < 0.40

                and shared_terms

            ):

                return (

                    candidates,

                    "Needs Review",

                    "Competing technical topics across units"

                )

    return candidates, decision, note



def map_questions_to_units(
    questions,
    syllabus_text
):

    start_time = time.perf_counter()

    units = extract_units(
        syllabus_text
    )

    if not units or not questions:

        return empty_result(
            questions,
            units
        )

    records = prepare_topics(
        units
    )

    if not records:

        return empty_result(
            questions,
            units
        )

    vocabulary = build_vocabulary(
        units
    )

    token_weights = build_token_weights(
        records
    )

    original_questions = [
        clean_question(question)
        for question in questions
    ]

    processed_questions = [
        repair_compound_words(
            remove_marks(question),
            vocabulary
        )
        for question in original_questions
    ]

    intents = [
        extract_question_intent(question)
        for question in processed_questions
    ]

    segments = [
        extract_task_segments(question)
        for question in processed_questions
    ]

    question_tokens = [
        set(tokenize(question))
        for question in processed_questions
    ]

    intent_tokens = [
        set(tokenize(intent))
        for intent in intents
    ]

    print(
        "[ExamScope AI] Advanced mapping:",
        len(questions),
        "questions against",
        len(records),
        "topics"
    )

    # ----------------------------------------------
    # STAGE 1: SEMANTIC PROCESSING
    # ----------------------------------------------

    matrices = generate_similarity_matrices(
        processed_questions,
        intents,
        segments,
        records
    )

    all_candidates = []

    for qi, question in enumerate(
        processed_questions
    ):

        candidates = []

        for ti, record in enumerate(records):

            scores = calculate_match_score(
                question,
                intents[qi],
                question_tokens[qi],
                intent_tokens[qi],
                record,
                matrices,
                qi,
                ti,
                token_weights
            )

            candidates.append({
                "record": record,
                **scores
            })

        candidates.sort(
            key=lambda item: item["score"],
            reverse=True
        )

        all_candidates.append(
            candidates
        )

    # ----------------------------------------------
    # STAGE 2: ADAPTIVE RERANKING
    # ----------------------------------------------

    reranking_inputs = []

    reranking_indexes = []

    if ENABLE_RERANKING:

        for qi, candidates in enumerate(
            all_candidates
        ):

            if should_rerank(candidates):

                reranking_inputs.append({

                    "question": intents[qi],

                    # Pass all available candidates.
                    # Reranking engine selects 5-15.

                    "candidates": candidates
                })

                reranking_indexes.append(qi)

    reranking_results = {}

    if reranking_inputs:

        print(
            "[ExamScope AI] Evaluating",
            len(reranking_inputs),
            "questions for adaptive reranking..."
        )

        try:

            batch_results = rerank_batch(
                reranking_inputs
            )

            reranking_results = dict(
                zip(
                    reranking_indexes,
                    batch_results
                )
            )

        except Exception as error:

            print(
                "[ExamScope AI] Reranking fallback:",
                error
            )

    # ----------------------------------------------
    # STAGE 3: EVIDENCE VALIDATION
    # ----------------------------------------------


    trusted_paper_units = calibrate_unit_evidence(
        questions,
        processed_questions,
        all_candidates,
        reranking_results
    )

    mapped_count = 0

    high_confidence = 0

    medium_confidence = 0

    reranked_count = 0

    changed_rankings = 0

    unmapped = []

    review_questions = []

    covered_keys = set()

    for qi, question in enumerate(
        original_questions
    ):

        primary_candidates = (
            all_candidates[qi]
        )

        reranked = reranking_results.get(
            qi,
            []
        )

        actual_reranking = any(
            item.get(
                "reranked",
                False
            )

            for item in reranked
        )

        if actual_reranking:

            reranked_count += 1

            candidates = reranked

        else:

            candidates = primary_candidates


        candidates, verified_confidence, verification_note = (
            verify_candidate_unit(
                questions[qi],
                candidates,
                trusted_paper_units
            )
        )

        best = candidates[0]

        record = best["record"]

        unit = record["unit"]

        topic = record["topic"]

        primary_best = primary_candidates[0]

        changed_unit = (
            primary_best["record"]["unit_number"]
            != unit["number"]
        )

        changed_topic = (
            primary_best["record"]["topic"]
            != topic
        )

        if changed_unit or changed_topic:

            changed_rankings += 1

        confidence, margin = (
            get_match_confidence(
                best,
                candidates
            )
        )

        if (
            actual_reranking
            and changed_unit
            and confidence != "Unmapped"
            and margin < 0.08
        ):

            confidence = "Needs Review"


        if verified_confidence is not None:
            confidence = verified_confidence

        score = float(
            best.get(
                "final_score",
                best["score"]
            )
        )

        if confidence == "Unmapped":

            unmapped.append(question)

            continue

        alternatives = []

        for item in candidates[1:4]:

            alternatives.append({
                "topic": item["record"]["topic"],

                "unit": item["record"]["unit_number"],

                "score": round(
                    float(
                        item.get(
                            "final_score",
                            item["score"]
                        )
                    ) * 100,
                    2
                )
            })

        result_item = {
            "question": question,

            "question_intent": intents[qi],

            "matched_topic": topic,

            "matched_section": record[
                "section"
            ],

            "score": round(score, 4),

            "similarity": round(
                score * 100,
                2
            ),

            "primary_score": round(
                best["score"] * 100,
                2
            ),

            "semantic_score": round(
                best["semantic_score"] * 100,
                2
            ),

            "keyword_score": round(
                best["keyword_score"] * 100,
                2
            ),

            "phrase_score": round(
                best["phrase_score"] * 100,
                2
            ),

            "confidence_margin": round(
                margin * 100,
                2
            ),

            "confidence": confidence,
            "verification_note": verification_note,


            "reranked": actual_reranking,

            "changed_unit": changed_unit,

            "original_paper_unit": get_paper_unit(
                questions[qi]
            ),

            "mapped_syllabus_unit": unit[
                "number"
            ],

            "alternative_matches": alternatives
        }

        if "cross_encoder_score" in best:

            result_item[
                "cross_encoder_score"
            ] = round(
                best["cross_encoder_score"] * 100,
                2
            )

        if confidence == "Needs Review":

            review_questions.append(
                result_item
            )

            continue

        if confidence == "High":

            high_confidence += 1

        else:

            medium_confidence += 1

        unit["questions"].append(
            result_item
        )

        unit["question_count"] += 1

        mapped_count += 1

        covered_keys.add((
            unit["number"],
            topic.casefold()
        ))

    # ----------------------------------------------
    # STAGE 4: SYLLABUS TOPIC COVERAGE
    # ----------------------------------------------

    for unit in units:

        covered = []

        uncovered = []

        for topic in unit["topics"]:

            key = (
                unit["number"],
                topic.casefold()
            )

            if key in covered_keys:

                covered.append(topic)

            else:

                uncovered.append(topic)

        unit["covered_topics"] = covered

        unit["uncovered_topics"] = uncovered

        total = len(unit["topics"])

        unit["topic_coverage"] = (
            round(
                len(covered) / total * 100,
                2
            )
            if total else 0.0
        )

    # ----------------------------------------------
    # STAGE 5: FINAL ANALYTICS
    # ----------------------------------------------

    total_questions = len(questions)

    total_topics = len(records)

    covered_count = len(covered_keys)

    question_coverage = (
        round(
            mapped_count / total_questions * 100,
            2
        )
        if total_questions else 0.0
    )

    topic_coverage = (
        round(
            covered_count / total_topics * 100,
            2
        )
        if total_topics else 0.0
    )

    pending_questions = (
        unmapped
        + [
            item["question"]
            for item in review_questions
        ]
    )

    elapsed = round(
        time.perf_counter() - start_time,
        2
    )

    print(
        "\n[ExamScope AI] Advanced Analysis Complete"
    )

    print("Detected Units:", len(units))

    print("Total Topics:", total_topics)

    print("Total Questions:", total_questions)

    print("Mapped Questions:", mapped_count)

    print("Unmapped Questions:", len(unmapped))

    print("Needs Review:", len(review_questions))

    print("High Confidence:", high_confidence)

    print("Medium Confidence:", medium_confidence)

    print("Reranked Questions:", reranked_count)

    print("Changed Rankings:", changed_rankings)

    print("Covered Topics:", covered_count)

    print(
        "Question Mapping Coverage:",
        question_coverage
    )

    print(
        "Syllabus Topic Coverage:",
        topic_coverage
    )

    print(
        "Mapping Time:",
        elapsed,
        "seconds"
    )

    return {
        "units": units,

        "total_questions": total_questions,

        "mapped_questions": mapped_count,

        "unmapped_count": len(
            pending_questions
        ),

        "unmapped_questions": pending_questions,

        "strictly_unmapped_count": len(unmapped),

        "strictly_unmapped_questions": unmapped,

        "coverage_percentage": question_coverage,

        "question_mapping_coverage": question_coverage,

        "syllabus_topic_coverage": topic_coverage,

        "total_topics": total_topics,

        "covered_topics_count": covered_count,

        "uncovered_topics_count": (
            total_topics - covered_count
        ),

        "high_confidence_matches": high_confidence,

        "medium_confidence_matches": medium_confidence,

        "review_count": len(review_questions),

        "review_questions": review_questions,

        "reranked_questions": reranked_count,

        "changed_rankings": changed_rankings,

        "processing_time": elapsed
    }
