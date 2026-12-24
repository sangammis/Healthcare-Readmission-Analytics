"""Check required feature keys independently for each prediction row."""
from types import SimpleNamespace

import numpy as np
import pytest

from app import prediction


class RecordingPipeline:
    named_steps = {
        "preprocessor": SimpleNamespace(
            transformers_=[("numeric", None, ["count"])]
        )
    }

    def predict_proba(self, frame):
        self.frame = frame.copy()
        return np.tile([0.3, 0.7], (len(frame), 1))


@pytest.fixture
def pipeline(monkeypatch):
    model = RecordingPipeline()
    artifact = {
        "pipeline": model,
        "feature_columns": ["count", "group"],
        "model_name": "test",
        "threshold": 0.5,
    }
    monkeypatch.setattr(prediction, "_load_model_artifact", lambda: artifact)
    return model


@pytest.mark.parametrize("missing_row", [0, 1])
def test_missing_key_in_one_row_is_rejected(pipeline, missing_row):
    records = [{"count": 1, "group": "A"}, {"count": 2, "group": "B"}]
    del records[missing_row]["group"]
    with pytest.raises(ValueError, match=f"record {missing_row}.*group"):
        prediction.predict_batch(records)
    assert not hasattr(pipeline, "frame")


def test_explicit_null_is_still_allowed(pipeline):
    result = prediction.predict_batch([
        {"count": None, "group": "A"},
        {"count": 2, "group": None},
    ])
    assert len(result["predictions"]) == 2
    assert pipeline.frame["count"].isna().iloc[0]
    assert pipeline.frame["group"].isna().iloc[1]
