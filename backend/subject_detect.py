"""
Subject detection: classify STEM document content using Claude.
Returns a subject label used to tune the summarization prompt.
"""

import json
import anthropic

KNOWN_SUBJECTS = [
    "Abstract Algebra",
    "Linear Algebra",
    "Real Analysis",
    "Complex Analysis",
    "Topology",
    "Differential Geometry",
    "Number Theory",
    "Combinatorics",
    "Probability & Statistics",
    "Calculus / Multivariable Calculus",
    "Differential Equations (ODEs/PDEs)",
    "Numerical Methods",
    "Algorithms & Data Structures",
    "Theory of Computation",
    "Operating Systems",
    "Computer Networks",
    "Database Systems",
    "Computer Architecture",
    "Machine Learning",
    "Deep Learning",
    "Physics — Classical Mechanics",
    "Physics — Electromagnetism",
    "Physics — Quantum Mechanics",
    "Physics — Statistical Mechanics",
    "Physics — General",
    "Chemistry",
    "Other STEM",
]

# Subject-specific tuning notes injected into the summarization prompt
SUBJECT_NOTES: dict[str, str] = {
    "Abstract Algebra": (
        "Emphasize ring/group/field structure, normal subgroups, ideals, "
        "homomorphisms, quotient structures, and the isomorphism theorems. "
        "For each theorem, state which algebraic structure it applies to."
    ),
    "Linear Algebra": (
        "Emphasize vector spaces, bases, linear maps, rank-nullity, "
        "eigenvalues/eigenvectors, inner products, and matrix decompositions "
        "(LU, QR, SVD, spectral). Provide geometric intuition."
    ),
    "Real Analysis": (
        "Emphasize epsilon-delta definitions, limit theorems, continuity, "
        "differentiability, Riemann/Lebesgue integration, and uniform convergence. "
        "The logical structure of proofs is as important as the results."
    ),
    "Complex Analysis": (
        "Emphasize holomorphicity (Cauchy-Riemann), contour integration, "
        "residue theorem, Laurent series, and conformal mappings."
    ),
    "Topology": (
        "Emphasize open/closed sets, continuity in terms of preimages, "
        "compactness, connectedness, and the interplay between metric and abstract topology."
    ),
    "Probability & Statistics": (
        "Emphasize probability spaces, distributions, expectation/variance, "
        "conditioning, convergence theorems (LLN, CLT), and hypothesis testing."
    ),
    "Algorithms & Data Structures": (
        "Emphasize time/space complexity (big-O, Θ, Ω), correctness proofs "
        "or loop invariants, and the key algorithmic technique used "
        "(divide-and-conquer, DP, greedy, graph traversal, etc.)."
    ),
    "Theory of Computation": (
        "Emphasize automata, formal languages, Turing machines, decidability, "
        "and complexity classes (P, NP, NP-completeness reductions)."
    ),
    "Machine Learning": (
        "Emphasize the loss function, optimization method, model assumptions, "
        "bias-variance tradeoff, and generalization bounds."
    ),
    "Physics — Quantum Mechanics": (
        "Emphasize the Hilbert space formalism, Dirac notation, operators, "
        "eigenvalue problems, and time evolution. Flag differences from classical intuition."
    ),
    "Differential Equations (ODEs/PDEs)": (
        "Emphasize solution methods (separation, integrating factor, eigenfunction expansion), "
        "existence/uniqueness theorems, and qualitative behavior (phase portraits, stability)."
    ),
}


def detect_subject(text_preview: str, client: anthropic.Anthropic) -> dict:
    """
    Ask Claude to classify the subject from a document preview.
    Returns {"subject": str, "confidence": str, "reasoning": str}.
    """
    subjects_list = "\n".join(f"- {s}" for s in KNOWN_SUBJECTS)

    response = client.messages.create(
        model="claude-opus-4-7",
        max_tokens=512,
        thinking={"type": "adaptive"},
        system=(
            "You are a subject classifier for academic STEM documents. "
            "Respond only with valid JSON."
        ),
        messages=[{
            "role": "user",
            "content": (
                f"Identify the primary academic subject of the following lecture notes/textbook excerpt.\n\n"
                f"Choose the single best match from this list:\n{subjects_list}\n\n"
                f"Respond with JSON in this exact format:\n"
                f'{{"subject": "<chosen subject>", "confidence": "high|medium|low", '
                f'"reasoning": "<one sentence>"}}\n\n'
                f"Document excerpt:\n\n{text_preview}"
            ),
        }],
    )

    raw = next(
        (b.text for b in response.content if b.type == "text"), "{}"
    )

    try:
        result = json.loads(raw.strip())
    except json.JSONDecodeError:
        # Fallback: extract subject from raw text
        result = {"subject": "Other STEM", "confidence": "low", "reasoning": raw[:200]}

    # Validate subject
    if result.get("subject") not in KNOWN_SUBJECTS:
        result["subject"] = "Other STEM"

    return result


def get_subject_note(subject: str) -> str:
    """Return subject-specific guidance to inject into the summarization prompt."""
    return SUBJECT_NOTES.get(subject, "")
