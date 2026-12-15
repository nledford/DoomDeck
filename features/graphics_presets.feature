Feature: Choose and reapply graphics settings

  Scenario: Choosing a graphics preset on a later install applies it
    Given the user has installed DoomDeck on a Steam Deck
    When the user runs DoomDeck install again with the high graphics preset
    Then UZDoom uses the high graphics preset
    And DoomDeck remembers the high graphics preset

  Scenario: Reapplying graphics restores the saved preset after the user changes it
    Given the user has installed DoomDeck on a Steam Deck
    And the user has chosen the high graphics preset
    And the user turns off ambient occlusion in UZDoom
    When the user runs DoomDeck install again and reapplies graphics
    Then UZDoom uses the high graphics preset

  Scenario: Reapplying graphics restores the user's saved overrides
    Given the user has installed DoomDeck on a Steam Deck
    And the user has chosen a 1920x1080 resolution at 120 FPS on monitor 1
    And the user changes their UZDoom and Doom Runner graphics settings
    When the user runs DoomDeck install again and reapplies graphics
    Then UZDoom uses a 1920x1080 resolution at 120 FPS
    And Doom Runner uses a 1920x1080 resolution on monitor 1
