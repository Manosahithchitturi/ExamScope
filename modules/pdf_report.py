from modules.preparation_priority_engine import build_preparation_priorities


from io import BytesIO
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape
import re

import reportlab

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_CENTER
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    PageBreak,
    KeepTogether
)

from reportlab.graphics.shapes import (
    Drawing,
    Rect,
    String
)


# ==================================================
# REPORT DESIGN SYSTEM
# ==================================================

NAVY = colors.HexColor("#14233E")
BLUE = colors.HexColor("#3158A5")
CYAN = colors.HexColor("#577DC4")
GREEN = colors.HexColor("#168675")
MUTED = colors.HexColor("#64748B")
BORDER = colors.HexColor("#DCE3ED")
SURFACE = colors.HexColor("#F0F4FA")
WHITE = colors.white

FONT_REGULAR = "Helvetica"
FONT_BOLD = "Helvetica-Bold"


# ==================================================
# FONT CONFIGURATION
# ==================================================

def configure_fonts():

    global FONT_REGULAR, FONT_BOLD

    directory = (
        Path(reportlab.__file__).parent / "fonts"
    )

    regular = directory / "Vera.ttf"
    bold = directory / "VeraBd.ttf"

    if regular.exists() and bold.exists():

        pdfmetrics.registerFont(
            TTFont("ExamScopeRegular", str(regular))
        )

        pdfmetrics.registerFont(
            TTFont("ExamScopeBold", str(bold))
        )

        FONT_REGULAR = "ExamScopeRegular"
        FONT_BOLD = "ExamScopeBold"


configure_fonts()


# ==================================================
# TEXT UTILITIES
# ==================================================

def clean_text(value):

    if value is None:
        return ""

    text = str(value)

    text = re.sub(
        r"\[PAPER_UNIT:\d+\]",
        "",
        text
    )

    text = re.sub(
        r"[\x00-\x08\x0b\x0c\x0e-\x1f]",
        "",
        text
    )

    return text.strip()


def safe_text(value):

    return escape(
        clean_text(value)
    ).replace("\n", "<br/>")


def list_text(values):

    if not values:
        return "Not available"

    if isinstance(values, (list, tuple)):

        return ", ".join(
            clean_text(value)
            for value in values
        )

    return clean_text(values)


def percentage(value):

    try:
        return f"{float(value):.2f}%"
    except (ValueError, TypeError):
        return "Not available"


# ==================================================
# PARAGRAPH STYLES
# ==================================================

def create_styles():

    return {

        "brand": ParagraphStyle(
            "Brand",
            fontName=FONT_BOLD,
            fontSize=28,
            leading=34,
            textColor=NAVY,
            spaceAfter=8
        ),

        "title": ParagraphStyle(
            "ReportTitle",
            fontName=FONT_BOLD,
            fontSize=24,
            leading=30,
            textColor=NAVY,
            spaceAfter=10
        ),

        "heading": ParagraphStyle(
            "SectionHeading",
            fontName=FONT_BOLD,
            fontSize=16,
            leading=22,
            textColor=BLUE,
            spaceBefore=18,
            spaceAfter=12,
            keepWithNext=True
        ),

        "subheading": ParagraphStyle(
            "Subheading",
            fontName=FONT_BOLD,
            fontSize=11,
            leading=16,
            textColor=NAVY,
            spaceBefore=10,
            spaceAfter=6,
            keepWithNext=True
        ),

        "body": ParagraphStyle(
            "BodyText",
            fontName=FONT_REGULAR,
            fontSize=9.5,
            leading=15,
            textColor=NAVY,
            spaceAfter=7,
            splitLongWords=True
        ),

        "muted": ParagraphStyle(
            "MutedText",
            fontName=FONT_REGULAR,
            fontSize=8,
            leading=12,
            textColor=MUTED,
            spaceAfter=6,
            splitLongWords=True
        ),

        "metric": ParagraphStyle(
            "MetricValue",
            fontName=FONT_BOLD,
            fontSize=22,
            leading=28,
            alignment=TA_CENTER,
            textColor=BLUE
        ),

        "metric_label": ParagraphStyle(
            "MetricLabel",
            fontName=FONT_REGULAR,
            fontSize=9,
            leading=13,
            alignment=TA_CENTER,
            textColor=MUTED
        )

    }


# ==================================================
# PAGE HEADER AND FOOTER
# ==================================================

def decorate_page(canvas, document):

    width, height = A4

    canvas.saveState()

    canvas.setStrokeColor(BORDER)
    canvas.setLineWidth(0.6)

    canvas.line(
        42, height - 36,
        width - 42, height - 36
    )

    canvas.setFont(FONT_BOLD, 9)
    canvas.setFillColor(NAVY)

    canvas.drawString(
        42,
        height - 28,
        "ExamScope"
    )

    canvas.setFont(FONT_REGULAR, 7)
    canvas.setFillColor(MUTED)

    canvas.drawRightString(
        width - 42,
        height - 28,
        "ACADEMIC INTELLIGENCE REPORT"
    )

    canvas.line(
        42, 39,
        width - 42, 39
    )

    canvas.drawString(
        42,
        25,
        "Generated by ExamScope"
    )

    canvas.drawRightString(
        width - 42,
        25,
        f"Page {document.page}"
    )

    canvas.restoreState()


# ==================================================
# METRIC CARDS
# ==================================================

def create_metric_table(metrics, styles):

    rows = []

    for index in range(0, len(metrics), 2):

        pair = metrics[index:index + 2]
        row = []

        for value, label in pair:

            row.append([

                Paragraph(
                    safe_text(value),
                    styles["metric"]
                ),

                Spacer(1, 5),

                Paragraph(
                    safe_text(label),
                    styles["metric_label"]
                )

            ])

        if len(row) == 1:
            row.append("")

        rows.append(row)

    table = Table(
        rows,
        colWidths=[247, 247]
    )

    table.setStyle(TableStyle([

        ("BACKGROUND", (0, 0), (-1, -1), SURFACE),

        ("BOX", (0, 0), (-1, -1), .6, BORDER),

        ("INNERGRID", (0, 0), (-1, -1), .6, BORDER),

        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),

        ("TOPPADDING", (0, 0), (-1, -1), 13),

        ("BOTTOMPADDING", (0, 0), (-1, -1), 13)

    ]))

    return table


# ==================================================
# UNIT DISTRIBUTION CHART
# ==================================================

def create_unit_chart(units):

    maximum = max(

        [
            unit.get("question_count", 0)
            for unit in units
        ] or [1]

    )

    maximum = max(maximum, 1)

    height = len(units) * 28 + 15

    drawing = Drawing(495, height)

    for index, unit in enumerate(units):

        count = unit.get("question_count", 0)

        number = unit.get(
            "number",
            index + 1
        )

        y = height - (index + 1) * 28

        drawing.add(String(

            0,
            y + 3,
            f"Unit {number}",

            fontName=FONT_REGULAR,
            fontSize=9,
            fillColor=NAVY

        ))

        drawing.add(Rect(

            65,
            y,
            380,
            12,

            fillColor=SURFACE,
            strokeColor=None

        ))

        if count > 0:

            drawing.add(Rect(

                65,
                y,
                (count / maximum) * 380,
                12,

                fillColor=CYAN,
                strokeColor=None

            ))

        drawing.add(String(

            460,
            y + 2,
            str(count),

            fontName=FONT_BOLD,
            fontSize=9,
            fillColor=NAVY

        ))

    return drawing


# ==================================================
# MAIN PDF GENERATOR
# ==================================================

def build_pdf_report(data):

    buffer = BytesIO()

    styles = create_styles()

    summary = data.get("summary") or {}

    mapping = data.get("syllabus_analysis") or {}

    repeats = data.get("repeat_analysis") or {}

    validation = data.get("validation") or {}

    warnings = data.get("warnings") or []

    documents = data.get("results") or []

    units = mapping.get("units") or []

    subject = (
        summary.get("subject")
        or data.get("subject_name")
        or "Academic Analysis"
    )


    if subject.islower():
        subject = subject.title()

    document = SimpleDocTemplate(

        buffer,

        pagesize=A4,

        rightMargin=42,
        leftMargin=42,
        topMargin=55,
        bottomMargin=55,

        title=f"ExamScope - {subject}",

        author="ExamScope"

    )

    story = []


    def add(value, style="body"):

        if clean_text(value):

            story.append(
                Paragraph(
                    safe_text(value),
                    styles[style]
                )
            )


    def heading(value):

        add(value, "heading")


    def subheading(value):

        add(value, "subheading")


    def add_items(items):

        for item in items:

            add(f"- {item}")


    # ----------------------------------------------
    # 1. REPORT OVERVIEW
    # ----------------------------------------------

    add("ExamScope", "brand")

    add(
        "ACADEMIC INTELLIGENCE REPORT",
        "muted"
    )

    story.append(Spacer(1, 12))

    add(subject, "title")

    generated = datetime.now(
        timezone.utc
    ).strftime("%d %B %Y, %H:%M UTC")

    add(
        f"Generated: {generated}",
        "muted"
    )

    add(
        "Examination years: "
        + list_text(summary.get("exam_years"))
    )

    add(
        "Analysis status: "
        + (
            "Provisional - review recommended"
            if summary.get("provisional")
            else "Analysis completed"
        )
    )


    # ----------------------------------------------
    # 2. ANALYSIS SUMMARY
    # ----------------------------------------------


    heading("Report Contents")

    add(
        "Analysis Summary | Unit Distribution | "
        "Preparation Priorities | Detailed Syllabus Analysis | "
        "Repeated Questions | Manual Review | "
        "Document Information | Quality Warnings",
        "muted"
    )

    heading("Analysis Summary")

    metrics = [

        (
            summary.get("individual_questions", 0),
            "Individual questions"
        ),

        (
            summary.get("detected_papers", 0),
            "Detected examination papers"
        ),

        (
            percentage(
                summary.get("question_mapping_coverage")
            ),
            "Question mapping coverage"
        ),

        (
            percentage(
                summary.get("syllabus_topic_coverage")
            ),
            "Syllabus topic coverage"
        ),

        (
            summary.get("total_repeated_groups", 0),
            "Repeated question groups"
        ),

        (
            summary.get("review_questions", 0),
            "Questions requiring review"
        )

    ]

    story.append(
        create_metric_table(metrics, styles)
    )


    story.append(Spacer(1, 14))

    add(
        f"Mapped questions: "
        f"{summary.get('mapped_questions', 0)}"
        f" | Unmapped: "
        f"{summary.get('unmapped_questions', 0)}"
        f" | Mapping review: "
        f"{summary.get('review_questions', 0)}"
    )

    add(
        "Supplementary verification candidates: "
        f"{validation.get('total_questions', 0)}. "
        "These are not additional extracted questions.",
        "muted"
    )


    add(
        "Question mapping coverage represents the "
        "percentage of extracted questions assigned "
        "to suggested syllabus topics. It is not "
        "a measure of matching accuracy.",
        "muted"
    )

    add(
        "Syllabus topic coverage represents topics "
        "identified in the uploaded examination papers. "
        "It does not predict future examination questions.",
        "muted"
    )


    # ----------------------------------------------
    # 3. UNIT DISTRIBUTION
    # ----------------------------------------------

    if units:

        heading("Unit-wise Question Distribution")

        for offset in range(0, len(units), 18):

            story.append(
                create_unit_chart(
                    units[offset:offset + 18]
                )
            )

        add(
            f"Total syllabus topics: "
            f"{summary.get('total_topics', 0)}"
        )

        add(
            f"Mapped questions: "
            f"{summary.get('mapped_questions', 0)}"
        )

        add(
            f"Unmapped questions: "
            f"{summary.get('unmapped_questions', 0)}"
        )


    # ----------------------------------------------
    # 4. UNIT-WISE DETAILED ANALYSIS
    # ----------------------------------------------


    # ----------------------------------------------
    # PREPARATION PRIORITIES
    # ----------------------------------------------

    priorities = (

        data.get("preparation_priorities")

        or build_preparation_priorities(

            mapping,

            repeats

        )

    )

    heading("Exam Preparation Priorities")

    add(

        "Important questions and topics are ranked "

        "using repeated-question evidence and mapped "

        "question counts from the uploaded papers."

    )

    add(

        f"Identified preparation questions: "

        f"{priorities['total_important_questions']}"

    )

    add(priorities["disclaimer"], "muted")

    for unit in priorities["units"]:

        number = unit["number"]

        title = unit["title"]

        subheading(

            f"Unit {number}"

            + (f" - {title}" if title else "")

        )

        subheading("Important Topics")

        topics = unit["important_topics"]

        if not topics:

            add(

                "Insufficient mapped questions "

                "to identify preparation priorities."

            )

        for index, topic in enumerate(topics, 1):

            add(

                f"{index}. {topic['topic']}"

            )

            add(

                f"Mapped questions: "

                f"{topic['question_count']}"

                f" | {topic['priority']}",

                "muted"

            )

        subheading("Important Questions")

        questions = unit["important_questions"]

        if not questions:

            add("No reliable preparation suggestions.")

        for index, question in enumerate(questions, 1):

            question_start = len(story)


            add(

                f"{index}. {question['question']}"

            )

            add(

                f"Priority: {question['priority']}",

                "muted"

            )

            if question["topic"]:

                add(

                    f"Suggested topic: {question['topic']}",

                    "muted"

                )

            if question["frequency"] >= 2:

                add(

                    f"Repeated group frequency: "

                    f"{question['frequency']} papers",

                    "muted"

                )

            else:

                add(

                    f"Questions mapped to this topic: "

                    f"{question['topic_question_count']}",

                    "muted"

                )

            if question["confidence"]:

                add(

                    f"Mapping confidence: "

                    f"{question['confidence']}",

                    "muted"

                )


            if len(str(question.get("question", ""))) <= 1000:

                question_block = story[question_start:]

                story[question_start:] = [
                    KeepTogether(question_block)
                ]

            story.append(Spacer(1, 5))

        if unit["uncovered_topics"]:

            subheading("Additional Topics to Prepare")

            add_items(unit["uncovered_topics"])

            add(

                "These topics were not identified "

                "in the analyzed papers. They should "

                "not be excluded from preparation.",

                "muted"

            )

        story.append(Spacer(1, 12))


    heading("Detailed Syllabus Analysis")

    if not units:

        add("No syllabus units were identified.")

    for index, unit in enumerate(units, 1):

        number = unit.get("number", index)

        title = clean_text(
            unit.get("title")
        )

        subheading(
            f"Unit {number}"
            + (f" - {title}" if title else "")
        )

        add(
            f"Mapped questions: "
            f"{unit.get('question_count', 0)}"
            f" | Topic coverage: "
            f"{percentage(unit.get('topic_coverage'))}"
        )

        topics = unit.get("topics") or []

        if topics:

            subheading("Syllabus Topics")

            add_items(topics)

        covered = unit.get("covered_topics") or []

        if covered:

            subheading("Covered Topics")

            add_items(covered)

        uncovered = unit.get("uncovered_topics") or []

        if uncovered:

            subheading("Topics Not Identified in Papers")

            add_items(uncovered)

        questions = unit.get("questions") or []

        subheading("AI-Suggested Question Mapping")

        if not questions:

            add("No questions were mapped to this unit.")

        for qindex, question in enumerate(questions, 1):

            if isinstance(question, dict):

                add(
                    f"{qindex}. "
                    f"{question.get('question', '')}"
                )

                topic = question.get("matched_topic")

                confidence = question.get("confidence")

                if topic:

                    add(
                        f"Suggested topic: {topic}",
                        "muted"
                    )

                if confidence:

                    add(
                        f"Confidence category: {confidence}",
                        "muted"
                    )

            else:

                add(f"{qindex}. {question}")

        story.append(Spacer(1, 12))


    # ----------------------------------------------
    # 5. REPEATED AND SIMILAR QUESTIONS
    # ----------------------------------------------

    heading("Repeated Question Analysis")

    sections = [

        (
            "Exact Repeated Questions",
            repeats.get("exact_groups") or []
        ),

        (
            "AI-Suggested Similar Questions",
            repeats.get("semantic_groups") or []
        ),

        (
            "Practice Question Variations",
            repeats.get("practice_groups") or []
        )

    ]

    for label, groups in sections:

        subheading(label)

        if not groups:

            add("No groups identified.")

        for index, group in enumerate(groups, 1):

            add(
                f"{index}. {group.get('question', '')}"
            )

            similar = group.get("similar_question")

            if similar:

                add(
                    f"Related question: {similar}"
                )

            add(
                f"Frequency: "
                f"{group.get('frequency', 0)}",
                "muted"
            )

            occurrences = group.get("occurrences") or []

            for occurrence in occurrences:

                paper = occurrence.get("paper", "")

                question = occurrence.get("question", "")

                add(
                    f"{paper}: {question}",
                    "muted"
                )

            story.append(Spacer(1, 8))


    # ----------------------------------------------
    # 6. QUESTIONS REQUIRING REVIEW
    # ----------------------------------------------

    heading("Questions Requiring Review")

    review_questions = (
        mapping.get("review_questions") or []
    )

    unmapped_questions = (
        mapping.get("strictly_unmapped_questions")
        or []
    )

    for label, questions in [

        ("Uncertain Mappings", review_questions),

        ("Unmapped Questions", unmapped_questions)

    ]:

        subheading(label)

        if not questions:

            add("No questions in this category.")

        for index, question in enumerate(questions, 1):

            if isinstance(question, dict):

                question = question.get(
                    "question", ""
                )

            add(f"{index}. {question}")


    validation_results = (
        validation.get("results") or []
    )

    if validation_results:

        subheading("Additional Syllabus Verification")

        for item in validation_results:

            add(item.get("question", ""))

            add(
                item.get("display_status")
                or item.get("status")
                or "Review recommended",
                "muted"
            )

            add(item.get("reason", ""), "muted")


    # ----------------------------------------------
    # 7. DOCUMENT INFORMATION
    # ----------------------------------------------

    heading("Uploaded Documents")

    syllabus_name = data.get("syllabus_name")

    if syllabus_name:

        add(f"Syllabus: {syllabus_name}")

        add(
            f"Syllabus pages: "
            f"{data.get('syllabus_pages', 0)}",
            "muted"
        )

    for index, item in enumerate(documents, 1):

        subheading(
            f"{index}. "
            f"{item.get('filename', 'Document')}"
        )

        add(
            f"Pages: {item.get('pages', 0)}"
            f" | Detected papers: "
            f"{item.get('paper_count', 0)}"
        )

        add(
            f"Individual questions: "
            f"{item.get('individual_question_count', 0)}"
        )

        extraction = item.get("extraction") or {}

        if extraction:

            add(
                f"Native text pages: "
                f"{extraction.get('normal_pages', 0)}"
                f" | OCR pages: "
                f"{extraction.get('ocr_pages', 0)}",
                "muted"
            )


    # ----------------------------------------------
    # 8. QUALITY WARNINGS
    # ----------------------------------------------


    heading("Examination Paper Metadata")

    metadata_found = False

    for item in documents:

        for index, paper in enumerate(
            item.get("papers") or [],
            1
        ):

            metadata_found = True

            add(
                f"Paper {index} | "
                f"SET: {paper.get('set_number') or 'Not detected'}"
            )

            add(
                f"Session: "
                f"{paper.get('exam_session') or 'Not detected'}"
                f" | Regulation: "
                f"{paper.get('regulation') or 'Not detected'}",
                "muted"
            )

    if not metadata_found:

        add("Examination metadata unavailable.")

    add(
        "Verify that uploaded examination papers and "
        "syllabus belong to the same course and regulation. "
        "Different curriculum versions may contain "
        "different topics and unit structures.",
        "muted"
    )

    heading("Extraction Quality and Warnings")

    if not warnings:

        add("No extraction warning messages reported.")

    for warning in warnings:

        filename = warning.get("filename", "")

        message = warning.get("message", "")

        add(
            f"{filename}: {message}"
            if filename
            else message
        )


    # ----------------------------------------------
    # 9. DISCLAIMER
    # ----------------------------------------------

    heading("Important Information")

    add(
        "ExamScope uses automated PDF extraction, "
        "optical character recognition, semantic "
        "similarity and AI-assisted syllabus matching."
    )

    add(
        "Automated results may contain extraction "
        "errors or incorrect topic assignments. "
        "Students should verify important results "
        "against their official syllabus and original "
        "examination papers."
    )

    add(
        "Repeated questions and coverage statistics "
        "are preparation aids, not guarantees of "
        "future examination content."
    )


    # ----------------------------------------------
    # BUILD FINAL PDF
    # ----------------------------------------------

    document.build(

        story,

        onFirstPage=decorate_page,

        onLaterPages=decorate_page

    )

    buffer.seek(0)

    return buffer
