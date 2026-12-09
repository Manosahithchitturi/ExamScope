
from collections import Counter
import re
import unicodedata


# ==================================================
# QUESTION NORMALIZATION
# ==================================================

def normalize_question(text):

    text = unicodedata.normalize(
        "NFKC",
        str(text or "")
    )

    text = re.sub(
        r"\[PAPER_UNIT:\d+\]",
        "",
        text
    )

    text = re.sub(
        r"\[\s*\d+(?:\.\d+)?\s*(?:M|MARKS?)\s*\]",
        "",
        text,
        flags=re.IGNORECASE
    )

    text = re.sub(
        r"^\s*(?:Q(?:UESTION)?\s*)?\d+[.)]\s*",
        "",
        text,
        flags=re.IGNORECASE
    )

    text = re.sub(
        r"^\s*\(?[a-zA-Z][.)]\s*",
        "",
        text
    )

    return " ".join(text.split())


# ==================================================
# REPEATED QUESTION EVIDENCE
# ==================================================

def build_repeat_index(repeat_analysis):

    index = {}

    categories = [

        ("exact_groups", "High Priority", 3),

        ("semantic_groups", "Concept Priority", 2),

        ("practice_groups", "Practice Priority", 1)

    ]

    for group_key, priority, weight in categories:

        for group in repeat_analysis.get(
            group_key, []
        ):

            frequency = int(
                group.get("frequency") or 0
            )

            if frequency < 2:
                continue

            questions = [

                group.get("question", ""),

                group.get("similar_question", "")

            ]

            for occurrence in group.get(
                "occurrences", []
            ):

                questions.append(
                    occurrence.get("question", "")
                )

            for question in questions:

                key = normalize_question(question)

                if not key:
                    continue

                evidence = {

                    "priority": priority,

                    "weight": weight,

                    "frequency": frequency,

                    "papers": group.get("papers") or []

                }

                previous = index.get(key)

                if (

                    previous is None

                    or (

                        weight,
                        frequency

                    ) > (

                        previous["weight"],
                        previous["frequency"]

                    )

                ):

                    index[key] = evidence

    return index


# ==================================================
# UNIT-WISE PREPARATION PRIORITIES
# ==================================================

def build_preparation_priorities(
    syllabus_analysis,
    repeat_analysis
):

    repeat_index = build_repeat_index(
        repeat_analysis or {}
    )

    result = []

    for position, unit in enumerate(

        syllabus_analysis.get("units", []),
        1

    ):

        questions = unit.get("questions") or []

        topic_counts = Counter()

        topic_names = {}

        important_questions = {}

        # ------------------------------------------
        # Count mapped questions for each topic.
        # ------------------------------------------

        for question in questions:

            if not isinstance(question, dict):
                continue

            topic = str(
                question.get("matched_topic") or ""
            ).strip()

            if topic:

                key = topic.casefold()

                topic_counts[key] += 1

                topic_names.setdefault(key, topic)


        # ------------------------------------------
        # Rank frequently tested syllabus topics.
        # ------------------------------------------

        important_topics = []

        for key, count in topic_counts.most_common():

            important_topics.append({

                "topic": topic_names[key],

                "question_count": count,

                "priority": (

                    "Frequently tested"

                    if count >= 2

                    else "Identified in papers"

                )

            })


        # ------------------------------------------
        # Identify important questions.
        # ------------------------------------------

        for question in questions:

            if not isinstance(question, dict):
                continue

            text = question.get("question", "")

            key = normalize_question(text)

            if not key:
                continue

            topic = str(
                question.get("matched_topic") or ""
            ).strip()

            topic_count = topic_counts.get(
                topic.casefold(), 0
            )

            evidence = repeat_index.get(key)

            if evidence:

                priority = evidence["priority"]

                weight = evidence["weight"]

                frequency = evidence["frequency"]

                papers = evidence["papers"]

            else:

                priority = (

                    "Topic Priority"

                    if topic_count >= 2

                    else "Available Practice"

                )

                weight = 0

                frequency = 0

                papers = []

            item = {

                "question": key,

                "topic": topic,

                "priority": priority,

                "weight": weight,

                "frequency": frequency,

                "topic_question_count": topic_count,

                "confidence": question.get(
                    "confidence", ""
                ),

                "papers": papers

            }

            if key not in important_questions:

                important_questions[key] = item


        # ------------------------------------------
        # Rank by repetition evidence first,
        # then by topic question count.
        # ------------------------------------------

        ranked_questions = sorted(

            important_questions.values(),

            key=lambda item: (

                item["weight"],

                item["frequency"],

                item["topic_question_count"],

                str(item["confidence"]).lower()
                == "high"

            ),

            reverse=True

        )

        repeated = [

            item for item in ranked_questions

            if item["weight"] > 0

        ]

        additional = [

            item for item in ranked_questions

            if item["weight"] == 0

        ]

        # Preserve all repeated questions.
        # Include up to eight additional suggestions.

        selected = repeated + additional[:8]

        result.append({

            "number": unit.get(
                "number", position
            ),

            "title": unit.get("title", ""),

            "important_topics": important_topics,

            "important_questions": selected,

            "total_mapped_questions": len(questions),

            "uncovered_topics": unit.get(
                "uncovered_topics", []
            )

        })

    return {

        "units": result,

        "total_important_topics": sum(

            len(unit["important_topics"])

            for unit in result

        ),

        "total_important_questions": sum(

            len(unit["important_questions"])

            for unit in result

        ),

        "disclaimer": (

            "Preparation priorities are based on "

            "uploaded examination papers and automated "

            "syllabus matching. They do not guarantee "

            "future examination questions."

        )

    }
