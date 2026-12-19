# ABOUTME: Hatch detection with the zero-shot classifier: model and patterns combined
# ABOUTME: Offline with a stand-in model; with a real model only for --with-llm and a model path

"""Hybrid hatch detection (classifier plus patterns) in ``HatchMaloperationAnalyzer``.

The 16 tests this file held before #2451 imported
``worldenergydata.marine_safety.analysis.hatch_maloperation_analyzer`` and called
``analyze(DataFrame)`` with ``model_name``, ``confidence_threshold`` and
``batch_size`` options. That module and those methods never existed, and an
unconditional module-level skip hid it. They were deleted. The tests below
check the analyzer the package does export.

The offline tests replace the transformers pipeline with a stand-in that returns
fixed scores, so they run on every pull request. ``TestRealModel`` loads a model
from a local path. It runs only with ``--with-llm`` and ``--llm-model-path`` (or
``WED_LLM_MODEL_PATH``), never downloads, and checks the shape of each result,
not its quality.
"""

import sys
from types import SimpleNamespace

import pytest

from worldenergydata.marine_safety.analysis import HatchMaloperationAnalyzer
from worldenergydata.marine_safety.analysis.incidents import hatch_detection
from worldenergydata.marine_safety.analysis.llm_classifier import (
    LLMIncidentClassifier,
)

TOPIC = LLMIncidentClassifier.HATCH_HYPOTHESES["topic"]
CONDITION = LLMIncidentClassifier.HATCH_HYPOTHESES["condition"]

# Sentences written for these tests; they are not incident records.
HATCH_TEXT = "engine room access hatch left unsecured"
OTHER_TEXT = "crew member fell overboard during deck operations"


class StandInPipeline:
    """Answers like the zero-shot pipeline, from (topic, condition) per text."""

    def __init__(self, scores=None, error=None):
        self.scores = scores or {}
        self.error = error

    def __call__(self, texts, candidate_labels, **options):
        if self.error:
            raise self.error
        outputs = []
        for text in texts:
            topic, condition = self.scores[text]
            by_label = {TOPIC: topic, CONDITION: condition}
            ranked = sorted(candidate_labels, key=by_label.get, reverse=True)
            outputs.append(
                {"labels": ranked, "scores": [by_label[label] for label in ranked]}
            )
        return outputs


@pytest.fixture
def analyzer_with(monkeypatch):
    """Build an analyzer whose classifier uses a stand-in pipeline."""

    def _build(scores=None, error=None, load_error=None, **options):
        def pipeline(task, model=None, device=None):
            if load_error:
                raise load_error
            return StandInPipeline(scores, error)

        monkeypatch.setitem(
            sys.modules, "transformers", SimpleNamespace(pipeline=pipeline)
        )
        monkeypatch.setattr(hatch_detection, "LLM_AVAILABLE", True)
        return HatchMaloperationAnalyzer(use_llm=True, **options)

    return _build


def _detect(analyzer, text):
    return analyzer.is_hatch_maloperation_incident(
        {"description": text}, return_details=True
    )


class TestHybridDetection:
    def test_patterns_match_the_hatch_sentence_and_not_the_other(self):
        regex_only = HatchMaloperationAnalyzer(use_llm=False)

        assert _detect(regex_only, HATCH_TEXT)["regex_matched"] is True
        assert _detect(regex_only, OTHER_TEXT)["regex_matched"] is False

    def test_confident_model_and_patterns_agree(self, analyzer_with):
        analyzer = analyzer_with({HATCH_TEXT: (0.9, 0.8)})

        result = _detect(analyzer, HATCH_TEXT)

        assert result["is_hatch_incident"] is True
        assert result["detection_method"] == "hybrid"
        # The hatch score is the lower of the two answers.
        assert result["llm_confidence"] == pytest.approx(0.8)

    def test_confident_model_overrules_the_patterns(self, analyzer_with):
        analyzer = analyzer_with({HATCH_TEXT: (0.1, 0.9)})

        result = _detect(analyzer, HATCH_TEXT)

        assert result["is_hatch_incident"] is False
        assert result["detection_method"] == "llm"
        assert result["regex_matched"] is True
        assert result["llm_confidence"] == pytest.approx(0.9)

    def test_unsure_model_falls_back_to_the_patterns(self, analyzer_with):
        # Hatch score 0.6: a hatch incident, but with confidence 0.6 < 0.7.
        analyzer = analyzer_with({HATCH_TEXT: (0.6, 0.6), OTHER_TEXT: (0.6, 0.6)})

        assert _detect(analyzer, HATCH_TEXT)["detection_method"] == "regex"
        assert _detect(analyzer, HATCH_TEXT)["is_hatch_incident"] is True
        assert _detect(analyzer, OTHER_TEXT)["is_hatch_incident"] is False

    def test_without_fallback_the_unsure_model_decides(self, analyzer_with):
        analyzer = analyzer_with({OTHER_TEXT: (0.6, 0.6)}, fallback_to_regex=False)

        result = _detect(analyzer, OTHER_TEXT)

        assert result["detection_method"] == "llm"
        assert result["is_hatch_incident"] is True
        assert result["regex_matched"] is False

    def test_model_error_falls_back_to_the_patterns(self, analyzer_with):
        analyzer = analyzer_with(error=RuntimeError("out of memory"))

        result = _detect(analyzer, HATCH_TEXT)

        assert result["detection_method"] == "regex"
        assert result["is_hatch_incident"] is True
        assert result["llm_confidence"] == 0.0

    def test_model_that_fails_to_load_leaves_patterns_only(self, analyzer_with):
        analyzer = analyzer_with(load_error=OSError("no model files"))

        assert analyzer.use_llm is False
        assert analyzer.llm_classifier is None
        assert _detect(analyzer, HATCH_TEXT)["detection_method"] == "regex"

    def test_empty_description_is_not_analysed(self, analyzer_with):
        analyzer = analyzer_with({})

        result = _detect(analyzer, "")

        assert result["is_hatch_incident"] is False
        assert result["detection_method"] == "none"
        assert analyzer.get_detection_statistics()["total_analyzed"] == 0

    def test_statistics_count_each_method(self, analyzer_with):
        analyzer = analyzer_with({HATCH_TEXT: (0.9, 0.8), OTHER_TEXT: (0.6, 0.6)})
        _detect(analyzer, HATCH_TEXT)  # hybrid
        _detect(analyzer, OTHER_TEXT)  # unsure model, no pattern: regex, negative

        stats = analyzer.get_detection_statistics()

        assert stats["total_analyzed"] == 2
        assert stats["hybrid_detections"] == 1
        assert stats["llm_detections"] == 0
        assert stats["regex_detections"] == 0
        assert stats["detection_mode"]["llm_enabled"] is True


@pytest.mark.llm
class TestRealModel:
    """The analyzer with a real zero-shot model read from a local path."""

    @pytest.fixture(scope="class")
    def analyzer(self, llm_model_path):
        pytest.importorskip("transformers")
        try:
            import torch  # noqa: F401
        except (ImportError, OSError) as exc:
            pytest.skip(f"PyTorch cannot be imported: {exc}")
        analyzer = HatchMaloperationAnalyzer(
            use_llm=True, llm_model_name=str(llm_model_path)
        )
        if analyzer.llm_classifier is None:
            pytest.fail(f"No zero-shot model could be loaded from {llm_model_path}")
        return analyzer

    @pytest.mark.parametrize("text", [HATCH_TEXT, OTHER_TEXT])
    def test_each_result_is_complete(self, analyzer, text):
        result = _detect(analyzer, text)

        assert isinstance(result["is_hatch_incident"], bool)
        assert result["detection_method"] in {"llm", "hybrid", "regex"}
        assert 0.0 <= result["llm_confidence"] <= 1.0
        assert isinstance(result["llm_reasoning"], str) and result["llm_reasoning"]
