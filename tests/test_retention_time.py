"""Retention time fields resolve by key without vendor names, their values unchanged."""

from __future__ import annotations

from typing import Literal

import polars as pl
import pytest
from apb2.api import ParsedLevel, ParsedLevels

from apb_catalog.api import Catalog, DataCatalog
from tests.packaged_rules import declared_rule_json


@pytest.mark.parametrize(
    "software,version,column",
    [
        ("DIA-NN", "1.7.16", "RT"),
        ("DIA-NN", "1.8.1", "RT"),
        ("DIA-NN", "2.3.0", "RT"),
        ("MaxQuant", "2.4.0.0", "Retention_time"),
        ("AlphaDIA", "1.12.2", "rt_observed"),
        ("AlphaDIA", "2.1.0", "precursor_rt_observed"),
        ("FragPipe", "22.0", "Apex_Retention_Time"),
    ],
)
def test_reviewed_rt_names(software: str, version: str, column: str) -> None:
    catalog = Catalog(software, version, "chromatography_alpha")
    assert catalog.levels["peptidoform_ion"].layers.get("retention_time") == column
    protein = catalog.levels.get("protein")
    assert protein is None or protein.layers.get("retention_time") is None


def _result(include_rt: bool) -> ParsedLevels:
    values = pl.DataFrame({"obs_0": [0.0, 10.0], "obs_1": [12.5, None]})
    layers = {"quantity": values}
    if include_rt:
        layers["RT"] = values
    level = ParsedLevel.build(
        obs=pl.DataFrame({"Run": ["A", "B"]}),
        obs_keys=["Run"],
        var=pl.DataFrame({"ProForma_ion": ["PEPTIDEK/2", "SECONDPEPK/2"]}),
        var_keys=["ProForma_ion"],
        var_roles={},
        primary_layer="quantity",
        abundance=layers,
        uns={
            "provenance": {
                "rule_json": declared_rule_json("diann/v1_8/rules.json", "peptidoform_ion")
            }
        },
    )
    return ParsedLevels(levels={"peptidoform_ion": level}, uns={})


def test_data_catalog_returns_original_values_without_converting() -> None:
    parsed = _result(True)
    catalog = DataCatalog(parsed, "chromatography_alpha")
    layers = catalog.levels["peptidoform_ion"].layers
    assert layers.name("retention_time") == "RT"
    found = layers.get("retention_time")
    assert found is not None
    assert found.shape == (2, 2)
    assert found[:, 0].tolist() == [0.0, 12.5], "zero RT and the original values are preserved"
    snapshot = catalog.snapshot().model_dump(mode="json")
    assert snapshot["set_name"] == "chromatography_alpha"


def test_rt_is_optional_in_a_reviewed_result() -> None:
    catalog = DataCatalog(_result(False), "chromatography_alpha")
    assert catalog.levels["peptidoform_ion"].layers.get("retention_time") is None


def test_an_older_rule_without_retained_rt_answers_missing() -> None:
    catalog = Catalog("AlphaDIA", "1.10.0", "chromatography_alpha")
    assert catalog.levels["peptidoform_ion"].layers.get("retention_time") is None


def test_feature_average_rt_is_distinct_from_per_run_rt() -> None:
    catalog = Catalog("MaxQuant", "2.4.0.0", "chromatography_alpha")
    assert catalog.levels["peptidoform"].var.get("retention_time") == "Retention_time"
    assert catalog.levels["peptidoform"].layers.get("retention_time") is None


@pytest.mark.parametrize(
    "software,version,key,location,column",
    [
        ("DIA-NN", "2.3.0", "predicted_retention_time", "layers", "Predicted_RT"),
        ("DIA-NN", "2.3.0", "aligned_retention_time", "layers", "Predicted_iRT"),
        ("DIA-NN", "2.3.0", "library_retention_time", "var", "iRT"),
        ("Spectronaut", "19.9", "predicted_retention_time", "layers", "EG_RTPredicted"),
        ("Spectronaut", "19.9", "aligned_retention_time", "layers", "EG_iRTEmpirical"),
        ("Spectronaut", "19.9", "library_retention_time", "var", "EG_iRTPredicted"),
        ("MaxQuant", "2.4.0.0", "aligned_retention_time", "layers", "Calibrated_retention_time"),
        ("AlphaDIA", "2.1.0", "predicted_retention_time", "layers", "precursor_rt_calibrated"),
        ("AlphaDIA", "2.1.0", "library_retention_time", "layers", "precursor_rt_library"),
        ("ProlineStudio", "2.3.0", "aligned_retention_time", "layers", "corrected_time"),
        (
            "ProlineStudio",
            "2.3.0",
            "aligned_retention_time",
            "var",
            "master_quant_peptide_ion_elution_time",
        ),
        ("ProlineStudio", "2.3.0", "retention_time", "var", "master_elution_time"),
    ],
)
def test_measured_aligned_predicted_and_library_rt_are_separate_keys(
    software: str,
    version: str,
    key: str,
    location: Literal["layers", "var"],
    column: str,
) -> None:
    catalog = Catalog(software, version, "chromatography_alpha")
    level = catalog.levels["peptidoform_ion"]
    found = (level.layers if location == "layers" else level.var).get(key)
    assert found == column


@pytest.mark.parametrize(
    "software,version,key,column",
    [
        ("DIA-NN", "2.3.0", "peak_start", "RT_Start"),
        ("DIA-NN", "2.3.0", "peak_end", "RT_Stop"),
        ("DIA-NN", "2.3.0", "peak_fwhm", "FWHM"),
        ("Spectronaut", "21.0", "peak_width", "EG_PeakWidth"),
        ("Spectronaut", "21.0", "aligned_peak_start", "EG_StartiRT"),
        ("Spectronaut", "21.0", "mean_apex_retention_time", "EG_MeanApexRT"),
        ("MaxQuant", "2.4.0.0", "aligned_peak_end", "Calibrated_retention_time_finish"),
        ("MaxQuant", "2.4.0.0", "peak_width", "Retention_length"),
        ("MetaMorpheus", "1.0.5", "ms2_retention_time", "MS2_Retention_Time"),
        ("MetaMorpheus", "1.0.5", "retention_time", "Peak_RT_Apex"),
        ("MetaMorpheus", "1.0.5", "peak_end", "Peak_RT_End"),
        ("AlphaDIA", "1.12.2", "peak_fwhm", "cycle_fwhm"),
    ],
)
def test_peak_bounds_widths_and_scan_times_are_their_own_keys(
    software: str, version: str, key: str, column: str
) -> None:
    layers = Catalog(software, version, "chromatography_alpha").levels["peptidoform_ion"].layers
    assert layers.get(key) == column
