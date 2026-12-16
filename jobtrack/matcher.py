"""Local TF-IDF matching for individual listings and ranked shortlists."""

from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from jobtrack.models import Application, MatchResult

_JOB_STOP_WORDS = frozenset(
    {
        "experience",
        "experienced",
        "looking",
        "required",
        "requirements",
        "skilled",
        "skills",
        "engineer",
        "developer",
        "candidate",
        "preferred",
        "ability",
        "able",
        "work",
        "working",
        "role",
        "team",
        "company",
        "join",
        "responsible",
        "responsibilities",
        "year",
        "years",
        "strong",
        "proven",
        "knowledge",
        "understanding",
    }
)

# The default tokenizer drops C++ and C# entirely. Capture the skill itself,
# consuming optional version numbers so that C++17 matches C++.
_TOKEN_PATTERN = r"(?u)(?<!\w)(c\+\+|[cf]#|\.net|\w{2,}|[cr])(?:\d+(?:\.\d+)*)?(?!\w)"


def _score_descriptions(
    cv_text: str, descriptions: list[str], top_n: int
) -> list[MatchResult]:
    """Fit one vocabulary for the whole batch so scores share the same IDF."""
    vectorizer = TfidfVectorizer(
        token_pattern=_TOKEN_PATTERN,
        stop_words=sorted(ENGLISH_STOP_WORDS | _JOB_STOP_WORDS),
    )
    # Whitespace, punctuation and stop words can leave an empty vocabulary.
    if not vectorizer.build_analyzer()(cv_text):
        return [MatchResult(score=0.0) for _ in descriptions]

    matrix = vectorizer.fit_transform([cv_text, *descriptions])
    cv, jobs = matrix[:1], matrix[1:]
    similarities = cosine_similarity(cv, jobs)[0]
    features = vectorizer.get_feature_names_out()
    cv_terms = set(cv.indices)
    results = []

    for row, similarity in zip(jobs, similarities):
        # Rank just the nonzero terms. Break ties alphabetically, independent
        # of the order in which the sparse matrix stores its columns.
        terms = sorted(zip(row.indices, row.data), key=lambda item: (-item[1], item[0]))
        strong, missing = [], []
        for index, _ in terms:
            keywords = strong if index in cv_terms else missing
            if len(keywords) < top_n:
                keywords.append(features[index])

        results.append(
            MatchResult(
                score=round(float(similarity) * 10, 1),
                strong_matches=strong,
                missing_keywords=missing,
            )
        )
    return results


def match_score(cv_text: str, job_description: str, top_n: int = 5) -> MatchResult:
    """Score a single posting from 0 to 10 and report shared and missing terms."""
    if not job_description.strip():
        return MatchResult(score=0.0)
    return _score_descriptions(cv_text, [job_description], top_n)[0]


def rank_jobs(
    cv_text: str, applications: list[Application]
) -> list[tuple[Application, MatchResult]]:
    """Skip blank descriptions and preserve input order for tied scores."""
    scorable = [app for app in applications if (app.job_description or "").strip()]
    if not cv_text.strip() or not scorable:
        return []

    scores = _score_descriptions(
        cv_text, [app.job_description for app in scorable], top_n=5
    )
    return sorted(zip(scorable, scores), key=lambda pair: pair[1].score, reverse=True)
