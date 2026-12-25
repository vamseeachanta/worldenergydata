# Recently-closed issue drift report — 2026-12-19

- Repo: `vamseeachanta/worldenergydata`
- Window: issues closed in the last 30 days
- Issues scanned: 40
- Issues with drift: 8

_Closure verifier (#368); it never reopens or relabels an issue. Drift = a closed issue with unchecked acceptance boxes, a claimed file/test path missing from the tree, or a failed or unverified symlink presence, catalog resolution or CLI command claim. Human decides whether to reopen._

## #2450 — marine_safety: unknown casualties are reported as zero, and dropped records are not counted
https://github.com/vamseeachanta/worldenergydata/issues/2450

**Closed but acceptance criteria still unchecked:**
- [ ] Unknown counts stay empty through the query, and severity is not derived from them
- [ ] Totals and severity averages state how unknown counts are treated
- [ ] The result gives the number of records left out, per source
- [ ] Each case has a test

## #1329 — Specialist gaps: Study automation and reporting modules without a value-asserting check (catalogue 2026-10-17)
https://github.com/vamseeachanta/worldenergydata/issues/1329

**Closed but acceptance criteria still unchecked:**
- [ ] [`packages/worldenergydata-bsee/src/worldenergydata/well_production_dashboard@b1394197a66f`](https://github.com/vamseeachanta/worldenergydata/tree/b1394197a66f95d78615425b4e1ad4ff78bd9de2/packages/worldenergydata-bsee/src/worldenergydata/well_production_dashboard) — **SMOKE ONLY**. Smallest closing check: Render a synthetic monthly production series and assert cumulative volume equals the hand sum.
- [ ] [`packages/worldenergydata-dashboard/src/worldenergydata/dashboard@b1394197a66f`](https://github.com/vamseeachanta/worldenergydata/tree/b1394197a66f95d78615425b4e1ad4ff78bd9de2/packages/worldenergydata-dashboard/src/worldenergydata/dashboard) — **SMOKE ONLY**. Smallest closing check: Render a synthetic field volume and assert the displayed unit-converted total against a hand calculation.
- [ ] [`packages/worldenergydata-reporting/src/worldenergydata/reporting@b1394197a66f`](https://github.com/vamseeachanta/worldenergydata/tree/b1394197a66f95d78615425b4e1ad4ff78bd9de2/packages/worldenergydata-reporting/src/worldenergydata/reporting) — **SMOKE ONLY**. Smallest closing check: Export a synthetic production report and read it back; assert total production equals the hand sum of its input rows.
- [ ] [`packages/worldenergydata-scheduler/src/worldenergydata/scheduler@b1394197a66f`](https://github.com/vamseeachanta/worldenergydata/tree/b1394197a66f95d78615425b4e1ad4ff78bd9de2/packages/worldenergydata-scheduler/src/worldenergydata/scheduler) — **SMOKE ONLY**. Smallest closing check: Run a mocked refresh over two engineering-data rows and assert the resulting volume total, beyond task timing and scheduling.
- [ ] [`src/worldenergydata/cli@b1394197a66f`](https://github.com/vamseeachanta/worldenergydata/tree/b1394197a66f95d78615425b4e1ad4ff78bd9de2/src/worldenergydata/cli) — **SMOKE ONLY**. Smallest closing check: Invoke the CLI on a synthetic production fixture and assert the written BOE total against oil plus gas times the declared conversion factor.
- [ ] [`src/worldenergydata/testing@b1394197a66f`](https://github.com/vamseeachanta/worldenergydata/tree/b1394197a66f95d78615425b4e1ad4ff78bd9de2/src/worldenergydata/testing) — **SMOKE ONLY**. Smallest closing check: Use the testing helper to execute a synthetic pressure calculation and verify the exact hand rho*g*h result in its report.
- [ ] [`src/worldenergydata/validation@b1394197a66f`](https://github.com/vamseeachanta/worldenergydata/tree/b1394197a66f95d78615425b4e1ad4ff78bd9de2/src/worldenergydata/validation) — **SMOKE ONLY**. Smallest closing check: Validate a synthetic pressure-depth series and assert the computed gradient and boundary classification against an explicit hand value.

## #1804 — Quarantined failing tests on main (28 Oct 2026)
https://github.com/vamseeachanta/worldenergydata/issues/1804

**Closed but acceptance criteria still unchecked:**
- [ ] `tests/integration/test_data_symlink.py::test_relocated_subtrees_resolve_to_ace`
- [ ] `tests/integration/test_data_symlink.py::test_bsee_bin_accessible_via_symlink`
- [ ] `tests/integration/test_data_symlink.py::test_hse_raw_accessible_via_symlink`
- [ ] `tests/repo_structure/test_report_inventory.py::test_committed_csv_matches`
- [ ] `tests/unit/australia/test_field_concept_opt_in.py::test_omitted_wells_match_recorded_main[kingfish]`
- [ ] `tests/unit/australia/test_field_concept_opt_in.py::test_omitted_wells_match_recorded_main[without_source]`
- [ ] `tests/unit/australia/test_field_concept_opt_in.py::test_omitted_wells_match_recorded_main[field_alias]`
- [ ] `tests/unit/cli/test_cli_smoke.py::test_root_help_info_and_version_are_bounded_safe`
- [ ] `tests/unit/cli/test_cli_smoke.py::test_info_lists_all_registered_public_subapps`
- [ ] `tests/unit/eia_us/test_implementation_map.py::test_discovery_evidence_matches_tracked_sources`
- [ ] `tests/unit/safety_analysis/geohazard/test_usgs.py::test_transport_caps_timeout_pause_and_headers` (deselected: crashes the xdist worker)
- [ ] `tests/unit/hse/importers/test_bsee_statistics_importer_url.py::TestBSEEStatisticsImporterURL::test_importer_initialization`
- [ ] `tests/unit/hse/importers/test_bsee_statistics_importer_url.py::TestBSEEStatisticsImporterURL::test_fetch_data_downloads_from_url`
- [ ] `tests/unit/hse/importers/test_bsee_statistics_importer_url.py::TestBSEEStatisticsImporterURL::test_fetch_data_uses_longer_timeout`
- [ ] `tests/unit/hse/importers/test_bsee_statistics_importer_url.py::TestBSEEStatisticsImporterURL::test_normalize_data_converts_string_integers`
- [ ] `tests/unit/hse/importers/test_bsee_statistics_importer_url.py::TestBSEEStatisticsImporterURL::test_normalize_data_sets_incident_type_equipment_failure`
- [ ] `tests/unit/hse/importers/test_bsee_statistics_importer_url.py::TestBSEEStatisticsImporterURL::test_normalize_data_maps_report_date_to_incident_date`
- [ ] `tests/unit/hse/importers/test_bsee_statistics_importer_url.py::TestBSEEStatisticsImporterURL::test_importer_handles_multiple_csv_files`
- [ ] `tests/unit/hse/importers/test_bsee_statistics_importer_url.py::TestBSEEStatisticsImporterURLPerformance::test_large_file_handling`
- [ ] `tests/unit/hse/importers/test_bsee_incidents_importer_url.py::TestBSEEIncidentsImporterURL::test_importer_initialization`
- [ ] `tests/unit/hse/importers/test_bsee_incidents_importer_url.py::TestBSEEIncidentsImporterURL::test_fetch_data_downloads_from_url`
- [ ] `tests/unit/hse/importers/test_bsee_incidents_importer_url.py::TestBSEEIncidentsImporterURL::test_fetch_data_processes_dict_with_data_key`
- [ ] `tests/unit/hse/importers/test_bsee_incidents_importer_url.py::TestBSEEIncidentsImporterURL::test_fetch_data_processes_direct_dataframe`
- [ ] `tests/unit/hse/importers/test_bsee_incidents_importer_url.py::TestBSEEIncidentsImporterURL::test_fetch_data_aggregates_multiple_files`
- [ ] `tests/unit/hse/importers/test_bsee_incidents_importer_url.py::TestBSEEIncidentsImporterURL::test_normalize_data_inherited_from_parent`
- [ ] `tests/unit/hse/importers/test_bsee_incidents_importer_url.py::TestBSEEIncidentsImporterURLIntegration::test_no_duplicate_import`
- [ ] `tests/unit/hse/importers/test_bsee_penalties_importer_url.py::TestBSEEPenaltiesImporterURL::test_importer_initialization`
- [ ] `tests/unit/hse/importers/test_bsee_penalties_importer_url.py::TestBSEEPenaltiesImporterURL::test_fetch_data_downloads_from_war_url`
- [ ] `tests/unit/hse/importers/test_bsee_penalties_importer_url.py::TestBSEEPenaltiesImporterURL::test_fetch_data_uses_longest_timeout`
- [ ] `tests/unit/hse/importers/test_bsee_penalties_importer_url.py::TestBSEEPenaltiesImporterURL::test_normalize_data_converts_penalty_amount_to_float`
- [ ] `tests/unit/hse/importers/test_bsee_penalties_importer_url.py::TestBSEEPenaltiesImporterURL::test_normalize_data_converts_compliance_deadline_to_datetime`
- [ ] `tests/unit/hse/importers/test_bsee_penalties_importer_url.py::TestBSEEPenaltiesImporterURL::test_normalize_data_converts_compliance_achieved_to_boolean`
- [ ] `tests/unit/hse/importers/test_bsee_penalties_importer_url.py::TestBSEEPenaltiesImporterURL::test_normalize_data_sets_incident_type_violation`
- [ ] `tests/unit/hse/importers/test_bsee_penalties_importer_url.py::TestBSEEPenaltiesImporterURL::test_importer_handles_multiple_war_files`
- [ ] `tests/unit/hse/importers/test_bsee_penalties_importer_url.py::TestBSEEPenaltiesImporterURLPerformance::test_very_large_file_handling`
- [ ] `tests/unit/marine_safety/analysis/test_llm_classifier.py::TestLLMClassifierInitialization::test_llm_classifier_initialization`
- [ ] `tests/unit/marine_safety/analysis/test_llm_classifier.py::TestBasicClassification::test_classify_hatch_maloperation_positive`
- [ ] `tests/unit/marine_safety/analysis/test_llm_classifier.py::TestBasicClassification::test_batch_classification`
- [ ] `tests/unit/marine_safety/analysis/test_llm_classifier.py::TestHatchDetectionPatterns::test_detect_hatch_not_closed`
- [ ] `tests/unit/marine_safety/analysis/test_llm_classifier.py::TestHatchDetectionPatterns::test_detect_opening_maloperation`
- [ ] `tests/unit/marine_safety/analysis/test_llm_classifier.py::TestHatchDetectionPatterns::test_detect_engine_room_access_failure`
- [ ] `tests/unit/marine_safety/analysis/test_llm_classifier.py::TestHatchDetectionPatterns::test_detect_watertight_door_issue`
- [ ] `tests/unit/marine_safety/analysis/test_llm_classifier.py::TestHatchDetectionPatterns::test_negative_case_no_hatch_incident`
- [ ] `tests/unit/marine_safety/analysis/test_llm_classifier.py::TestPerformance::test_batch_processing_faster_than_individual`
- [ ] `tests/unit/marine_safety/analysis/test_llm_classifier.py::TestPerformance::test_batch_throughput`
- [ ] `tests/unit/marine_safety/analysis/test_llm_classifier.py::TestClassificationAccuracy::test_positive_case_accuracy`
- [ ] `tests/unit/marine_safety/analysis/test_llm_classifier.py::TestClassificationAccuracy::test_negative_case_accuracy`
- [ ] `tests/unit/marine_safety/analysis/test_llm_classifier.py::TestClassificationAccuracy::test_f1_score_calculation`
- [ ] `tests/unit/drilling/test_implementation_map.py::test_family_discovery_evidence`
- [ ] `tests/unit/drilling/test_implementation_map.py::test_all_six_family_enrollments`
- [ ] `tests/unit/drilling/test_pack_evidence.py::test_pack_source_pin_and_digests`
- [ ] `tests/unit/drilling/test_pack_evidence.py::test_pack_source_ranges_and_regression_nodes_resolve`
- [ ] `tests/unit/eia_us/test_implementation_map.py::test_enrollment_covers_every_method_and_preserves_pin`
- [ ] `tests/unit/bsee/analysis/test_directional_survey_validation.py::test_public_record_reproducible_and_revision_bound`
- [ ] `tests/unit/bsee/pipeline/test_screening_contract.py::test_committed_manifest_tracks_current_generator_criteria`
- [ ] `tests/unit/hse/test_source_registry.py::test_legacy_loader_urls_belong_to_registered_sources`
- [ ] `tests/unit/vessel_fleet/loaders/test_liftboat_loader.py::test_seed_crosswalk_is_complete_and_preserves_ambiguous_labels`
- [ ] `tests/ci/test_check_f821.py::test_real_tools_and_worked_example[False-ruff]`
- [ ] `tests/ci/test_check_f821.py::test_real_tools_and_worked_example[True-ruff]`

## #1934 — feat(hse): BSEE safety alert index with equipment class tags
https://github.com/vamseeachanta/worldenergydata/issues/1934

**Claimed deliverable missing (referenced but not in tree):**
- `safety_analysis/equipment/taxonomy.py`

## #2298 — vessel_fleet: rig types, hull dimensions, depth ratings and riser joint weights that contradict each other
https://github.com/vamseeachanta/worldenergydata/issues/2298

**Claimed deliverable missing (referenced but not in tree):**
- `vessel_fleet/_data/curated/drilling_rigs.csv`

## #2414 — units: move the natural gas heat content in common/constants.py to EIA's current 1,036 Btu/cf
https://github.com/vamseeachanta/worldenergydata/issues/2414

**Claimed deliverable missing (referenced but not in tree):**
- `common/constants.py`

## #313 — Test infrastructure cleanup — unify pytest config, restore type_curves, fix broken imports
https://github.com/vamseeachanta/worldenergydata/issues/313

**Claimed deliverable missing (referenced but not in tree):**
- `tests/pytest.ini`
- `src/worldenergydata/modules/bsee/analysis/type_curves/blasingame.py`
- `src/worldenergydata/modules/bsee/analysis/type_curves/fetkovich.py`
- `src/worldenergydata/modules/bsee/analysis/type_curves/models.py`
- `src/worldenergydata/fieldecon/core/financial.py`
- `tests/unit/cost/test_proxy_comparison.py`
- `.claude/handoff-2026-04-17-ci-cleanup.md`

**Closed but acceptance criteria still unchecked:**
- [ ] Unified pytest config — one file, pyproject.toml or root pytest.ini
- [ ] Remove \`--maxfail=5\` (or increase significantly)
- [ ] Add \`--import-mode=importlib\` to resolve duplicate test filename collisions
- [ ] Restore or permanently delete the 3 type_curves submodule files
- [ ] Move \`numpy-financial\` to \`[project.dependencies]\`
- [ ] Update 9 sodir-integration tests to use canonical import paths
- [ ] Fix or delete the 3 broken tests in well_production_dashboard/ and unit/cost/
- [ ] CI Test Python 3.10 / 3.11 / 3.12: FAIL → PASS on test collection

## #1932 — data(safety_analysis): public case register for risers, pipelines, jack-ups, lifting, wellheads and topsides
https://github.com/vamseeachanta/worldenergydata/issues/1932

**Claimed deliverable missing (referenced but not in tree):**
- `safety_analysis/equipment/data/public_cases.yml`
