"""Validation of generated UZDoom profile configs."""
from __future__ import annotations

from doomdeck.application.validation_items import add_validation_item
from doomdeck.domain.models import Dirs, ValidationItem


def validate_uzdoom_configs(items: list[ValidationItem], dirs: Dirs, *, deck: bool) -> None:
    profiles = [
        ("classic", "bind leftctrl +deck_menu_back", "bind space +deck_use_select"),
        ("modern", "bind leftctrl +deck_crouch_back", "bind space +jump"),
        ("brutal", "bind leftctrl +deck_crouch_back", "bind space +jump"),
        ("project-brutality", "bind leftctrl +deck_crouch_back", "bind space +jump"),
    ]
    for profile, back_binding, jump_or_use_binding in profiles:
        autoexec_path = dirs.uzdoom_config / profile / "autoexec.cfg"
        if autoexec_path.exists():
            text = autoexec_path.read_text(encoding="utf-8").lower()
            if deck:
                controller_ok = all(
                    needle in text
                    for needle in [
                        "use_joystick true",
                        "bind e +deck_use_select",
                        'bind capslock "toggle cl_run"',
                        jump_or_use_binding,
                        back_binding,
                        "bind f6 quicksave",
                        "bind f9 quickload",
                        "bind mouse1 +attack",
                        "bind mouse2 +altattack",
                        "bind mwheelup weapnext",
                        "bind mwheeldown weapprev",
                    ]
                )
                no_direct_gamepad_quickload = "pad_rthumb quickload" not in text and "pad_lthumb quicksave" not in text
                add_validation_item(items, "PASS" if controller_ok else "FAIL", f"{profile} UZDoom Steam Deck keyboard/mouse bindings: {autoexec_path}")
                add_validation_item(items, "PASS" if no_direct_gamepad_quickload else "FAIL", f"{profile} UZDoom avoids unsafe direct stick-click quick load: {autoexec_path}")
        else:
            add_validation_item(items, "FAIL", f"{profile} UZDoom autoexec missing: {autoexec_path}")

        ini_path = dirs.uzdoom_config / profile / "uzdoom.ini"
        if not ini_path.exists():
            add_validation_item(items, "FAIL", f"{profile} UZDoom ini missing: {ini_path}")
