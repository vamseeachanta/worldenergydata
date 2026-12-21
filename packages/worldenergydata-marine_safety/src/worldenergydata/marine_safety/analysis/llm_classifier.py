# ABOUTME: LLM-based incident classification system using transformer models
# ABOUTME: Provides zero-shot classification, batch processing, and hatch maloperation detection

import logging
import re
import warnings
from typing import Any, Dict, List, Optional

# Suppress transformers warnings
warnings.filterwarnings("ignore", category=UserWarning, module="transformers")

logger = logging.getLogger(__name__)


class LLMIncidentClassifier:
    """
    LLM-based classifier for marine incident classification.

    Uses zero-shot classification with transformer models to identify
    incident types, with specialized detection for hatch/opening maloperation.

    Features:
    - Zero-shot classification with confidence scores
    - Batch processing for efficiency
    - Specialized hatch maloperation detection
    - Model caching to avoid reloading
    - GPU support (optional)

    Examples:
        >>> classifier = LLMIncidentClassifier()
        >>> result = classifier.classify_incident(
        ...     "Hatch cover not properly secured",
        ...     ["hatch maloperation", "other"]
        ... )
        >>> sorted(result)
        ['all_scores', 'confidence', 'label']

        >>> hatch_result = classifier.detect_hatch_maloperation(
        ...     "Engine room access hatch left open"
        ... )
        >>> print(hatch_result['is_hatch_incident'])
        True
    """

    # Hatch detection asks the model two separate yes/no questions about a text.
    # Competing labels do not work here: near-synonyms such as "hatch not closed"
    # and "opening not secured" split the score of a clear hatch case, so no
    # single label is decisive.
    HATCH_HYPOTHESES = {
        "topic": "This text is about a hatch, door, cover or opening.",
        "condition": (
            "This incident involved a hatch, door or cover that was not "
            "closed or secured."
        ),
    }
    # Both answers must be at least as likely true as false.
    HATCH_DECISION_SCORE = 0.5

    # Keywords for phrase extraction
    INCIDENT_KEYWORDS = [
        "hatch",
        "opening",
        "door",
        "cover",
        "access",
        "secure",
        "close",
        "seal",
        "watertight",
        "fastened",
        "malfunction",
        "failure",
        "unsealed",
        "ajar",
        "open",
        "breach",
        "leak",
        "water",
        "ingress",
    ]

    def __init__(
        self,
        model_name: str = "facebook/bart-large-mnli",
        use_gpu: bool = False,
        confidence_threshold: float = 0.7,
    ):
        """
        Initialize LLM classifier with specified model.

        Args:
            model_name: HuggingFace model name for zero-shot classification
                       Default: 'facebook/bart-large-mnli'
            use_gpu: Whether to use GPU acceleration (requires CUDA)
            confidence_threshold: Minimum score for ``classify_incident`` and
                ``classify_batch`` to return a label (0-1). Hatch detection
                uses ``HATCH_DECISION_SCORE`` instead.

        Raises:
            RuntimeError: If model loading fails
        """
        self.model_name = model_name
        self.use_gpu = use_gpu
        self.confidence_threshold = confidence_threshold

        logger.info(f"Initializing LLM classifier with model: {model_name}")
        logger.info(
            f"GPU enabled: {use_gpu}, Confidence threshold: {confidence_threshold}"
        )

        try:
            from transformers import pipeline

            device = 0 if use_gpu else -1  # 0 for GPU, -1 for CPU

            self.classifier = pipeline(
                "zero-shot-classification", model=model_name, device=device
            )

            logger.info("Model loaded successfully")

        except ImportError as e:
            raise RuntimeError(
                "Failed to load transformers library. "
                "Install with: pip install transformers torch"
            ) from e
        except Exception as e:
            raise RuntimeError(f"Failed to load model '{model_name}': {str(e)}") from e

    def classify_incident(
        self, text: str, candidate_labels: List[str], multi_label: bool = False
    ) -> Dict[str, Any]:
        """
        Classify single incident text with confidence scores.

        Args:
            text: Incident description text to classify
            candidate_labels: List of possible classification labels
            multi_label: Whether to allow multiple labels (default: False)

        Returns:
            Dictionary containing:
            - label: Predicted label (or None if below threshold/invalid input)
            - confidence: Confidence score (0-1)
            - all_scores: Dictionary of all labels with their scores

        Examples:
            >>> classifier = LLMIncidentClassifier()
            >>> result = classifier.classify_incident(
            ...     "Hatch not closed properly",
            ...     ["hatch maloperation", "collision", "fire"]
            ... )
            >>> result['label']
            'hatch maloperation'
        """
        # Handle edge cases
        if text is None or not isinstance(text, str):
            logger.warning("Invalid input: text is None or not a string")
            return {"label": None, "confidence": 0.0, "all_scores": {}}

        # Handle empty or whitespace-only text
        if not text.strip():
            logger.warning("Empty or whitespace-only text provided")
            return {"label": None, "confidence": 0.0, "all_scores": {}}

        try:
            # Run classification
            result = self.classifier(
                text, candidate_labels=candidate_labels, multi_label=multi_label
            )

            # Extract top prediction
            top_label = result["labels"][0]
            top_score = result["scores"][0]

            # Create score dictionary
            all_scores = {
                label: score for label, score in zip(result["labels"], result["scores"])
            }

            # Check confidence threshold
            final_label = top_label if top_score >= self.confidence_threshold else None

            return {
                "label": final_label,
                "confidence": float(top_score),
                "all_scores": all_scores,
            }

        except Exception as e:
            logger.error(f"Classification error: {str(e)}")
            return {"label": None, "confidence": 0.0, "all_scores": {}, "error": str(e)}

    def classify_batch(
        self,
        texts: List[str],
        candidate_labels: Optional[List[str]] = None,
        confidence_threshold: Optional[float] = None,
        multi_label: bool = False,
    ) -> List[Dict[str, Any]]:
        """
        Batch classify multiple incidents for efficiency.

        Args:
            texts: List of incident description texts
            candidate_labels: List of possible classification labels. When
                omitted, each text gets the result of ``classify`` (hatch
                maloperation or other) and the next two arguments are unused.
            confidence_threshold: Override default confidence threshold
            multi_label: Whether to allow multiple labels per text

        Returns:
            List of classification results (same format as classify_incident)

        Examples:
            >>> classifier = LLMIncidentClassifier()
            >>> texts = [
            ...     "Hatch not closed",
            ...     "Collision with pier",
            ...     "Engine room door unsealed"
            ... ]
            >>> results = classifier.classify_batch(
            ...     texts,
            ...     ["hatch maloperation", "collision", "other"]
            ... )
            >>> len(results)
            3
        """
        if not texts:
            return []

        if candidate_labels is None:
            return [
                self._basic_result(result)
                for result in self.detect_hatch_maloperation_batch(texts)
            ]

        threshold = (
            confidence_threshold
            if confidence_threshold is not None
            else self.confidence_threshold
        )

        try:
            # Use pipeline's batch processing
            batch_results = self.classifier(
                texts, candidate_labels=candidate_labels, multi_label=multi_label
            )

            # Process results
            processed_results = []
            for result in batch_results:
                top_label = result["labels"][0]
                top_score = result["scores"][0]

                all_scores = {
                    label: score
                    for label, score in zip(result["labels"], result["scores"])
                }

                final_label = top_label if top_score >= threshold else None

                processed_results.append(
                    {
                        "label": final_label,
                        "confidence": float(top_score),
                        "all_scores": all_scores,
                    }
                )

            return processed_results

        except Exception as e:
            logger.error(f"Batch classification error: {str(e)}")
            # Return error results for each text
            return [
                {"label": None, "confidence": 0.0, "all_scores": {}, "error": str(e)}
                for _ in texts
            ]

    def detect_hatch_maloperation(self, text: str) -> Dict[str, Any]:
        """
        Specialized method for hatch/opening maloperation detection.

        Combines zero-shot classification with phrase extraction to
        detect and explain hatch-related incidents.

        Args:
            text: Incident description text

        Returns:
            Dictionary containing:
            - is_hatch_incident: Boolean indicating if this is a hatch incident
            - confidence: Confidence in that decision (0-1)
            - matched_phrases: List of relevant phrases found in text
            - reasoning: Explanation of the classification
            - classification: The "topic" and "condition" scores

        Examples:
            >>> classifier = LLMIncidentClassifier()
            >>> result = classifier.detect_hatch_maloperation(
            ...     "Engine room access hatch found open during inspection"
            ... )
            >>> result['is_hatch_incident']
            True
            >>> 'hatch' in result['matched_phrases'][0].lower()
            True
        """
        return self.detect_hatch_maloperation_batch([text])[0]

    def detect_hatch_maloperation_batch(
        self, texts: List[Optional[str]]
    ) -> List[Dict[str, Any]]:
        """Detect hatch maloperation in several texts with one model call.

        Each text is scored against ``HATCH_HYPOTHESES`` independently. The
        hatch score is the lower of the two answers, and a text is a hatch
        incident when that score reaches ``HATCH_DECISION_SCORE``.
        ``confidence`` is the confidence in the decision made: the hatch score
        for an incident, one minus the hatch score otherwise.

        Returns:
            One ``detect_hatch_maloperation`` result per text, in order. Empty
            or non-text input and model errors give a negative result with
            zero confidence.
        """
        valid = [
            index
            for index, text in enumerate(texts)
            if isinstance(text, str) and text.strip()
        ]
        results = [
            self._undecided_hatch_result("Invalid or empty input text") for _ in texts
        ]
        if not valid:
            return results

        hypotheses = list(self.HATCH_HYPOTHESES.values())
        try:
            outputs = self.classifier(
                [texts[index] for index in valid],
                candidate_labels=hypotheses,
                hypothesis_template="{}",
                multi_label=True,
            )
        except Exception as e:
            logger.error(f"Hatch detection error: {str(e)}")
            for index in valid:
                results[index] = self._undecided_hatch_result(
                    f"Classification error: {e}"
                )
                results[index]["classification"] = {"error": str(e)}
            return results

        for index, output in zip(valid, outputs):
            by_hypothesis = dict(zip(output["labels"], output["scores"]))
            scores = {
                name: float(by_hypothesis[hypothesis])
                for name, hypothesis in self.HATCH_HYPOTHESES.items()
            }
            results[index] = self._hatch_result(texts[index], scores)
        return results

    @staticmethod
    def _undecided_hatch_result(reasoning: str) -> Dict[str, Any]:
        return {
            "is_hatch_incident": False,
            "confidence": 0.0,
            "matched_phrases": [],
            "reasoning": reasoning,
            "classification": {},
        }

    def _hatch_result(self, text: str, scores: Dict[str, float]) -> Dict[str, Any]:
        """Turn the two answers for one text into a decision with its reason."""
        hatch_score = min(scores.values())
        is_hatch_incident = hatch_score >= self.HATCH_DECISION_SCORE
        matched_phrases = self.extract_incident_phrases(text)
        detail = (
            f"about a hatch, door, cover or opening: {scores['topic']:.1%}; "
            f"not closed or secured: {scores['condition']:.1%}"
        )
        if is_hatch_incident:
            reasoning = (
                f"Hatch incident ({detail}). Found {len(matched_phrases)} "
                "relevant phrases in the incident description."
            )
        else:
            reasoning = (
                f"Not identified as hatch incident ({detail}; both must reach "
                f"{self.HATCH_DECISION_SCORE:.0%})."
            )
        return {
            "is_hatch_incident": is_hatch_incident,
            "confidence": hatch_score if is_hatch_incident else 1.0 - hatch_score,
            "matched_phrases": matched_phrases,
            "reasoning": reasoning,
            "classification": scores,
        }

    def extract_incident_phrases(self, text: str) -> List[str]:
        """
        Extract relevant phrases from incident description.

        Identifies sentences or phrases that contain incident-related keywords.

        Args:
            text: Incident description text

        Returns:
            List of extracted phrases containing incident keywords

        Examples:
            >>> classifier = LLMIncidentClassifier()
            >>> text = "The hatch was not secured. Weather was good. Door malfunction occurred."
            >>> phrases = classifier.extract_incident_phrases(text)
            >>> len(phrases) >= 2
            True
        """
        if not text or not isinstance(text, str):
            return []

        # Split into sentences
        sentences = re.split(r"[.!?]+", text)

        matched_phrases = []

        for sentence in sentences:
            sentence = sentence.strip()
            if not sentence:
                continue

            # Check if sentence contains any incident keywords
            sentence_lower = sentence.lower()
            if any(keyword in sentence_lower for keyword in self.INCIDENT_KEYWORDS):
                matched_phrases.append(sentence)

        return matched_phrases

    def classify(self, text: str) -> Dict[str, Any]:
        """
        Convenience method for basic hatch maloperation classification.

        This is the primary interface used by existing tests.

        Args:
            text: Incident description text

        Returns:
            Dictionary with 'label' and 'confidence' keys
        """
        return self._basic_result(self.detect_hatch_maloperation(text))

    @staticmethod
    def _basic_result(result: Dict[str, Any]) -> Dict[str, Any]:
        label = "hatch_maloperation" if result["is_hatch_incident"] else "other"
        return {"label": label, "confidence": result["confidence"]}


# Backwards compatibility aliases
def create_classifier(
    model_name: str = "facebook/bart-large-mnli", use_gpu: bool = False
) -> LLMIncidentClassifier:
    """
    Factory function to create classifier instance.

    Args:
        model_name: HuggingFace model name
        use_gpu: Whether to use GPU

    Returns:
        Initialized LLMIncidentClassifier instance
    """
    return LLMIncidentClassifier(model_name=model_name, use_gpu=use_gpu)
