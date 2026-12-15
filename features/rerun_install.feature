Feature: Rerun install on an up-to-date setup

  Scenario: Rerunning install keeps one Doom Runner shortcut and changes no files
    Given the user has installed DoomDeck on a Steam Deck
    When the user runs DoomDeck install again a day later
    Then Steam still has exactly one Doom Runner shortcut
    And the rerun changed no files in Steam or the managed folder apart from its log and the preset manifest
    And DoomDeck made no backups

  Scenario: Rerunning install leaves the preset manifest unchanged
    Given the user has installed DoomDeck on a Steam Deck
    When the user runs DoomDeck install again a day later
    Then the preset manifest is unchanged
