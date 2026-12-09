
import re
import threading
import unicodedata

import numpy as np

from functools import lru_cache
from nltk.stem.snowball import SnowballStemmer
from sentence_transformers import SentenceTransformer


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"

DEVICE = "cpu"
BATCH_SIZE = 32
CACHE_SIZE = 4096

SEMANTIC_WEIGHT = 0.75
KEYWORD_WEIGHT = 0.25

_model = None
_model_lock = threading.RLock()

stemmer = SnowballStemmer("english")


STOP_WORDS = {
    "the", "a", "an", "is", "are", "was", "were",
    "of", "in", "on", "to", "for", "with", "and",
    "or", "by", "from", "as", "it", "this", "that",
    "these", "those", "what", "which", "when",
    "where", "why", "how", "explain", "describe",
    "discuss", "define", "write", "list", "give",
    "state", "mention", "briefly", "following",
    "example", "examples", "illustrate", "using",
    "consider", "construct", "calculate", "show",
    "different", "various", "purpose"
}


# --------------------------------------------------
# AI MODEL LOADING
# --------------------------------------------------

def get_model():

    global _model

    with _model_lock:

        if _model is None:

            print("[ExamScope AI] Loading semantic model...")

            try:

                _model = SentenceTransformer(
                    MODEL_NAME,
                    device=DEVICE,
                    local_files_only=True
                )

            except (OSError, ValueError):

                _model = SentenceTransformer(
                    MODEL_NAME,
                    device=DEVICE
                )

            print("[ExamScope AI] Semantic model ready.")

    return _model


# --------------------------------------------------
# TEXT NORMALIZATION
# --------------------------------------------------

def normalize_text(text):

    text = unicodedata.normalize(
        "NFKC",
        str(text or "")
    )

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

    text = text.casefold()

    text = re.sub(r"\s+", " ", text)

    return text.strip()


# --------------------------------------------------
# NLP KEYWORD NORMALIZATION
# --------------------------------------------------

@lru_cache(maxsize=8192)
def normalize_keyword(word):

    if len(word) <= 3 or any(
        char.isdigit() for char in word
    ):
        return word

    return stemmer.stem(word)


@lru_cache(maxsize=CACHE_SIZE)
def tokenize(text):

    text = normalize_text(text)

    # Normalize technical abbreviations.
    # Examples: LL(1), LL (1), CLR(1)

    text = re.sub(
        r"\b([a-z]{1,8})\s*\(\s*(\d+)\s*\)",
        r"\1\2",
        text
    )

    words = re.findall(
        r"[a-z0-9]+",
        text
    )

    tokens = {
        normalize_keyword(word)
        for word in words
        if word not in STOP_WORDS
        and len(word) > 1
    }

    return frozenset(tokens)


# --------------------------------------------------
# EMBEDDING GENERATION
# --------------------------------------------------

@lru_cache(maxsize=CACHE_SIZE)
def cached_embedding(text):

    model = get_model()

    with _model_lock:

        embedding = model.encode(
            text,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False
        )

    embedding = np.asarray(
        embedding,
        dtype=np.float32
    )

    embedding.setflags(write=False)

    return embedding


def encode_text(text):

    return cached_embedding(
        normalize_text(text)
    )


def encode_batch(texts):

    normalized = [
        normalize_text(text)
        for text in texts
    ]

    if not normalized:

        return np.empty(
            (0, 384),
            dtype=np.float32
        )

    model = get_model()

    unique_texts = list(
        dict.fromkeys(normalized)
    )

    with _model_lock:

        embeddings = model.encode(
            unique_texts,
            batch_size=BATCH_SIZE,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False
        )

    embedding_map = dict(
        zip(unique_texts, embeddings)
    )

    return np.asarray(
        [
            embedding_map[text]
            for text in normalized
        ],
        dtype=np.float32
    )


# --------------------------------------------------
# SEMANTIC SIMILARITY
# --------------------------------------------------

def semantic_similarity(text1, text2):

    if not normalize_text(text1):
        return 0.0

    if not normalize_text(text2):
        return 0.0

    embedding1 = encode_text(text1)
    embedding2 = encode_text(text2)

    score = np.dot(
        embedding1,
        embedding2
    )

    return float(
        np.clip(score, 0.0, 1.0)
    )


# --------------------------------------------------
# NLP KEYWORD SIMILARITY
# --------------------------------------------------

def keyword_similarity(text1, text2):

    words1 = tokenize(text1)
    words2 = tokenize(text2)

    if not words1 or not words2:
        return 0.0

    common = words1.intersection(words2)
    union = words1.union(words2)

    return len(common) / len(union)


def topic_keyword_coverage(question, topic):

    question_words = tokenize(question)
    topic_words = tokenize(topic)

    if not topic_words:
        return 0.0

    common = question_words.intersection(
        topic_words
    )

    return len(common) / len(topic_words)


# --------------------------------------------------
# HYBRID SIMILARITY
# --------------------------------------------------

def hybrid_similarity(text1, text2):

    semantic_score = semantic_similarity(
        text1,
        text2
    )

    keyword_score = keyword_similarity(
        text1,
        text2
    )

    final_score = (
        semantic_score * SEMANTIC_WEIGHT
        + keyword_score * KEYWORD_WEIGHT
    )

    return round(final_score, 4)


# --------------------------------------------------
# QUESTION TO TOPIC MATCHING
# --------------------------------------------------

def match_topics(question, topics, top_k=3):

    if not topics or not normalize_text(question):
        return []

    question_embedding = encode_text(question)

    topic_embeddings = encode_batch(topics)

    semantic_scores = np.clip(
        topic_embeddings @ question_embedding,
        0.0,
        1.0
    )

    matches = []

    for index, topic in enumerate(topics):

        semantic_score = float(
            semantic_scores[index]
        )

        keyword_score = topic_keyword_coverage(
            question,
            topic
        )

        final_score = (
            semantic_score * SEMANTIC_WEIGHT
            + keyword_score * KEYWORD_WEIGHT
        )

        matches.append({
            "topic": topic,
            "semantic_score": round(
                semantic_score, 4
            ),
            "keyword_score": round(
                keyword_score, 4
            ),
            "score": round(final_score, 4)
        })

    matches.sort(
        key=lambda item: item["score"],
        reverse=True
    )

    return matches[:top_k]


# --------------------------------------------------
# BATCH SIMILARITY MATRIX
# --------------------------------------------------

def similarity_matrix(texts1, texts2):

    if not texts1 or not texts2:

        return np.zeros(
            (len(texts1), len(texts2)),
            dtype=np.float32
        )

    embeddings1 = encode_batch(texts1)
    embeddings2 = encode_batch(texts2)

    scores = embeddings1 @ embeddings2.T

    return np.clip(
        scores,
        0.0,
        1.0
    )


# --------------------------------------------------
# ENGINE STATUS
# --------------------------------------------------

def get_engine_status():

    return {
        "model": MODEL_NAME,
        "device": DEVICE,
        "loaded": _model is not None,
        "semantic_weight": SEMANTIC_WEIGHT,
        "keyword_weight": KEYWORD_WEIGHT,
        "nlp_stemming": True,
        "cache": cached_embedding.cache_info()._asdict()
    }


# --------------------------------------------------
# CACHE MANAGEMENT
# --------------------------------------------------

def clear_cache():

    cached_embedding.cache_clear()
    normalize_keyword.cache_clear()
    tokenize.cache_clear()
