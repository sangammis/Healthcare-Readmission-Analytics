"""Regression tests for SHAP explainer selection and permutation budgets."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pandas as pd
import pytest

from src import explain_model as module


class FallbackEstimator:
    def predict(self, values):
        return values.sum(axis=1)


class TreeEstimator(FallbackEstimator):
    feature_importances_ = True


class LinearEstimator(FallbackEstimator):
    coef_ = True


def setup_explanation(monkeypatch, tmp_path, feature_count, estimator):
    names = [f"f{i}" for i in range(feature_count)]
    frame = pd.DataFrame(
        {name: [0.0, 1.0] for name in names}
    )
    frame["readmitted"] = ["NO", "<30"]
    input_path = tmp_path / "input.csv"
    frame.to_csv(input_path, index=False)

    preprocessor = SimpleNamespace(
        transform=lambda data: data.loc[:, names].to_numpy(dtype=float),
        get_feature_names_out=lambda: names,
    )
    pipeline = SimpleNamespace(
        named_steps={"model": estimator, "preprocessor": preprocessor}
    )
    monkeypatch.setattr(module.joblib, "load", lambda _: {"pipeline": pipeline})
    return input_path


@pytest.mark.parametrize("feature_count", [99, 100, 150])
def test_permutation_budget_covers_all_varying_features(
    monkeypatch, tmp_path, feature_count
):
    estimator = FallbackEstimator()
    input_path = setup_explanation(monkeypatch, tmp_path, feature_count, estimator)

    def explain(sample, *, max_evals):
        # Both background rows are used, so every feature varies for each row.
        varying = np.count_nonzero(np.ptp(background, axis=0))
        assert varying == feature_count
        assert max_evals == 2 * feature_count + 1
        return SimpleNamespace(values=np.zeros_like(sample))

    background = np.array([[0.0] * feature_count, [1.0] * feature_count])
    explainer = Mock(side_effect=explain)
    factory = Mock(return_value=explainer)
    monkeypatch.setattr(module.shap, "Explainer", factory)

    report = module.explain_model(
        "unused", input_path, tmp_path / "report.json",
        sample_size=2, background_size=2,
    )
    assert report["explainer"] == "PermutationExplainer"
    assert report["transformed_feature_count"] == feature_count
    assert factory.call_args.kwargs == {"algorithm": "permutation"}
    actual_background = factory.call_args.args[1]
    np.testing.assert_array_equal(np.sort(actual_background, axis=0), background)
    explainer.assert_called_once()


@pytest.mark.parametrize(
    ("estimator", "factory_name", "method"),
    [
        (TreeEstimator(), "TreeExplainer", "TreeExplainer"),
        (LinearEstimator(), "LinearExplainer", "LinearExplainer"),
    ],
)
def test_tree_and_linear_paths_do_not_use_permutation(
    monkeypatch, tmp_path, estimator, factory_name, method
):
    input_path = setup_explanation(monkeypatch, tmp_path, 100, estimator)
    explainer = SimpleNamespace(shap_values=lambda sample: np.zeros_like(sample))
    factory = Mock(return_value=explainer)
    permutation = Mock()
    monkeypatch.setattr(module.shap, factory_name, factory)
    monkeypatch.setattr(module.shap, "Explainer", permutation)

    report = module.explain_model(
        "unused", input_path, tmp_path / "report.json",
        sample_size=2, background_size=2,
    )
    assert report["explainer"] == method
    factory.assert_called_once()
    assert factory.call_args.args[0] is estimator
    permutation.assert_not_called()
