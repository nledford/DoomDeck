from __future__ import annotations

import json
from typing import Any

from bdd_support import (
    FEATURES_DIR,
    doomrunner_options,
    managed_dirs,
    run_install,
    uzdoom_settings,
)
from pytest_bdd import given, scenarios, then, when

scenarios(str(FEATURES_DIR / "graphics_presets.feature"))

CUSTOM_OVERRIDES = ("--graphics-preset", "custom", "--resolution", "1920x1080", "--fps", "120", "--monitor-index", "1")


@given("the user has chosen the high graphics preset")
@when("the user runs DoomDeck install again with the high graphics preset")
def user_chooses_high_graphics_preset(bdd_context: dict[str, Any]) -> None:
    run_install(bdd_context, ["--graphics-preset", "high"])


@given("the user has chosen a 1920x1080 resolution at 120 FPS on monitor 1")
def user_chooses_custom_overrides(bdd_context: dict[str, Any]) -> None:
    run_install(bdd_context, CUSTOM_OVERRIDES)


@given("the user turns off ambient occlusion in UZDoom")
def user_turns_off_ambient_occlusion(bdd_context: dict[str, Any]) -> None:
    ini = managed_dirs(bdd_context).uzdoom_config / "modern" / "uzdoom.ini"
    ini.write_text(ini.read_text(encoding="utf-8") + "gl_ssao=0\n", encoding="utf-8")
    assert uzdoom_settings(bdd_context)["gl_ssao"] == "0"


@when("the user runs DoomDeck install again and reapplies graphics")
def user_reapplies_graphics(bdd_context: dict[str, Any]) -> None:
    run_install(bdd_context, ["--reapply-graphics"])


@then("UZDoom uses the high graphics preset")
def uzdoom_uses_high_preset(bdd_context: dict[str, Any]) -> None:
    settings = uzdoom_settings(bdd_context)
    assert (settings["gl_ssao"], settings["gl_light_shadowmap"], settings["gl_texture_filter_anisotropic"]) == ("1", "true", "16")
    assert "vid_maxfps" not in settings


@then("DoomDeck remembers the high graphics preset")
def doomdeck_remembers_high_preset(bdd_context: dict[str, Any]) -> None:
    saved = json.loads((managed_dirs(bdd_context).configs / "graphics.json").read_text(encoding="utf-8"))
    assert saved["settings"]["preset"] == "high"


@then("UZDoom uses a 1920x1080 resolution at 120 FPS")
def uzdoom_uses_custom_resolution(bdd_context: dict[str, Any]) -> None:
    settings = uzdoom_settings(bdd_context)
    assert (settings["vid_defwidth"], settings["vid_defheight"], settings["vid_maxfps"]) == ("1920", "1080", "120")


@then("Doom Runner uses a 1920x1080 resolution on monitor 1")
def doomrunner_uses_custom_resolution(bdd_context: dict[str, Any]) -> None:
    video = doomrunner_options(bdd_context)["video_options"]
    assert (video["resolution_x"], video["resolution_y"], video["monitor_idx"]) == (1920, 1080, 1)
