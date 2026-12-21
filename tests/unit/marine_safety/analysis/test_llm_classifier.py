# ABOUTME: Tests for the zero-shot incident classifier
# ABOUTME: Decision logic with a stand-in model, and detection quality with the real one

import concurrent.futures
import sys
from types import SimpleNamespace

import pytest

from worldenergydata.marine_safety.analysis.llm_classifier import (
    LLMIncidentClassifier,
    create_classifier,
)

TOPIC = LLMIncidentClassifier.HATCH_HYPOTHESES["topic"]
CONDITION = LLMIncidentClassifier.HATCH_HYPOTHESES["condition"]


class StandInModel:
    """Answers like the transformers zero-shot pipeline, from a fixed table."""

    def __init__(self, table=None, error=None):
        self.table = table or {}
        self.error = error
        self.calls = []

    def __call__(self, texts, candidate_labels, **options):
        self.calls.append((texts, candidate_labels, options))
        if self.error:
            raise self.error
        single = isinstance(texts, str)
        outputs = []
        for text in [texts] if single else texts:
            scores = self.table[text]
            # The real pipeline returns labels sorted by falling score.
            ranked = sorted(candidate_labels, key=scores.get, reverse=True)
            outputs.append(
                {"labels": ranked, "scores": [scores[label] for label in ranked]}
            )
        return outputs[0] if single else outputs


@pytest.fixture
def build(monkeypatch):
    """Build a classifier around a stand-in model; transformers is not needed."""

    def _build(table=None, error=None, **options):
        model = StandInModel(table, error)
        made = []

        def pipeline(task, model=None, device=None):
            made.append({"task": task, "model": model, "device": device})
            return stand_in

        stand_in = model
        monkeypatch.setitem(
            sys.modules, "transformers", SimpleNamespace(pipeline=pipeline)
        )
        classifier = LLMIncidentClassifier(**options)
        classifier.made = made
        return classifier

    return _build


class TestInitialization:
    def test_loads_a_zero_shot_pipeline_on_the_cpu_by_default(self, build):
        classifier = build()
        assert classifier.made == [
            {
                "task": "zero-shot-classification",
                "model": "facebook/bart-large-mnli",
                "device": -1,
            }
        ]

    def test_custom_model_and_gpu(self, build, monkeypatch):
        assert build(model_name="other/model", use_gpu=True).made == [
            {"task": "zero-shot-classification", "model": "other/model", "device": 0}
        ]
        assert create_classifier("other/model").model_name == "other/model"

    def test_missing_transformers_is_explained(self, monkeypatch):
        monkeypatch.setitem(sys.modules, "transformers", None)
        with pytest.raises(RuntimeError, match="pip install transformers torch"):
            LLMIncidentClassifier()

    def test_failed_model_load_names_the_model(self, monkeypatch):
        def pipeline(*args, **kwargs):
            raise OSError("no such model")

        monkeypatch.setitem(
            sys.modules, "transformers", SimpleNamespace(pipeline=pipeline)
        )
        with pytest.raises(RuntimeError, match="'absent/model': no such model"):
            LLMIncidentClassifier(model_name="absent/model")


class TestHatchDecision:
    @pytest.mark.parametrize(
        "topic, condition, label, confidence",
        [
            (0.99, 0.90, "hatch_maloperation", 0.90),
            (0.80, 0.97, "hatch_maloperation", 0.80),
            (0.50, 0.50, "hatch_maloperation", 0.50),
            # Both answers are needed: a repaired hatch, then an open valve.
            (0.99, 0.49, "other", 0.51),
            (0.10, 0.98, "other", 0.90),
            (0.02, 0.01, "other", 0.99),
        ],
    )
    def test_lower_answer_decides(self, build, topic, condition, label, confidence):
        classifier = build({"text": {TOPIC: topic, CONDITION: condition}})
        result = classifier.classify("text")
        assert result["label"] == label
        assert result["confidence"] == pytest.approx(confidence)

    def test_details_explain_the_decision(self, build):
        text = "The hatch was open. Weather was good"
        classifier = build({text: {TOPIC: 0.95, CONDITION: 0.9}})
        result = classifier.detect_hatch_maloperation(text)
        assert result["is_hatch_incident"] is True
        assert result["classification"] == {"topic": 0.95, "condition": 0.9}
        assert result["matched_phrases"] == ["The hatch was open"]
        assert "95.0%" in result["reasoning"] and "90.0%" in result["reasoning"]

    def test_questions_are_scored_independently_in_one_call(self, build):
        """Competing labels would share one probability total; these must not."""
        table = {t: {TOPIC: 0.9, CONDITION: 0.9} for t in ("a", "b")}
        classifier = build(table)
        assert len(classifier.classify_batch(["a", "b"])) == 2
        [(texts, labels, options)] = classifier.classifier.calls
        assert texts == ["a", "b"]
        assert labels == [TOPIC, CONDITION]
        assert options == {"hypothesis_template": "{}", "multi_label": True}

    def test_batch_equals_single_calls_and_keeps_order(self, build):
        table = {
            "hatch": {TOPIC: 0.9, CONDITION: 0.8},
            "fire": {TOPIC: 0.1, CONDITION: 0.3},
        }
        classifier = build(table)
        texts = ["fire", "", "hatch", None, "fire"]
        batch = classifier.classify_batch(texts)
        assert batch == [classifier.classify(text) for text in texts]
        assert [r["label"] for r in batch] == [
            "other",
            "other",
            "hatch_maloperation",
            "other",
            "other",
        ]

    @pytest.mark.parametrize("text", ["", "   \t\n ", None, 5])
    def test_empty_or_non_text_is_undecided_without_a_model_call(self, build, text):
        classifier = build()
        assert classifier.classify(text) == {"label": "other", "confidence": 0.0}
        assert classifier.classifier.calls == []

    def test_empty_batch(self, build):
        assert build().classify_batch([]) == []

    def test_model_error_is_reported_with_zero_confidence(self, build):
        classifier = build(error=ValueError("out of memory"))
        result = classifier.detect_hatch_maloperation("hatch open")
        assert result["is_hatch_incident"] is False
        assert result["confidence"] == 0.0
        assert result["classification"] == {"error": "out of memory"}

    def test_concurrent_calls(self, build):
        classifier = build({"hatch": {TOPIC: 0.9, CONDITION: 0.8}})
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor:
            results = list(executor.map(classifier.classify, ["hatch"] * 10))
        assert results == [{"label": "hatch_maloperation", "confidence": 0.8}] * 10


class TestCallerLabels:
    LABELS = ["collision", "fire"]

    def test_threshold_withholds_a_weak_label(self, build):
        table = {"text": {"collision": 0.65, "fire": 0.35}}
        weak = build(table).classify_incident("text", self.LABELS)
        assert weak["label"] is None
        assert weak["confidence"] == 0.65
        assert weak["all_scores"] == table["text"]
        strong = build(table, confidence_threshold=0.6)
        assert strong.classify_incident("text", self.LABELS)["label"] == "collision"

    def test_batch_threshold_override(self, build):
        classifier = build({"text": {"collision": 0.65, "fire": 0.35}})
        assert classifier.classify_batch(["text"], self.LABELS)[0]["label"] is None
        [result] = classifier.classify_batch(
            ["text"], self.LABELS, confidence_threshold=0.6
        )
        assert result["label"] == "collision"

    def test_errors_are_reported_per_text(self, build):
        classifier = build(error=ValueError("bad input"))
        results = classifier.classify_batch(["a", "b"], self.LABELS)
        assert [r["error"] for r in results] == ["bad input"] * 2
        assert classifier.classify_incident("a", self.LABELS)["label"] is None


# Sentences below are written for these tests; they are not incident records.
HATCH_CASES = [
    "hatch cover not properly secured before departure from port",
    "engine room access opening left unsecured during heavy weather",
    "watertight door to engine room found open during inspection",
    "crew failed to close hatch covers properly before sailing",
    "access hatch to void space discovered unsealed",
    "manhole cover to ballast tank not properly secured",
    "hatch coaming damaged preventing proper closure",
    "quick-acting watertight door mechanism malfunction prevented closure",
    "cargo hold hatch cover dogs not properly engaged",
    "escape hatch from engine room found ajar during sea passage",
    "hatch not closed properly before departure",
    "crew failed to secure hatch covers",
    "hatch cover found open during inspection",
    "engine room access hatch found open",
    "watertight door to engine room not secured",
    "watertight door mechanism malfunction",
    "quick-acting watertight door failed to close",
    # Not used when the two questions were worded.
    "vessel sank after the forepeak hatch was left open",
    "side door was not locked and seawater entered the car deck",
    "weathertight door on the main deck had been tied back open",
    "the lid of the chain locker was not fastened before the tow",
    "booby hatch dogs were loose and the hold flooded",
    "a cargo hatch gasket leaked because the cover was not clamped down",
]
OTHER_CASES = [
    "collision with another vessel in restricted waters",
    "fire in engine room due to fuel line rupture",
    "grounding on uncharted reef in shallow water",
    "crew member fell overboard during deck operations",
    "rudder failure caused loss of steering control",
    "main engine breakdown in heavy seas",
    "anchor dragging in severe storm conditions",
    "cargo shift in rough weather",
    "flooding due to hull breach from container strike",
    "electrical power failure affecting navigation systems",
    "123456789",
    # Not used when the two questions were worded.
    "deckhand injured by a parted mooring line",
    "vessel struck the quay while berthing",
    "explosion in the pump room killed two crew",
    "ship listed after ballast water was pumped to the wrong tank",
    "fishing vessel capsized in breaking waves",
    "steering gear hydraulic leak left the ship adrift",
    "two vessels collided in fog",
    "helicopter made a hard landing on the platform",
    "crane boom failed while lifting pipe",
]


@pytest.mark.llm
class TestRealModel:
    """Detection by a real zero-shot model read from a local folder.

    Runs only with --with-llm and --llm-model-path (or WED_LLM_MODEL_PATH);
    nothing is downloaded (#2451). The sentences were checked with
    facebook/bart-large-mnli; another model may answer differently.
    """

    @pytest.fixture(scope="class")
    def classifier(self, llm_model_path):
        pytest.importorskip("transformers")
        try:
            import torch  # noqa: F401
        except (ImportError, OSError) as exc:
            pytest.skip(f"PyTorch cannot be imported: {exc}")
        return LLMIncidentClassifier(model_name=str(llm_model_path))

    def test_hatch_cases_are_found(self, classifier):
        results = classifier.classify_batch(HATCH_CASES)
        missed = [
            text
            for text, result in zip(HATCH_CASES, results)
            if result["label"] != "hatch_maloperation"
        ]
        assert missed == []

    def test_other_incidents_are_not_flagged(self, classifier):
        results = classifier.classify_batch(OTHER_CASES)
        flagged = [
            text
            for text, result in zip(OTHER_CASES, results)
            if result["label"] != "other"
        ]
        assert flagged == []

    def test_long_text_is_accepted(self, classifier):
        result = classifier.classify("The hatch was not closed properly. " * 500)
        assert result["label"] == "hatch_maloperation"

    def test_spanish_text(self, classifier):
        text = "La escotilla no estaba cerrada correctamente"
        assert classifier.classify(text)["label"] == "hatch_maloperation"
