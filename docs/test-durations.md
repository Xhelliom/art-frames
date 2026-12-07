# Durée de la suite de tests : avant / après

## En CI (GitHub, workflow Checks, étape pytest)

Avant : environ 6 min, un seul processus (constat de départ). Le run du commit de base 25e70b4 a même pris
[10 min 24 s](https://github.com/Xhelliom/art-frames/actions/runs/47707479490) (3563 passés).

Après : `pytest -n auto`, trois passages de suite sur le même commit 3ab3984.

| Passage | Durée pytest | Résultat | Gain sur 6 min |
|---|---|---|---|
| [1](https://github.com/Xhelliom/art-frames/actions/runs/47733727030/job/146348786671) | 2 min 53 s | 3563 passés | 2,1× |
| [2](https://github.com/Xhelliom/art-frames/actions/runs/47733727030/job/146575564383) | 2 min 06 s | 3563 passés | 2,8× |
| [3](https://github.com/Xhelliom/art-frames/actions/runs/47733727030/job/146577905483) | 2 min 39 s | 3563 passés | 2,3× |

La durée est divisée par 2 au moins à chacun de ces trois passages. **La cible de moins de 2 min n'est pas atteinte.**

La durée varie d'un runner à l'autre : le [passage suivant](https://github.com/Xhelliom/art-frames/actions/runs/47805215124),
sur badbf6c (documentation et commentaire seulement par rapport à 3ab3984), est vert mais a pris 3 min 43 s,
soit 1,6× par rapport aux 6 min (2,8× par rapport aux 10 min 24 s du commit de base).

## En local

Machine 6 cœurs chargée, Python 3.14, 3563 tests, toujours sous
`unshare --user --map-current-user --pid --fork --mount-proc --kill-child nix shell nixpkgs#rsync -c`
avec `pytest --durations=40`. « Avant » = commit 25e70b4 (un processus). « Après » = commit 75867e9, `pytest -n auto`,
donc avant la mise en série de tests/test_app_install.py (3ab3984).

| Passage | Durée | Résultat |
|---|---|---|
| Avant, 1 processus (25e70b4) | 35 min 54 s | 3558 passés, 5 échecs d'environnement (4 Playwright, 1 test_tunnel_policy) |
| Après, -n auto, passage 1 | 1 min 49 s | 3558 passés, 1 échec : test_library::test_capture_waits_… (attente de 5 s dépassée sous charge) → délais portés à 30 s |
| Après, -n auto, passage 2 | 1 min 57 s | 3559 passés, 4 ignorés |
| Après, -n auto, passage 3 | 1 min 56 s | 3559 passés, 4 ignorés |
| Après, -n auto, passage 4 | 1 min 32 s | 3559 passés, 4 ignorés |

Les 4 ignorés sont les tests Playwright (`DAYFRAME_TEST_RENDER` absent ici ; ils tournent en CI).
Le test_tunnel_policy qui échouait avant passe désormais.

## Ce qui a changé
- pytest-xdist en dépendance de dev, CI en `pytest -n auto`.
- tests/test_app_install.py sur un seul worker (`xdist_group`, `--dist loadgroup`) et `ps -ww` dans son test
  d'arrêt pendant la construction, après un échec de ce test en CI.
- `tests/conftest.py` : plus de fsync disque ni de flush SQLite en test, et rendu des images mémorisé
  (cause réelle des tests lents : chaque `Library.add` recalculait deux JPEG).

## Contrôle « aucun test affaibli » (rendu mémorisé)
La fixture `remembered_renders` ne remplace `Library._render` que par : même clé (image, cadrage, zoom, passe-partout)
→ mêmes octets réécrits via `private_write`, même état `rendered:…`, même tuile supprimée. Première occurrence = vrai code.
Vérifié par recherche dans tests/ : aucun test n'appelle ni ne remplace `_compose`, `_mat_edge`, `_art_geometry`, ni ne
compte les appels du vrai `_render`. Seul tests/test_library.py::test_capture_waits_for_autosave_image_and_opening_to_match
enveloppe `library._render` (il capture la méthode déjà liée, écrit les mêmes fichiers) ; les tests de zoom/passe-partout
de test_library.py et test_artwork.py comparent des octets produits par le vrai code à la première occurrence.
Les tests de test_app_schedule.py / test_prewake.py nommés « renders » comptent des rendus d'app (layouts), pas `Library._render`.
Aucun test exempté.

## 40 plus lents, avant (série)
```
============================= slowest 40 durations =============================
28.35s setup    tests/test_art_period.py::test_a_day_of_hourly_changes_leaves_one_image_on_the_tv
21.43s call     tests/test_api_read.py::test_artworks_come_in_pages_of_24_with_a_tile_url
19.88s setup    tests/test_away_off.py::test_no_off_step_while_watching_unknown_or_in_standby[status2-standby]
18.44s call     tests/test_art_period.py::test_a_day_of_hourly_changes_leaves_one_image_on_the_tv
18.31s setup    tests/test_sensor_gaps.py::test_a_pause_logs_the_stored_and_the_fresh_level
15.91s setup    tests/test_api_art_mode.py::test_a_tv_in_tv_mode_is_switched_once_and_shows_the_choice[layout]
14.43s call     tests/test_review_fixes_h.py::test_preset_fields_sit_under_custom_not_advanced
13.90s call     tests/test_api_show.py::test_a_job_says_why_it_was_refused_and_nothing_is_held[True-True-watching]
12.62s call     tests/test_api_read.py::test_a_cursor_survives_its_artwork_leaving_the_selection
12.29s setup    tests/test_sensor_dark.py::test_a_dark_room_blanks_at_once_with_someone_there
12.04s setup    tests/test_default_framing.py::test_the_default_reaches_artworks_already_there_and_is_lazy
12.02s setup    tests/test_apps_page.py::test_an_app_that_needs_setup_has_no_show_now
11.59s setup    tests/test_presence_power.py::test_a_bad_hours_field_shows_one_sentence
11.26s call     tests/test_api_show.py::test_without_a_tv_field_the_tv_of_the_address_gets_the_piece
11.10s setup    tests/test_picture_looks.py::test_apply_with_the_tv_off_changes_nothing
10.90s call     tests/test_library.py::test_existing_catalog_adds_zoom_without_changing_artwork_or_selection
10.89s call     tests/test_api_show.py::test_resume_gives_the_schedule_back
10.40s setup    tests/test_app_schedule.py::test_a_disk_error_on_the_app_copy_never_breaks_the_upload
10.35s call     tests/test_api_read.py::test_a_full_last_page_has_no_next_cursor
10.11s setup    tests/test_soft_blank.py::test_blank_routes_report_plain_sentences_in_the_panel[soft_blank-blank-result2-Black image shown, but the TV reports brightness 2, not 0. Saved image and brig
9.75s setup    tests/test_api_read.py::test_state_reads_the_last_status_only[status1-expected1]
9.69s setup    tests/test_ux_tv.py::test_now_says_someone_is_watching
8.40s setup    tests/test_bad_records.py::test_a_bad_record_never_breaks_a_page[naive_screen_off-/tv/main/health]
8.03s call     tests/test_art_deadline.py::test_endless_startup_events_cannot_hold_a_key_send[True]
8.02s setup    tests/test_web.py::test_keep_and_never_show_again_work_on_an_added_tv
7.88s setup    tests/test_health_page.py::test_every_check_passes_on_a_healthy_tv
7.35s call     tests/test_i18n_tv.py::test_home_in_french_and_english
6.94s setup    tests/test_controller.py::test_tv_programme_is_not_replaced
6.08s setup    tests/test_api_show.py::test_resume_gives_the_schedule_back
5.39s call     tests/test_library.py::test_purge_removes_only_discoveries_shown_more_than_30_days_ago
5.04s call     tests/test_sensor_dark.py::test_nothing_undoes_the_blank_while_the_room_is_dark
5.00s call     tests/test_jobs.py::test_a_job_waits_for_a_held_tv_then_runs
4.59s call     tests/test_default_framing.py::test_a_framing_set_by_hand_is_never_overwritten
4.40s call     tests/test_controller.py::test_10am_art_change_waits_for_natural_wake
4.21s setup    tests/test_api_art_mode.py::test_a_tv_in_tv_mode_is_switched_once_and_shows_the_choice[artwork]
3.79s call     tests/test_default_framing.py::test_the_default_reaches_artworks_already_there_and_is_lazy
3.75s call     tests/test_playlists.py::test_during_its_period_the_tv_shows_only_the_seasonal_playlist
3.71s call     tests/test_playlists.py::test_its_own_works_and_its_searches_take_turns
3.64s setup    tests/test_api_art_mode.py::test_show_on_tv_from_the_pages_switches_a_tv_in_tv_mode_once
3.53s setup    tests/test_api_show.py::test_a_job_says_why_it_was_refused_and_nothing_is_held[True-True-watching]
```

## 40 plus lents, après (passage 4, -n auto)
```
============================= slowest 40 durations =============================
8.00s call     tests/test_art_deadline.py::test_endless_startup_events_cannot_hold_a_key_send[True]
5.01s call     tests/test_jobs.py::test_a_job_waits_for_a_held_tv_then_runs
2.60s call     tests/test_art_period.py::test_a_day_of_hourly_changes_leaves_one_image_on_the_tv
2.27s call     tests/test_tv_recovery.py::test_outage_search_backs_off_while_nothing_is_found_and_resets_when_the_tv_answers
2.02s call     tests/test_app_install.py::test_update_without_apps_removes_a_stale_transfer[settings0]
2.01s call     tests/test_app_install.py::test_update_without_apps_removes_a_stale_transfer[settings1]
2.01s call     tests/test_app_install.py::test_update_with_a_browser_profile_skips_the_installer
2.00s call     tests/test_art_deadline.py::test_endless_unrelated_events_cannot_hold_an_art_check_open[status]
2.00s call     tests/test_art_deadline.py::test_endless_unrelated_events_cannot_hold_an_art_check_open[current_artwork]
2.00s call     tests/test_art_deadline.py::test_publish_connection_stops_at_its_deadline
1.94s call     tests/test_app_install.py::test_prepare_writes_override_environment_and_owns_extra_scopes
1.70s call     tests/test_fast_wake.py::test_arrivals_start_at_most_one_pass_a_second
1.65s call     tests/test_app_install.py::test_manual_rollback_restores_the_app_folders_of_the_update
1.47s call     tests/test_api_read.py::test_artworks_come_in_pages_of_24_with_a_tile_url
1.44s call     tests/test_discoveries.py::test_a_discovery_leaves_the_tv_at_the_next_change_and_never_returns_after_the_purge
1.40s call     tests/test_card_guards.py::test_no_card_save_contacts_the_tv
1.38s call     tests/test_app_install.py::test_update_saves_settings_and_rollback_restores_them_once
1.36s call     tests/test_i18n_planning.py::test_the_schedule_answers_in_french
1.35s call     tests/test_keep_layout_settings.py::test_prepare_on_the_nas_recovers_the_first_and_extra_layouts
1.24s call     tests/test_library.py::test_mat_color_and_width_survive_zoom_without_covering_border[0.05-contain]
1.23s call     tests/test_library.py::test_purge_removes_only_discoveries_shown_more_than_30_days_ago
1.22s setup    tests/test_device_tokens.py::test_a_token_opens_nothing_outside_the_api[/household]
1.18s setup    tests/test_api_show.py::test_show_an_artwork_sends_it_and_holds_it_until_the_next_change
1.18s call     tests/test_app_install.py::test_prepare_in_browser_mode_never_lists_extra_apps
1.13s setup    tests/test_api_show.py::test_without_a_tv_field_the_tv_of_the_address_gets_the_piece
1.11s call     tests/test_default_framing.py::test_the_limit_is_15_percent_of_the_picture
1.09s setup    tests/test_bad_records.py::test_a_corrupt_sent_image_is_404_at_both_sizes
1.08s call     tests/test_artwork.py::test_outside_its_blocks_the_tv_shows_artwork_composed_without_a_render
1.04s call     tests/test_app_install.py::test_next_update_puts_back_an_unfinished_swap_first[killed_mid_swap]
1.04s call     tests/test_library.py::test_zoom_trims_edges_keeps_focal_point_and_preserves_original
1.00s call     tests/test_sensor_native.py::test_stopping_ends_the_link_without_an_error
1.00s call     tests/test_sensor_native.py::test_readings_arrive_and_a_drop_is_lost
1.00s call     tests/test_app_install.py::test_next_update_puts_back_an_unfinished_swap_first[failed_restore]
0.99s call     tests/test_library.py::test_mat_color_and_width_survive_zoom_without_covering_border[0.05-crop]
0.99s call     tests/test_tv_options.py::test_never_show_mats_is_per_tv_unmatted_and_changes_the_revision
0.98s call     tests/test_vocabulary.py::test_a_plan_is_for_a_day_and_a_template_is_a_starter
0.97s call     tests/test_schedule_page.py::test_a_block_moves_only_to_an_installed_app
0.97s call     tests/test_vocabulary.py::test_the_library_has_one_name
0.96s setup    tests/test_app_shell.py::test_an_unknown_tv_is_not_found[/display]
0.94s call     tests/test_presence_power.py::test_control_off_and_on_before_the_restore_keeps_the_blank_owned
3559 passed, 4 skipped, 1 warning in 91.80s (0:01:31)
3559 passed, 4 skipped in 91.80s (0:01:31)
```

Plus long restant : 8 s (test_art_deadline, vraie échéance de 8 s), puis 5 s (test_jobs). Rien d'autre ne dépasse 9 s ; ces attentes sont le sujet des tests, laissées telles quelles.
