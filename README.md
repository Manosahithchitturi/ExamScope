# ExamScope

### AI-Powered Exam Paper Analysis and Syllabus Mapping System

ExamScope is an intelligent academic analysis platform that
helps students analyze previous examination papers, identify
repeated questions, understand syllabus coverage, and organize
their examination preparation.

## Key Features

- Intelligent PDF text extraction
- Adaptive OCR for scanned and image-based PDFs
- Automatic detection of multiple question paper sets
- AI-powered semantic question matching
- Cross-encoder-assisted syllabus mapping
- Exact and semantic repeated question detection
- Practice variation identification
- Unit-wise syllabus coverage analysis
- Evidence-based preparation priorities
- Confidence-based question classification
- PDF extraction caching
- Downloadable analytical PDF reports
- Responsive dark and light mode interface
- Interactive 3D Knowledge Atlas
- Duplicate document detection

## Technology Stack

| Component | Technology |
|---|---|
| Programming Language | Python |
| Backend | Flask |
| Frontend | HTML, CSS, JavaScript |
| PDF Processing | PyMuPDF |
| OCR | Tesseract OCR, Pillow |
| Natural Language Processing | NLTK |
| Semantic Analysis | Sentence Transformers |
| AI Models | MiniLM, Cross-Encoder |
| Machine Learning | PyTorch, Scikit-learn |
| Report Generation | ReportLab |
| WSGI Server | Waitress |

## System Workflow

1. Upload the syllabus PDF.
2. Enter the subject name.
3. Upload previous examination question papers.
4. Extract document content using adaptive PDF processing.
5. Identify examination papers and individual questions.
6. Map questions to relevant syllabus topics.
7. Analyze repeated questions and syllabus coverage.
8. Generate preparation priorities and downloadable reports.

## Installation

Prerequisites:

- Python 3.13 (tested development environment)
- Git
- Tesseract OCR with English language support
- Internet access for initial AI model downloads

Create a virtual environment:

    python -m venv venv

Activate the environment on Windows:

    .\venv\Scripts\Activate.ps1

Install Python dependencies:

    python -m pip install -r requirements.txt

Ensure Tesseract OCR is installed and accessible.

## Run the Application

Development server:

    python app.py

Production WSGI server:

    waitress-serve --listen=127.0.0.1:5000 --threads=4 --max-request-body-size=67108864 app:app

Open:

    http://127.0.0.1:5000

## AI Models

- sentence-transformers/all-MiniLM-L6-v2
- cross-encoder/ms-marco-MiniLM-L6-v2

The application uses locally executed pretrained AI models.
No paid AI API or external database is required.

## Limitations

- Analysis accuracy depends on document quality.
- Ambiguous questions may require manual verification.
- Different examination regulations may affect syllabus mapping.
- Preparation priorities are based on uploaded papers and
  do not guarantee future examination questions.
- Initial AI model downloads require internet connectivity.

## Developer

**Chitturi Mano Sahith**

B.Tech - Computer Science and Engineering

Kakinada Institute of Technology and Science

## Project Type

Academic Mini Project | Artificial Intelligence |
Natural Language Processing | Web Application

