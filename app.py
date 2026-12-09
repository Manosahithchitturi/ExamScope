
import os
import re
import time
import hashlib
import logging
import unicodedata

from threading import Lock

from flask import (
    Flask,
    render_template,
    request,
    jsonify
)

from modules.pdf_extractor import (
    extract_pdf_pages
)

from modules.paper_detector import (
    detect_question_papers
)

from modules.question_analyzer import (
    extract_questions,
    extract_subquestions,
    remove_unit_marker
)

from modules.syllabus_mapper import (
    extract_units,
    map_questions_to_units
)

from modules.syllabus_validator import (
    validate_questions
)

from modules.repeated_question_engine import (
    analyze_repeated_questions
)


# --------------------------------------------------
# APPLICATION CONFIGURATION
# --------------------------------------------------


from flask import make_response, send_file

from modules.pdf_report import build_pdf_report

from modules.preparation_priority_engine import (
    build_preparation_priorities
)

from modules.report_cache import (
    register_report,
    get_report
)


app = Flask(__name__)

app.config["MAX_CONTENT_LENGTH"] = (
    61 * 1024 * 1024
)

MAX_QUESTION_FILES = 20

MAX_FILE_SIZE = 30 * 1024 * 1024

MAX_TOTAL_UPLOAD_SIZE = 60 * 1024 * 1024


@app.before_request
def enforce_combined_upload_limit():

    if request.method != "POST" or request.path != "/analyze":
        return None

    total_size = 0

    for _, uploaded_files in request.files.lists():

        for uploaded_file in uploaded_files:

            stream = uploaded_file.stream

            original_position = stream.tell()

            try:

                stream.seek(0, 2)

                total_size += stream.tell()

            finally:

                stream.seek(original_position)

            if total_size > MAX_TOTAL_UPLOAD_SIZE:

                return render_template(
                    "index.html",
                    error="The combined upload exceeds the combined file limit."
                ), 413

    return None

MAX_SYLLABUS_PAGES = 500

MAX_PAPER_PAGES = 100

MAX_TOTAL_PAPER_PAGES = 200

MAX_ANALYSIS_QUESTIONS = 500

ANALYSIS_LOCK = Lock()

logging.basicConfig(
    level=logging.INFO
)

logger = logging.getLogger(
    "ExamScope"
)


# --------------------------------------------------
# SYLLABUS PATTERNS
# --------------------------------------------------

UNIT_HEADING = re.compile(
    r"^\s*(?:UNIT|MODULE|CHAPTER)"
    r"\s*[-\u2013\u2014:]?\s*"
    r"(?:IV|III|II|I|V|VI|VII|VIII|IX|X|\d{1,2})"
    r"\b",
    re.IGNORECASE
)

SEMESTER_HEADING = re.compile(
    r"\b(?:I|II|III|IV|V|1ST|2ND|3RD|4TH)"
    r"\s+YEAR\s+"
    r"(?:I|II|III|IV|V|1ST|2ND|3RD|4TH)"
    r"\s+SEMESTER\b",
    re.IGNORECASE
)

REFERENCE_HEADING = re.compile(
    r"^\s*(?:TEXT\s*BOOKS?|"
    r"REFERENCE\s*BOOKS?|REFERENCES?|"
    r"SUGGESTED\s+READINGS?|"
    r"WEB\s+REFERENCES?)\s*:?",
    re.IGNORECASE
)


# --------------------------------------------------
# INPUT VALIDATION
# --------------------------------------------------

class InputError(Exception):

    pass


def allowed_file(filename):

    return bool(
        filename
        and filename.lower().endswith(".pdf")
    )


def normalize_text(text):

    text = unicodedata.normalize(
        "NFKC",
        str(text or "")
    )

    text = text.casefold()

    text = re.sub(
        r"[\u2013\u2014]",
        "-",
        text
    )

    text = re.sub(
        r"[^\w+#\s-]",
        " ",
        text
    )

    return re.sub(
        r"\s+",
        " ",
        text
    ).strip()


def safe_display_name(filename):

    filename = str(
        filename or "Document.pdf"
    )

    filename = filename.replace(
        "\\",
        "/"
    ).split("/")[-1]

    return filename[:200]


def read_uploaded_pdf(
    file,
    max_pages
):

    import pymupdf

    filename = safe_display_name(
        file.filename
    )

    if not allowed_file(filename):

        raise InputError(
            f"{filename} must be a PDF file."
        )

    data = file.read(
        MAX_FILE_SIZE + 1
    )

    if not data:

        raise InputError(
            f"{filename} is empty."
        )

    if len(data) > MAX_FILE_SIZE:

        raise InputError(
            f"{filename} exceeds the "
            "30 MB individual file limit."
        )

    if b"%PDF-" not in data[:1024]:

        raise InputError(
            f"{filename} is not a valid PDF."
        )

    try:

        with pymupdf.open(
            stream=data,
            filetype="pdf"
        ) as document:

            if document.needs_pass:

                raise InputError(
                    f"{filename} is password protected."
                )

            page_count = len(document)

            if page_count == 0:

                raise InputError(
                    f"{filename} contains no pages."
                )

            if page_count > max_pages:

                raise InputError(
                    f"{filename} exceeds the "
                    f"{max_pages}-page limit."
                )

    except InputError:

        raise

    except Exception:

        raise InputError(
            f"{filename} could not be opened. "
            "The PDF may be damaged."
        )

    return {
        "filename": filename,
        "data": data,
        "hash": hashlib.sha256(
            data
        ).hexdigest(),
        "size": len(data),
        "page_count": page_count
    }


# --------------------------------------------------
# SUBJECT EXTRACTION
# --------------------------------------------------

def count_unit_headings(lines):

    return sum(
        1
        for line in lines
        if UNIT_HEADING.match(line)
    )


def is_reference_heading(line):

    return bool(
        REFERENCE_HEADING.match(
            line.strip()
        )
    )


def clean_subject_section(lines):

    cleaned = []

    for line in lines:

        if is_reference_heading(line):

            break

        cleaned.append(line)

    return "\n".join(
        cleaned
    ).strip()


def extract_subject_section(
    syllabus_text,
    subject_name
):

    lines = [
        re.sub(
            r"\s+",
            " ",
            line
        ).strip()

        for line in syllabus_text.splitlines()

        if line.strip()
    ]

    subject_key = normalize_text(
        subject_name
    )

    if not subject_key:

        return None

    candidates = []

    subject_pattern = re.compile(
        r"(?<!\w)"
        + re.escape(subject_key)
        + r"(?!\w)"
    )

    for index, line in enumerate(lines):

        normalized_line = normalize_text(
            line
        )

        if not subject_pattern.search(
            normalized_line
        ):

            continue

        # Avoid long body paragraphs.

        if len(normalized_line) > max(
            len(subject_key) + 100,
            160
        ):

            continue

        start_index = index

        for previous in range(
            index,
            max(-1, index - 8),
            -1
        ):

            if SEMESTER_HEADING.search(
                lines[previous]
            ):

                start_index = previous

                break

        end_index = len(lines)

        for next_index in range(
            index + 1,
            len(lines)
        ):

            if SEMESTER_HEADING.search(
                lines[next_index]
            ):

                end_index = next_index

                break

        section_lines = lines[
            start_index:end_index
        ]

        section_text = clean_subject_section(
            section_lines
        )

        section_normalized = normalize_text(
            section_text
        )

        unit_count = count_unit_headings(
            section_text.splitlines()
        )

        score = unit_count * 10

        if subject_key == normalized_line:

            score += 15

        if subject_key in section_normalized:

            score += 5

        if "course objectives" in section_normalized:

            score += 3

        if "course outcomes" in section_normalized:

            score += 2

        if unit_count >= 5:

            score += 10

        if unit_count == 0:

            score -= 20

        candidates.append({
            "score": score,
            "unit_count": unit_count,
            "text": section_text
        })

    if not candidates:

        return None

    best = max(
        candidates,
        key=lambda item: (
            item["score"],
            item["unit_count"]
        )
    )

    if best["unit_count"] == 0:

        return None

    return best["text"]


# --------------------------------------------------
# PDF QUALITY AND WARNINGS
# --------------------------------------------------

def collect_pdf_warnings(
    filename,
    report
):

    warnings = []

    if not report.get(
        "extraction_complete",
        False
    ):

        warnings.append({
            "type": "error",
            "filename": filename,
            "message": (
                "PDF extraction is incomplete. "
                "Some content may be missing."
            )
        })

    low_quality_pages = []

    review_pages = []

    for page in report.get(
        "page_details", []
    ):

        assessments = []

        full_report = page.get(
            "ocr_report", {}
        )

        if full_report.get(
            "quality_assessment"
        ):

            assessments.append(
                full_report["quality_assessment"]
            )

        region_report = page.get(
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

                assessments.append(
                    assessment
                )

        poor_quality = any(

            assessment.get(
                "quality_status"
            ) == "unreliable"

            or assessment.get(
                "quality_score", 100
            ) < 85

            or (
                assessment.get(
                    "has_confidence_evidence",
                    False
                )

                and assessment.get(
                    "average_ocr_confidence",
                    100
                ) < 75
            )

            for assessment in assessments
        )

        if poor_quality:

            low_quality_pages.append(
                page["page"]
            )

        elif (
            page.get("ocr_needs_review")
            and (
                page.get("full_ocr_used", False)
                or page.get("region_ocr_used", False)
            )
        ):

            review_pages.append(
                page["page"]
            )

    if low_quality_pages:

        warnings.append({
            "type": "warning",
            "filename": filename,
            "pages": low_quality_pages,
            "message": (
                "Poor PDF quality detected. "
                "Some questions or technical expressions "
                "may be missing or inaccurate. "
                "Please upload a clearer PDF."
            )
        })

    if review_pages:

        warnings.append({
            "type": "info",
            "filename": filename,
            "pages": review_pages,
            "message": (
                "Some image-based content requires "
                "manual verification."
            )
        })

    for warning in report.get(
        "warnings", []
    ):

        warnings.append({
            "type": "warning",
            "filename": filename,
            "message": str(warning)
        })

    return warnings


def summarize_extraction(report):

    return {
        "total_pages": report.get(
            "total_pages", 0
        ),
        "normal_pages": report.get(
            "normal_pages", 0
        ),
        "ocr_pages": report.get(
            "ocr_pages", 0
        ),
        "header_ocr_pages": report.get(
            "header_ocr_pages", 0
        ),
        "region_ocr_pages": report.get(
            "region_ocr_pages", 0
        ),
        "mixed_pages": report.get(
            "mixed_pages", 0
        ),
        "failed_pages": report.get(
            "failed_pages", 0
        ),
        "partial_pages": report.get(
            "partial_pages", 0
        ),
        "corrections": report.get(
            "ocr_total_corrections", 0
        ),
        "review_pages": report.get(
            "ocr_review_pages", 0
        ),
        "needs_review": report.get(
            "ocr_needs_review", False
        ),
        "cache_hit": report.get(
            "cache_hit", False
        ),
        "extraction_complete": report.get(
            "extraction_complete", False
        ),
        "processing_time": report.get(
            "processing_time", 0
        )
    }


# --------------------------------------------------
# QUESTION PAPER PROCESSING
# --------------------------------------------------

def process_question_papers(
    uploads
):

    documents = []

    detected_papers = []

    warnings = []

    all_questions = []

    main_question_count = 0

    seen_papers = set()

    duplicate_papers = 0

    for upload in uploads:

        filename = upload["filename"]

        report = extract_pdf_pages(
            upload["data"],
            document_type="question_paper",
            use_cache=True
        )

        warnings.extend(
            collect_pdf_warnings(
                filename,
                report
            )
        )

        if not report["text"].strip():

            warnings.append({
                "type": "error",
                "filename": filename,
                "message": (
                    "No readable question paper "
                    "content could be extracted."
                )
            })

            continue

        papers = detect_question_papers(
            report["pages"],
            filename=filename
        )

        document_papers = []

        document_main_count = 0

        document_individual_count = 0

        for paper in papers:

            text = paper.get(
                "text", ""
            )

            questions = extract_questions(
                text
            )

            individual_questions = []

            for question in questions:

                individual_questions.extend(
                    extract_subquestions(
                        question
                    )
                )

            if not individual_questions:

                warnings.append({
                    "type": "warning",
                    "filename": filename,
                    "message": (
                        "A possible question paper was "
                        "detected, but its questions "
                        "could not be reliably extracted."
                    )
                })

                continue

            # Prevent identical paper contents
            # from inflating repeat frequency.

            fingerprint_source = re.sub(
                r"\s+",
                " ",
                unicodedata.normalize(
                    "NFKC",
                    text
                )
            ).strip()

            paper_hash = hashlib.sha256(
                fingerprint_source.encode(
                    "utf-8"
                )
            ).hexdigest()

            if paper_hash in seen_papers:

                duplicate_papers += 1

                continue

            seen_papers.add(
                paper_hash
            )

            paper["questions"] = questions

            paper["main_question_count"] = len(
                questions
            )

            paper["individual_question_count"] = len(
                individual_questions
            )

            paper["paper_id"] = (
                len(detected_papers) + 1
            )

            paper["extraction_needs_review"] = (
                report.get(
                    "ocr_needs_review",
                    False
                )
            )

            detected_papers.append(
                paper
            )

            all_questions.extend(
                individual_questions
            )

            main_question_count += len(
                questions
            )

            document_main_count += len(
                questions
            )

            document_individual_count += len(
                individual_questions
            )

            document_papers.append({
                "paper_id": paper["paper_id"],
                "paper_number": paper.get(
                    "paper_number"
                ),
                "set_number": paper.get(
                    "set_number"
                ),
                "exam_date": paper.get(
                    "exam_date"
                ),
                "exam_session": paper.get(
                    "exam_session"
                ),
                "regulation": paper.get(
                    "regulation"
                ),
                "start_page": paper.get(
                    "start_page"
                ),
                "end_page": paper.get(
                    "end_page"
                ),
                "main_question_count": len(
                    questions
                ),
                "individual_question_count": len(
                    individual_questions
                ),
                "confidence": paper.get(
                    "confidence"
                )
            })

        documents.append({
            "filename": filename,
            "pages": report["total_pages"],
            "characters": len(
                report["text"]
            ),
            "file_size": upload["size"],
            "paper_count": len(
                document_papers
            ),
            "main_question_count": (
                document_main_count
            ),
            "individual_question_count": (
                document_individual_count
            ),
            "papers": document_papers,
            "extraction": summarize_extraction(
                report
            )
        })

    if duplicate_papers:

        warnings.append({
            "type": "info",
            "message": (
                f"{duplicate_papers} duplicate "
                "question paper contents were skipped."
            )
        })

    return {
        "documents": documents,
        "papers": detected_papers,
        "questions": all_questions,
        "main_question_count": (
            main_question_count
        ),
        "duplicate_papers": duplicate_papers,
        "warnings": warnings
    }


# --------------------------------------------------
# SYLLABUS VALIDATION
# --------------------------------------------------

def validate_uncertain_questions(
    mapping,
    selected_syllabus,
    units,
    syllabus_report
):

    uncertain = []

    seen = set()

    for key in [
        "review_questions",
        "unmapped_questions",
        "strictly_unmapped_questions"
    ]:

        for item in mapping.get(
            key, []
        ):

            if isinstance(item, dict):

                question = item.get(
                    "question", ""
                )

            else:

                question = str(item)

            question = remove_unit_marker(
                question
            ).strip()

            normalized = normalize_text(
                question
            )

            if not normalized:

                continue

            if normalized in seen:

                continue

            seen.add(normalized)

            uncertain.append(question)

    if not uncertain:

        return {
            "results": [],
            "total_questions": 0,
            "matched": 0,
            "needs_review": 0,
            "not_found": 0,
            "verification_failed": 0
        }

    result = validate_questions(
        uncertain,
        selected_syllabus,
        units,
        extraction_report=syllabus_report,
        subject_verified=bool(
            selected_syllabus
        )
    )

    for item in result.get(
        "results", []
    ):

        best_match = item.get(
            "best_match"
        ) or {}

        if item["status"] == "matched":

            item["display_status"] = (
                "Syllabus match suggested"
            )

        elif (
            item.get(
                "full_search_completed",
                False
            )

            and item.get(
                "cross_encoder_verified",
                False
            )

            and not best_match.get(
                "possible_match",
                True
            )
        ):

            item["display_status"] = (
                "No reliable syllabus match found"
            )

        else:

            item["display_status"] = (
                "Needs manual review"
            )

    return result


# --------------------------------------------------
# MAIN ANALYSIS PIPELINE
# --------------------------------------------------

def run_analysis(
    subject_name,
    syllabus_upload,
    question_uploads
):

    start = time.perf_counter()

    warnings = []

    syllabus_report = extract_pdf_pages(
        syllabus_upload["data"],
        document_type="syllabus",
        use_cache=True
    )

    warnings.extend(
        collect_pdf_warnings(
            syllabus_upload["filename"],
            syllabus_report
        )
    )

    syllabus_text = syllabus_report["text"]

    if not syllabus_text.strip():

        raise InputError(
            "No readable syllabus text was found. "
            "Please upload a clearer syllabus PDF."
        )

    selected_syllabus = extract_subject_section(
        syllabus_text,
        subject_name
    )

    if not selected_syllabus:

        raise InputError(
            f"Could not reliably identify the syllabus "
            f"for '{subject_name}'. "
            "Check the subject name or upload "
            "the relevant subject syllabus."
        )

    units = extract_units(
        selected_syllabus
    )

    if not units:

        raise InputError(
            "No recognizable syllabus units were found. "
            "Please check the syllabus format."
        )

    paper_result = process_question_papers(
        question_uploads
    )

    warnings.extend(
        paper_result["warnings"]
    )

    all_questions = paper_result[
        "questions"
    ]

    if not all_questions:

        raise InputError(
            "No questions could be reliably extracted. "
            "Please upload readable question papers."
        )

    if len(all_questions) > MAX_ANALYSIS_QUESTIONS:

        raise InputError(
            "The uploaded files contain too many "
            "questions for a single analysis. "
            "Please analyze up to 500 questions "
            "at a time."
        )

    # AI-based syllabus mapping

    mapping = map_questions_to_units(
        all_questions,
        selected_syllabus
    )

    # Supplementary verification for
    # uncertain or unmatched questions.

    validation = validate_uncertain_questions(
        mapping,
        selected_syllabus,
        units,
        syllabus_report
    )

    # Repeated questions and practice patterns

    repeated = analyze_repeated_questions(
        paper_result["papers"]
    )

    for warning in repeated.get(
        "warnings", []
    ):

        warnings.append({
            "type": "warning",
            "message": warning
        })

    years = set()

    for paper in paper_result["papers"]:

        date_information = " ".join([
            str(
                paper.get("exam_date") or ""
            ),
            str(
                paper.get("exam_session") or ""
            )
        ])

        years.update(
            re.findall(
                r"\b(?:19|20)\d{2}\b",
                date_information
            )
        )

    processing_time = round(
        time.perf_counter() - start,
        3
    )

    provisional = any(
        warning.get("type") in {
            "error", "warning"
        }
        for warning in warnings
    )

    provisional = bool(
        provisional
        or syllabus_report.get(
            "ocr_needs_review", False
        )
        or any(
            document["extraction"].get(
                "needs_review", False
            )
            for document in paper_result[
                "documents"
            ]
        )
    )

    summary = {
        "subject": subject_name,
        "uploaded_documents": len(
            paper_result["documents"]
        ),
        "detected_papers": len(
            paper_result["papers"]
        ),
        "main_questions": paper_result[
            "main_question_count"
        ],
        "individual_questions": len(
            all_questions
        ),
        "total_units": len(
            units
        ),
        "total_topics": mapping.get(
            "total_topics", 0
        ),
        "mapped_questions": mapping.get(
            "mapped_questions", 0
        ),
        "unmapped_questions": mapping.get(
            "strictly_unmapped_count",
            max(
                0,
                mapping.get("unmapped_count", 0)
                - mapping.get("review_count", 0)
            )
        ),
        "review_questions": mapping.get(
            "review_count", 0
        ),
        "question_mapping_coverage": mapping.get(
            "question_mapping_coverage",
            mapping.get(
                "coverage_percentage", 0
            )
        ),
        "syllabus_topic_coverage": mapping.get(
            "syllabus_topic_coverage", 0
        ),
        "exact_repeat_groups": repeated[
            "exact_repeat_count"
        ],
        "semantic_repeat_groups": repeated[
            "semantic_repeat_count"
        ],
        "practice_variation_groups": repeated[
            "practice_variation_count"
        ],
        "total_repeated_groups": repeated[
            "total_repeated_groups"
        ],
        "exam_years": sorted(years),
        "processing_time": processing_time,
        "provisional": provisional
    }

    return {
        "results": paper_result["documents"],
        "detected_papers": paper_result[
            "papers"
        ],
        "analysis": repeated[
            "repeated_groups"
        ],
        "repeat_analysis": repeated,
        "syllabus_analysis": mapping,
        "validation": validation,
        "summary": summary,
        "warnings": warnings,
        "syllabus_name": syllabus_upload[
            "filename"
        ],
        "syllabus_pages": syllabus_report[
            "total_pages"
        ],
        "syllabus_characters": len(
            syllabus_text
        ),
        "selected_syllabus_characters": len(
            selected_syllabus
        ),
        "syllabus_extraction": (
            summarize_extraction(
                syllabus_report
            )
        ),
        "subject_name": subject_name,
        "processing_time": processing_time
    }


# --------------------------------------------------
# FLASK ROUTES
# --------------------------------------------------

@app.route("/")
def home():

    return render_template(
        "index.html"
    )


@app.route("/health")
def health():

    return jsonify({
        "status": "ok",
        "application": "ExamScope"
    })


@app.route("/analyze", methods=["POST"])
def analyze():

    subject_name = request.form.get(
        "subject_name", ""
    ).strip()

    try:

        if not subject_name:

            raise InputError(
                "Please enter a subject name."
            )

        if len(subject_name) > 150:

            raise InputError(
                "Subject name is too long."
            )

        question_files = [
            file
            for file in request.files.getlist(
                "question_papers"
            )
            if file.filename
        ]

        syllabus_file = request.files.get(
            "syllabus"
        )

        if not question_files:

            raise InputError(
                "Please upload at least one "
                "question paper PDF."
            )

        if len(question_files) > MAX_QUESTION_FILES:

            raise InputError(
                "Please upload a maximum of "
                "20 question paper files."
            )

        if (
            not syllabus_file
            or not syllabus_file.filename
        ):

            raise InputError(
                "Please upload a syllabus PDF."
            )

        syllabus_upload = read_uploaded_pdf(
            syllabus_file,
            MAX_SYLLABUS_PAGES
        )

        question_uploads = []

        seen_hashes = {
            syllabus_upload["hash"]
        }

        duplicates = []

        for file in question_files:

            upload = read_uploaded_pdf(
                file,
                MAX_PAPER_PAGES
            )

            if upload["hash"] in seen_hashes:

                duplicates.append(
                    upload["filename"]
                )

                continue

            seen_hashes.add(
                upload["hash"]
            )

            question_uploads.append(
                upload
            )

        if not question_uploads:

            raise InputError(
                "Please upload distinct question "
                "papers, not copies of the syllabus."
            )

        total_pages = sum(
            upload["page_count"]
            for upload in question_uploads
        )

        if total_pages > MAX_TOTAL_PAPER_PAGES:

            raise InputError(
                "The question paper PDFs exceed "
                "the combined 200-page limit."
            )

        # Serialize expensive OCR and model inference
        # to reduce memory pressure.

        if not ANALYSIS_LOCK.acquire(
            blocking=False
        ):

            return render_template(
                "index.html",
                error=(
                    "Another analysis is currently "
                    "running. Please try again shortly."
                ),
                subject_name=subject_name
            ), 503

        try:

            context = run_analysis(
                subject_name,
                syllabus_upload,
                question_uploads
            )

        finally:

            ANALYSIS_LOCK.release()

        if duplicates:

            context["warnings"].append({
                "type": "info",
                "message": (
                    f"{len(duplicates)} duplicate "
                    "PDF uploads were skipped."
                )
            })

        context["summary"][
            "duplicate_uploads"
        ] = len(duplicates)

        logger.info(
            "Analysis completed: %s",
            context["summary"]
        )

        context["preparation_priorities"] = (
            build_preparation_priorities(

                context.get("syllabus_analysis") or {},

                context.get("repeat_analysis") or {}

            )
        )

        context["report_token"] = None

        try:

            context["report_token"] = register_report(
                context
            )

        except Exception:

            logger.exception(
                "Unable to register downloadable report."
            )

        response = make_response(

            render_template(

                "index.html",

                **context

            )

        )

        response.headers["Cache-Control"] = (
            "private, no-store"
        )

        response.headers["Referrer-Policy"] = (
            "no-referrer"
        )

        return response

    except InputError as error:

        return render_template(
            "index.html",
            error=str(error),
            subject_name=subject_name
        ), 400

    except Exception:

        logger.exception(
            "Analysis failed"
        )

        return render_template(
            "index.html",
            error=(
                "An error occurred while analyzing "
                "the PDFs. Please check your files "
                "and try again."
            ),
            subject_name=subject_name
        ), 500


@app.errorhandler(413)
def file_too_large(error):

    return render_template(
        "index.html",
        error=(
            "The combined upload exceeds 60 MB. "
            "Please reduce the file sizes."
        )
    ), 413


# --------------------------------------------------
# APPLICATION ENTRY POINT
# --------------------------------------------------


@app.route("/download-report", methods=["POST"])
def download_report():

    token = request.form.get(

        "report_token", ""

    )

    data = get_report(token)

    if data is None:

        return jsonify({

            "error":

                "This report has expired or is unavailable. "

                "Please run a new analysis."

        }), 404, {"Cache-Control": "no-store"}

    try:

        pdf = build_pdf_report(data)

        summary = data.get("summary") or {}

        subject = str(

            summary.get("subject")

            or data.get("subject_name")

            or "Academic Analysis"

        )

        import re

        safe_subject = re.sub(

            r"[^A-Za-z0-9_-]+",

            "_",

            subject

        ).strip("_")[:80]

        filename = (

            f"ExamScope_{safe_subject or 'Report'}.pdf"

        )

        response = send_file(

            pdf,

            mimetype="application/pdf",

            as_attachment=True,

            download_name=filename,

            max_age=0

        )

        response.headers["Cache-Control"] = (
            "private, no-store"
        )

        response.headers["X-Content-Type-Options"] = (
            "nosniff"
        )

        return response

    except Exception:

        logger.exception(

            "PDF report generation failed."

        )

        return jsonify({

            "error":

                "Unable to generate the PDF report. "

                "Please try again."

        }), 500, {"Cache-Control": "no-store"}



@app.route("/favicon.ico")
def favicon():
    return app.send_static_file("favicon.ico")


if __name__ == "__main__":

    app.run(
        host="0.0.0.0",
        port=int(
            os.environ.get(
                "PORT", 5000
            )
        ),
        debug=False,
        use_reloader=False
    )
