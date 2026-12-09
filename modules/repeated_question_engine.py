
import re
import time
import unicodedata

from collections import Counter
from difflib import SequenceMatcher

from modules.question_analyzer import (
    extract_questions,
    extract_subquestions,
    remove_unit_marker,
    get_paper_label
)

from modules.semantic_engine import (
    similarity_matrix
)


SEMANTIC_THRESHOLD = 0.86

LEXICAL_THRESHOLD = 0.55

PATTERN_THRESHOLD = 0.78


STOP_WORDS = {
    "a", "an", "the", "of", "in", "on",
    "for", "to", "with", "by", "from",
    "is", "are", "was", "were", "and",
    "or", "as", "at", "be", "it", "its",
    "this", "that", "these", "those",
    "which", "what", "how", "following",
    "given", "using", "used", "explain",
    "describe", "discuss", "define",
    "write", "show", "give", "example",
    "examples", "suitable", "briefly"
}


ACTION_GROUPS = {
    "explanation": {
        "explain", "describe", "discuss",
        "illustrate", "elaborate"
    },
    "definition": {
        "define", "definition"
    },
    "comparison": {
        "compare", "differentiate",
        "distinguish", "contrast"
    },
    "construction": {
        "construct", "design", "draw",
        "develop", "generate", "implement"
    },
    "calculation": {
        "calculate", "compute", "solve",
        "evaluate", "determine", "find"
    },
    "proof": {
        "prove", "derive", "demonstrate"
    },
    "listing": {
        "list", "enumerate", "mention"
    }
}


EXERCISE_PATTERN = re.compile(
    r"\b(?:"
    r"construct|calculate|compute|solve|"
    r"generate|evaluate|determine|"
    r"following grammar|following input|"
    r"following expression|following code|"
    r"following data|following statements|"
    r"following program|following graph|"
    r"following specification|"
    r"on input|for the given"
    r")\b",
    re.IGNORECASE
)


def clean_question(question):

    text = remove_unit_marker(
        str(question or "")
    )

    text = unicodedata.normalize(
        "NFKC",
        text
    )

    text = re.sub(
        r"\[\s*\d+\s*M\s*\]",
        "",
        text,
        flags=re.IGNORECASE
    )

    text = re.sub(
        r"\(\s*\d+\s*marks?\s*\)",
        "",
        text,
        flags=re.IGNORECASE
    )

    text = re.sub(
        r"^\s*\d+[.)]\s*",
        "",
        text
    )

    text = re.sub(
        r"^\s*[a-z][.)]\s*",
        "",
        text,
        flags=re.IGNORECASE
    )

    text = re.sub(
        r"\s+",
        " ",
        text
    )

    return text.strip()


def normalize_question(question):

    text = clean_question(question)

    text = (
        text.replace("–", "-")
        .replace("—", "-")
        .replace("→", "->")
        .replace("“", '"')
        .replace("”", '"')
        .replace("‘", "'")
        .replace("’", "'")
    )

    # Preserve meaningful technical symbols.

    text = re.sub(
        r"\s*([=+*/<>|])\s*",
        r"\1",
        text
    )

    text = re.sub(
        r"\s+",
        " ",
        text
    )

    if is_exercise(text):

        # Preserve case in technical exercises.

        return text.strip().rstrip(".?")

    return text.casefold().strip().rstrip(".?")


def content_words(question):

    words = re.findall(
        r"[a-z][a-z0-9]*",
        question.casefold()
    )

    return {
        word
        for word in words
        if word not in STOP_WORDS
        and len(word) >= 2
    }


def keyword_similarity(first, second):

    a = content_words(first)
    b = content_words(second)

    if not a or not b:
        return 0.0

    return (
        len(a & b)
        / len(a | b)
    )


def lexical_similarity(first, second):

    return SequenceMatcher(
        None,
        first,
        second,
        autojunk=False
    ).ratio()


def get_question_actions(question):

    words = set(
        re.findall(
            r"[a-z]+",
            question.casefold()
        )
    )

    return {
        group
        for group, actions in ACTION_GROUPS.items()
        if words & actions
    }


def conflicting_actions(first, second):

    actions1 = get_question_actions(first)
    actions2 = get_question_actions(second)

    if not actions1 or not actions2:
        return False

    if actions1 & actions2:
        return False

    compatible = {
        "explanation",
        "definition"
    }

    if (
        actions1 <= compatible
        and actions2 <= compatible
    ):

        return False

    return True


def is_exercise(question):

    return bool(
        EXERCISE_PATTERN.search(question)
    )


def extract_technical_identifiers(question):
    """
    Detect parameterized technical identifiers
    without removing their meaningful values.

    Examples: LL(1), SLR(1), IPv4, SHA-256.
    """

    patterns = [
        r"\b[A-Za-z]{1,12}\s*\(\s*\d+\s*\)",
        r"\b[A-Za-z]{2,12}-\d+\b",
        r"\b[A-Za-z]{2,12}\d+\b"
    ]

    identifiers = set()

    for pattern in patterns:

        matches = re.findall(
            pattern,
            question
        )

        for match in matches:

            normalized = re.sub(
                r"\s+",
                "",
                match
            ).casefold()

            identifiers.add(normalized)

    return identifiers


def extract_numbers(question):

    return Counter(
        re.findall(
            r"(?<![A-Za-z])\d+(?:\.\d+)?",
            question
        )
    )


def technical_conflict(first, second):

    identifiers1 = (
        extract_technical_identifiers(first)
    )

    identifiers2 = (
        extract_technical_identifiers(second)
    )

    if identifiers1 and identifiers2:

        if identifiers1.isdisjoint(
            identifiers2
        ):

            return True

    return False


def get_exercise_stem(question):
    """
    Separate the instruction from supplied
    exercise inputs where possible.
    """

    text = question.casefold()

    parts = re.split(
        r"\b(?:"
        r"on input|"
        r"following grammar|"
        r"following expression|"
        r"following statements|"
        r"following data|"
        r"following code|"
        r"following program|"
        r"following specification|"
        r"for the given"
        r")\b",
        text,
        maxsplit=1
    )

    stem = parts[0].strip()

    return stem if len(stem) >= 15 else text


def classify_pair(
    first,
    second,
    semantic_score
):

    normal1 = first["normalized"]
    normal2 = second["normalized"]

    lexical = lexical_similarity(
        normal1,
        normal2
    )

    keyword = keyword_similarity(
        normal1,
        normal2
    )

    evidence = {
        "semantic_score": round(
            semantic_score, 4
        ),
        "lexical_score": round(
            lexical, 4
        ),
        "keyword_score": round(
            keyword, 4
        )
    }

    if normal1 == normal2:

        return {
            "category": "exact",
            "similarity": 100.0,
            "reason": "Same normalized question",
            **evidence
        }

    if conflicting_actions(
        normal1,
        normal2
    ):

        return None

    if technical_conflict(
        normal1,
        normal2
    ):

        return None

    exercise1 = is_exercise(normal1)
    exercise2 = is_exercise(normal2)

    numbers_differ = (
        extract_numbers(normal1)
        != extract_numbers(normal2)
    )

    if exercise1 and exercise2:

        stem1 = get_exercise_stem(normal1)
        stem2 = get_exercise_stem(normal2)

        stem_score = lexical_similarity(
            stem1,
            stem2
        )

        if (
            stem_score >= PATTERN_THRESHOLD
            and (
                semantic_score >= 0.75
                or lexical >= 0.80
            )
        ):

            return {
                "category": "practice_variation",
                "similarity": round(
                    max(
                        lexical,
                        semantic_score
                    ) * 100,
                    2
                ),
                "reason": (
                    "Similar exercise pattern; "
                    "question inputs may differ"
                ),
                **evidence
            }

        # Do not automatically classify
        # non-identical exercises as repeats.

        return None

    if exercise1 != exercise2:

        return None

    if numbers_differ:

        return None

    if (
        semantic_score >= SEMANTIC_THRESHOLD
        and (
            lexical >= LEXICAL_THRESHOLD
            or keyword >= 0.55
        )
    ):

        score = (
            0.65 * semantic_score
            + 0.20 * lexical
            + 0.15 * keyword
        )

        return {
            "category": "semantic",
            "similarity": round(
                score * 100,
                2
            ),
            "reason": (
                "Strong semantic similarity "
                "with supporting text evidence"
            ),
            **evidence
        }

    return None


def prepare_questions(papers):

    records = []

    for paper_index, paper in enumerate(papers):

        label = get_paper_label(
            paper,
            paper_index
        )

        main_questions = paper.get(
            "questions"
        )

        if main_questions is None:

            main_questions = extract_questions(
                paper.get("text", "")
            )

        seen = set()

        for question in main_questions:

            for subquestion in extract_subquestions(
                question
            ):

                cleaned = clean_question(
                    subquestion
                )

                normalized = normalize_question(
                    cleaned
                )

                if not normalized:
                    continue

                if normalized in seen:
                    continue

                seen.add(normalized)

                records.append({
                    "id": len(records),
                    "paper_index": paper_index,
                    "paper_label": label,
                    "question": cleaned,
                    "normalized": normalized
                })

    return records


def build_groups(
    records,
    matches,
    category
):
    """
    Conservative complete-link grouping.

    Every question must match all other
    questions in the same group.
    """

    by_pair = {}

    for match in matches:

        if match["category"] != category:
            continue

        pair = tuple(sorted([
            match["first_id"],
            match["second_id"]
        ]))

        by_pair[pair] = match

    groups = []

    assigned = set()

    ranked = sorted(
        by_pair.values(),
        key=lambda item: (
            item["similarity"]
        ),
        reverse=True
    )

    for match in ranked:

        first_id = match["first_id"]
        second_id = match["second_id"]

        if (
            first_id in assigned
            or second_id in assigned
        ):

            continue

        members = [
            first_id,
            second_id
        ]

        paper_ids = {
            records[first_id]["paper_index"],
            records[second_id]["paper_index"]
        }

        for candidate in records:

            candidate_id = candidate["id"]

            if candidate_id in assigned:
                continue

            if candidate_id in members:
                continue

            if candidate["paper_index"] in paper_ids:
                continue

            compatible = all(
                tuple(sorted([
                    candidate_id,
                    member
                ])) in by_pair
                for member in members
            )

            if compatible:

                members.append(
                    candidate_id
                )

                paper_ids.add(
                    candidate["paper_index"]
                )

        member_records = [
            records[item]
            for item in members
        ]

        group_scores = []

        for i in range(len(members)):

            for j in range(i + 1, len(members)):

                pair = tuple(sorted([
                    members[i],
                    members[j]
                ]))

                group_scores.append(
                    by_pair[pair]["similarity"]
                )

        group = {
            "category": category,
            "question": (
                member_records[0]["question"]
            ),
            "similar_question": (
                member_records[1]["question"]
            ),
            "similarity": round(
                min(group_scores),
                2
            ),
            "frequency": len(paper_ids),
            "papers": [
                item["paper_label"]
                for item in member_records
            ],
            "occurrences": [
                {
                    "question": item["question"],
                    "paper": item["paper_label"]
                }
                for item in member_records
            ]
        }

        groups.append(group)

        assigned.update(members)

    groups.sort(
        key=lambda item: (
            item["frequency"],
            item["similarity"]
        ),
        reverse=True
    )

    return groups


def analyze_repeated_questions(papers):

    start = time.perf_counter()

    records = prepare_questions(papers)

    matches = []

    comparisons = 0

    semantic_available = False

    warnings = []

    distinct_papers = {
        item["paper_index"]
        for item in records
    }

    if (
        len(records) >= 2
        and len(distinct_papers) >= 2
    ):

        questions = [
            item["normalized"]
            for item in records
        ]

        matrix = None

        try:

            matrix = similarity_matrix(
                questions,
                questions
            )

            semantic_available = True

        except Exception as error:

            warnings.append(
                "Semantic comparison unavailable. "
                "Exact matching and limited pattern "
                "matching were used."
            )

            print(
                "[ExamScope Repeats]",
                error
            )

        for i in range(len(records)):

            for j in range(
                i + 1,
                len(records)
            ):

                first = records[i]
                second = records[j]

                if (
                    first["paper_index"]
                    == second["paper_index"]
                ):

                    continue

                comparisons += 1

                semantic = (
                    float(matrix[i][j])
                    if matrix is not None
                    else 0.0
                )

                result = classify_pair(
                    first,
                    second,
                    semantic
                )

                if result is None:
                    continue

                matches.append({
                    "first_id": i,
                    "second_id": j,
                    "question": first["question"],
                    "similar_question": (
                        second["question"]
                    ),
                    "papers": [
                        first["paper_label"],
                        second["paper_label"]
                    ],
                    **result
                })

    exact_groups = build_groups(
        records,
        matches,
        "exact"
    )

    semantic_groups = build_groups(
        records,
        matches,
        "semantic"
    )

    practice_groups = build_groups(
        records,
        matches,
        "practice_variation"
    )

    repeated_groups = (
        exact_groups
        + semantic_groups
    )

    repeated_groups.sort(
        key=lambda item: (
            item["frequency"],
            item["similarity"]
        ),
        reverse=True
    )

    processing_time = round(
        time.perf_counter() - start,
        3
    )

    return {
        "total_papers": len(papers),
        "questions_analyzed": len(records),
        "comparisons": comparisons,
        "exact_groups": exact_groups,
        "semantic_groups": semantic_groups,
        "practice_groups": practice_groups,
        "repeated_groups": repeated_groups,
        "exact_repeat_count": len(exact_groups),
        "semantic_repeat_count": (
            len(semantic_groups)
        ),
        "practice_variation_count": (
            len(practice_groups)
        ),
        "total_repeated_groups": (
            len(repeated_groups)
        ),
        "semantic_available": semantic_available,
        "pair_matches": matches,
        "warnings": warnings,
        "processing_time": processing_time
    }
